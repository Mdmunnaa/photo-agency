import json
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.files.storage import default_storage
from django.core.mail import send_mail
from django.http import FileResponse, Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from hq.models import Contact
from studio import r2

from . import google
from .forms import LoginForm, ProjectForm, SignupForm
from .models import Attachment, ClientProfile, Message, Project, Quote

log = logging.getLogger(__name__)
User = get_user_model()


def safe_next(request, default):
    nxt = request.POST.get("next") or request.GET.get("next") or ""
    if nxt and url_has_allowed_host_and_scheme(nxt, {request.get_host()}, require_https=request.is_secure()):
        return nxt
    return default


def home_for(user):
    return reverse("hq:home") if user.is_staff else reverse("portal:home")


# ---------- Accounts ----------

def login_view(request):
    if request.user.is_authenticated:
        return redirect(safe_next(request, home_for(request.user)))
    form = LoginForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.get_user()
        login(request, user)
        return redirect(safe_next(request, home_for(user)))
    nxt = safe_next(request, "")
    return render(request, "portal/login.html", {"form": form, "next": nxt, "google": google.enabled(), "for_free_test": "free-test" in nxt})


def signup_view(request):
    if request.user.is_authenticated:
        return redirect(home_for(request.user))
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        first, _, last = d["name"].partition(" ")
        user = User.objects.create_user(
            username=d["email"], email=d["email"], password=d["password"], first_name=first[:150], last_name=last[:150]
        )
        ClientProfile.objects.create(user=user, company=d["company"])
        Contact.remember(d["email"], d["name"], d["company"], Contact.Source.SIGNUP, opted_in=d["news"])
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        nxt = safe_next(request, "")
        if not nxt:
            messages.success(request, "Your account is ready. Start a project whenever you like.")
        return redirect(nxt or reverse("portal:home"))
    nxt = safe_next(request, "")
    return render(request, "portal/signup.html", {"form": form, "next": nxt, "google": google.enabled(), "for_free_test": "free-test" in nxt})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("studio:home")


class PasswordResetView(auth_views.PasswordResetView):
    """Same as Django's, but reset links always use https outside local development."""

    def form_valid(self, form):
        form.save(
            use_https=self.request.is_secure() or not settings.DEBUG,
            token_generator=self.token_generator,
            from_email=self.from_email,
            email_template_name=self.email_template_name,
            subject_template_name=self.subject_template_name,
            request=self.request,
            html_email_template_name=self.html_email_template_name,
            extra_email_context=self.extra_email_context,
        )
        return redirect(self.get_success_url())


# ---------- Projects ----------

def _client_only(view):
    """Client pages. Staff are sent to the same project in HQ."""

    @login_required
    def wrapped(request, *args, **kwargs):
        if request.user.is_staff:
            pk = kwargs.get("pk")
            return redirect(reverse("hq:project", args=[pk]) if pk else reverse("hq:home"))
        return view(request, *args, **kwargs)

    return wrapped


@_client_only
def home(request):
    projects = request.user.projects.select_related("service")
    return render(request, "portal/home.html", {"projects": projects})


@_client_only
def new_project(request):
    form = ProjectForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        project = form.save(commit=False)
        project.client = request.user
        project.save()
        msg = Message.objects.create(project=project, sender=request.user, body=form.cleaned_data["message"])
        record_message(project, msg)
        notify(request, msg)
        messages.success(request, "Project started. Add your photos below, at full quality.")
        return redirect(project)
    return render(request, "portal/new_project.html", {"form": form})


@_client_only
def project(request, pk):
    project = get_object_or_404(Project.objects.select_related("service"), pk=pk, client=request.user)
    project.mark_read(request.user)
    return render(request, "portal/project.html", thread_context(request, project))


def thread_context(request, project):
    msgs = list(project.messages.select_related("sender", "quote").prefetch_related("attachments"))
    return {
        "project": project,
        "thread": msgs,
        "last_id": msgs[-1].pk if msgs else 0,
        "max_mb": settings.PORTAL_MAX_FILE_MB if r2.configured() else settings.PORTAL_DIRECT_MAX_MB,
        "direct_upload": r2.configured(),
        # The one-photo limit applies until the client approves a quote.
        "free_test_for_client": project.is_free_test and not request.user.is_staff
        and not project.quotes.filter(status=Quote.Status.APPROVED).exists(),
        "client_file_count": project.client_files().count(),
        "upload_locked": project.free_test_full() and not request.user.is_staff,
        "seen_at": _other_read_at(request, project),
        **side_context(project),
    }


def side_context(project):
    files = list(project.files.filter(is_uploaded=True).order_by("-created"))
    return {
        "studio_files": [f for f in files if f.from_staff],
        "client_files": [f for f in files if not f.from_staff],
        "quote": project.approved_quote() or project.open_quote(),
        "steps": project.progress(),
    }


def _other_read_at(request, project):
    when = project.client_read_at if request.user.is_staff else project.staff_read_at
    return when.isoformat() if when else ""


def panels(request, project):
    """Side panel and progress bar, re-rendered when something changes in the chat."""
    ctx = {"project": project, **side_context(project)}
    return {
        "side_html": render_to_string("portal/_side.html", ctx, request=request),
        "tracker_html": render_to_string("portal/_tracker.html", ctx, request=request),
    }


def record_message(project, msg):
    fields = {"last_message_at": msg.created}
    fields["last_staff_message_at" if msg.from_staff else "last_client_message_at"] = msg.created
    fields["staff_read_at" if msg.from_staff else "client_read_at"] = msg.created
    if msg.from_staff and project.status == Project.Status.NEW:
        fields["status"] = Project.Status.IN_PROGRESS
    Project.objects.filter(pk=project.pk).update(**fields)


def notify(request, msg):
    """Email the other side about a new message, at most once every 10 minutes per side."""
    project = msg.project
    if msg.kind == Message.Kind.TEXT:
        earlier = project.messages.filter(from_staff=msg.from_staff, kind=Message.Kind.TEXT).exclude(pk=msg.pk).order_by("-created").first()
        if earlier and (msg.created - earlier.created).total_seconds() < 600:
            return
    if msg.from_staff:
        to = project.client.email
        link = request.build_absolute_uri(project.get_absolute_url())
        subject = f"New message about {project.title}"
        intro = f"{settings.STUDIO['name']} sent you a message about {project.title}:"
    else:
        to = settings.STUDIO["email"]
        link = request.build_absolute_uri(project.get_hq_url())
        who = project.client.get_full_name() or project.client.email
        subject = f"{who}: {project.title}"
        intro = f"New message from {who} ({project.client.email}):"
    if not to:
        return
    if msg.kind == Message.Kind.QUOTE and msg.quote:
        q = msg.quote
        subject = f"Your quote for {project.title}: {q.total}"
        intro = f"{settings.STUDIO['name']} sent you a quote for {project.title}: {q.photos} photos at {q.price} each, {q.total} in total. Open the project to approve it."
    elif msg.kind == Message.Kind.EVENT:
        subject = f"{project.title}: {msg.body}"
        intro = msg.body
    files = msg.attachments.count()
    body = f"{intro}\n\n{msg.body or '(no text)'}\n" if msg.kind == Message.Kind.TEXT else f"{intro}\n"
    if files:
        body += f"\n{files} file{'s' if files != 1 else ''} attached.\n"
    body += f"\nOpen the project: {link}\n"
    send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [to], fail_silently=True)


# ---------- Chat (shared by clients and HQ) ----------

def _viewable_project(request, pk):
    project = get_object_or_404(Project, pk=pk)
    if not project.can_view(request.user):
        raise Http404
    return project


def render_messages(request, project, msgs):
    return render_to_string("portal/_messages.html", {"thread": msgs, "project": project}, request=request)


def chat_reply(request, project, after):
    """JSON for the chat page: new messages after `after`, plus fresh panels when something changed."""
    msgs = list(project.messages.filter(pk__gt=after).select_related("sender", "quote").prefetch_related("attachments"))
    if msgs:
        project.mark_read(request.user)
        project.refresh_from_db()
    data = {
        "html": render_messages(request, project, msgs) if msgs else "",
        "last_id": msgs[-1].pk if msgs else after,
        "seen_at": _other_read_at(request, project),
        "upload_locked": project.free_test_full() and not request.user.is_staff,
    }
    if msgs:
        data.update(panels(request, project))
        data["quotes"] = {str(q.pk): q.status for q in project.quotes.all()}
    return JsonResponse(data)


def _after(request):
    try:
        return int(request.GET.get("after") or request.POST.get("after") or 0)
    except ValueError:
        return 0


def post_event(project, user, text):
    """A short status line in the chat, e.g. 'Quote Q-0003 approved'."""
    msg = Message.objects.create(project=project, sender=user, from_staff=user.is_staff, kind=Message.Kind.EVENT, body=text)
    record_message(project, msg)
    return msg


@login_required
def thread(request, pk):
    """GET: messages newer than ?after=. POST: send a message with any uploaded files."""
    project = _viewable_project(request, pk)
    if request.method == "POST":
        body = (request.POST.get("body") or "").strip()[:10000]
        ids = [int(x) for x in request.POST.getlist("files") if x.isdigit()]
        pending = list(project.files.filter(pk__in=ids, uploaded_by=request.user, message__isnull=True, is_uploaded=True))
        if not body and not pending:
            return JsonResponse({"error": "Write a message or add a file."}, status=400)
        msg = Message.objects.create(project=project, sender=request.user, from_staff=request.user.is_staff, body=body)
        lock = request.user.is_staff and request.POST.get("lock") == "1"
        project.files.filter(pk__in=[a.pk for a in pending]).update(message=msg, is_final=lock)
        record_message(project, msg)
        if lock and pending and project.status in (Project.Status.NEW, Project.Status.IN_PROGRESS):
            Project.objects.filter(pk=project.pk).update(status=Project.Status.DELIVERED)
        notify(request, msg)
    return chat_reply(request, project, _after(request))


# ---------- Quotes and payment ----------

@login_required
@require_POST
def quote_create(request, pk):
    from .forms import QuoteForm

    project = _viewable_project(request, pk)
    if not request.user.is_staff:
        raise Http404
    form = QuoteForm(request.POST)
    if not form.is_valid():
        first = next(iter(form.errors.values()))[0]
        return JsonResponse({"error": first}, status=400)
    d = form.cleaned_data
    price, extras = form.cents("price"), form.cents("extras")
    project.quotes.filter(status=Quote.Status.SENT).update(status=Quote.Status.REPLACED)
    quote = Quote.objects.create(
        project=project, created_by=request.user, photos=d["photos"], price_cents=price,
        extras_cents=extras, extras_note=d.get("extras_note") or "", total_cents=d["photos"] * price + extras,
        delivery_date=d.get("delivery_date"), note=d.get("note") or "",
    )
    msg = Message.objects.create(project=project, sender=request.user, from_staff=True, kind=Message.Kind.QUOTE, quote=quote)
    record_message(project, msg)
    notify(request, msg)
    return chat_reply(request, project, _after(request))


@login_required
@require_POST
def quote_approve(request, pk):
    quote = get_object_or_404(Quote.objects.select_related("project"), pk=pk)
    project = quote.project
    if request.user.pk != project.client_id:
        raise Http404
    if quote.status != Quote.Status.SENT:
        return JsonResponse({"error": "This quote can't be approved any more. Ask us for a new one."}, status=400)
    quote.status = Quote.Status.APPROVED
    quote.approved_at = timezone.now()
    quote.approved_by = request.user
    quote.save(update_fields=["status", "approved_at", "approved_by"])
    if project.status in (Project.Status.NEW, Project.Status.DELIVERED):
        Project.objects.filter(pk=project.pk).update(status=Project.Status.IN_PROGRESS)
    msg = post_event(project, request.user, f"Quote {quote.number} approved: {quote.total}")
    notify(request, msg)
    return chat_reply(request, project, _after(request))


@login_required
@require_POST
def mark_paid(request, pk):
    project = _viewable_project(request, pk)
    if not request.user.is_staff:
        raise Http404
    if request.POST.get("paid") == "1" and not project.paid_at:
        project.paid_at = timezone.now()
        project.save(update_fields=["paid_at"])
        msg = post_event(project, request.user, "Payment received. Final files are unlocked.")
        notify(request, msg)
        messages.success(request, "Marked as paid. The client can download the final files now.")
    elif request.POST.get("paid") == "0" and project.paid_at:
        project.paid_at = None
        project.save(update_fields=["paid_at"])
        post_event(project, request.user, "Payment status reset. Final files are locked again.")
        messages.info(request, "Marked as not paid. Final files are locked again.")
    return redirect(project.get_hq_url())


# ---------- Files: stored byte for byte, never resized or re-compressed ----------

@login_required
@require_POST
def file_start(request, pk):
    project = _viewable_project(request, pk)
    try:
        data = json.loads(request.body or b"{}")
        name = str(data.get("name") or "").strip()[:255]
        size = int(data.get("size") or 0)
    except (ValueError, TypeError):
        return HttpResponseBadRequest("Bad request")
    if not name or size <= 0:
        return JsonResponse({"error": "That file is empty."}, status=400)
    if project.is_free_test and not request.user.is_staff and project.free_test_full():
        return JsonResponse({"error": "The free test is for 1 photo. Once you approve a quote, you can send the rest here."}, status=400)
    direct = r2.configured()
    limit_mb = settings.PORTAL_MAX_FILE_MB if direct else settings.PORTAL_DIRECT_MAX_MB
    if size > limit_mb * 1024 * 1024:
        return JsonResponse({"error": f"{name} is larger than {limit_mb} MB. Share a Drive or WeTransfer link in the chat instead."}, status=400)
    att = Attachment.objects.create(
        project=project, uploaded_by=request.user, from_staff=request.user.is_staff,
        name=name, key=Attachment.new_key(project, name), size=size,
        content_type=str(data.get("type") or "")[:120],
    )
    if direct:
        upload = {"method": "PUT", "url": r2.presign("PUT", r2.object_key(att.key), expires=6 * 3600)}
    else:
        upload = {"method": "POST", "url": reverse("portal:file_direct", args=[att.pk])}
    return JsonResponse({"id": att.pk, "upload": upload, "done_url": reverse("portal:file_done", args=[att.pk])})


def _own_pending(request, pk):
    att = get_object_or_404(Attachment.objects.select_related("project"), pk=pk, uploaded_by=request.user)
    if att.message_id:
        raise Http404
    return att


def _over_free_test_limit(att):
    """True if the client already has their one free-test photo uploaded."""
    project = att.project
    if not project.is_free_test or att.from_staff or project.quotes.filter(status=Quote.Status.APPROVED).exists():
        return False
    return project.client_files().exclude(pk=att.pk).exists()


def _refuse_extra(att):
    try:
        if att.is_uploaded or default_storage.exists(att.key):
            default_storage.delete(att.key)
    except Exception:
        log.exception("Could not delete %s", att.key)
    att.delete()
    return JsonResponse({"error": "The free test is for 1 photo, and you've already added one."}, status=400)


@login_required
@require_POST
def file_direct(request, pk):
    """Upload through the site (used when R2 direct uploads aren't set up)."""
    att = _own_pending(request, pk)
    upload = request.FILES.get("file")
    if not upload:
        return JsonResponse({"error": "No file received."}, status=400)
    if upload.size > settings.PORTAL_DIRECT_MAX_MB * 1024 * 1024:
        return JsonResponse({"error": f"Files sent this way can be up to {settings.PORTAL_DIRECT_MAX_MB} MB."}, status=400)
    if _over_free_test_limit(att):
        return _refuse_extra(att)
    att.key = default_storage.save(att.key, upload)
    att.size = upload.size
    att.is_uploaded = True
    att.save(update_fields=["key", "size", "is_uploaded"])
    return JsonResponse({"id": att.pk, "ok": True})


@login_required
@require_POST
def file_done(request, pk):
    """The browser finished a direct upload to R2. Check the file is really there."""
    att = _own_pending(request, pk)
    if _over_free_test_limit(att):
        return _refuse_extra(att)
    if not att.is_uploaded:
        try:
            if not default_storage.exists(att.key):
                return JsonResponse({"error": "The upload didn't arrive. Please try again."}, status=400)
            att.size = default_storage.size(att.key) or att.size
        except Exception:
            log.exception("Could not check upload %s", att.key)
        att.is_uploaded = True
        att.save(update_fields=["size", "is_uploaded"])
    return JsonResponse({"id": att.pk, "ok": True})


@login_required
@require_POST
def file_discard(request, pk):
    att = _own_pending(request, pk)
    try:
        if att.is_uploaded:
            default_storage.delete(att.key)
    except Exception:
        log.exception("Could not delete %s", att.key)
    att.delete()
    return JsonResponse({"ok": True})


@login_required
def download(request, pk):
    att = get_object_or_404(Attachment.objects.select_related("project"), pk=pk, is_uploaded=True)
    if not att.project.can_view(request.user):
        raise Http404
    if att.locked_for(request.user):
        messages.info(request, f"{att.name} is a final file. It unlocks as soon as your payment is confirmed.")
        return redirect(att.project.get_absolute_url())
    inline = request.GET.get("inline") == "1" and att.is_image
    if r2.configured():
        disposition = "inline" if inline else r2.download_disposition(att.name)
        url = r2.presign("GET", r2.object_key(att.key), expires=3600,
                         params={"response-content-disposition": disposition})
        return redirect(url)
    if not default_storage.exists(att.key):
        raise Http404
    response = FileResponse(default_storage.open(att.key, "rb"), as_attachment=not inline, filename=att.name)
    response["Cache-Control"] = "private, no-store"
    return response
