import json
import logging
import re
from datetime import datetime, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.core.files.storage import default_storage
from django.core.mail import EmailMessage
from django.http import FileResponse, Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from hq.models import Contact
from studio import r2

from . import google
from .forms import LoginForm, PaymentReportForm, PaymentRequestForm, ProjectForm, ReviewForm, SignupForm, to_cents
from .models import Attachment, ClientProfile, Message, Payment, PaymentSettings, Project, Quote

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


def create_client(request, d):
    """A new client account from SignupForm data, signed in straight away."""
    first, _, last = d["name"].partition(" ")
    user = User.objects.create_user(
        username=d["email"], email=d["email"], password=d["password"], first_name=first[:150], last_name=last[:150]
    )
    ClientProfile.objects.create(user=user, company=d.get("company") or "")
    Contact.remember(d["email"], d["name"], d.get("company") or "", Contact.Source.SIGNUP, opted_in=d.get("news"))
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return user


def signup_view(request):
    if request.user.is_authenticated:
        return redirect(home_for(request.user))
    if "free-test" in request.GET.get("next", ""):
        return redirect("studio:free_test")  # the free test page has its own sign-up
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid() and _form_ok(request, form):
        create_client(request, form.cleaned_data)
        nxt = safe_next(request, "")
        if not nxt:
            messages.success(request, "Your account is ready. Start a project whenever you like.")
        return redirect(nxt or reverse("portal:home"))
    nxt = safe_next(request, "")
    return render(request, "portal/signup.html", {"form": form, "next": nxt, "google": google.enabled(), "for_free_test": "free-test" in nxt})


def _form_ok(request, form):
    """At most a few public forms an hour from one IP address (studio/limits.py)."""
    from studio.limits import form_allowed

    if form_allowed(request):
        return True
    form.add_error(None, "Too many forms from your connection. Please try again in an hour, or write to us.")
    return False


@require_POST
def logout_view(request):
    logout(request)
    return redirect("studio:home")


class PasswordResetView(auth_views.PasswordResetView):
    """Same as Django's, but reset links always use https outside local development."""

    def form_valid(self, form):
        from studio.limits import reset_allowed

        if not reset_allowed(self.request, form.cleaned_data.get("email", "")):
            return redirect(self.get_success_url())  # the page looks the same; no email goes out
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
    projects = list(request.user.projects.select_related("service"))
    ask_review = any(p.status in DONE for p in projects) and not request.user.reviews.exists()
    return render(request, "portal/home.html", {"projects": projects, "ask_review": ask_review})


DONE = (Project.Status.DELIVERED, Project.Status.CLOSED)


def _short_name(user):
    """'Sarah M.' from Sarah Miller, as a starting point the client can change."""
    first, last = user.first_name.strip(), user.last_name.strip()
    return f"{first} {last[0]}." if first and last else first


@_client_only
def review(request):
    """A client writes a review of our work. It stays hidden until the team publishes it,
    and it can only be published if the client ticked the permission box."""
    can_review = request.user.projects.filter(status__in=DONE).exists()
    form = ReviewForm(request.POST or None, initial={"name": _short_name(request.user)})
    if request.method == "POST" and can_review and form.is_valid():
        if request.user.reviews.filter(created__gte=timezone.now() - timedelta(hours=1)).count() >= 3:
            messages.error(request, "Thanks, we already have your reviews. Write to us in a project chat to add more.")
            return redirect("portal:home")
        item = form.save(commit=False)
        item.client = request.user
        item.is_published = False
        item.save()
        _tell_team_about_review(request, item)
        messages.success(request, "Thank you for the review. We read every one.")
        return redirect("portal:home")
    return render(request, "portal/review.html", {
        "form": form, "can_review": can_review, "earlier": request.user.reviews.order_by("-created").first(),
    })


def _tell_team_about_review(request, item):
    from hq.models import MailSettings

    to = MailSettings.load().addresses() or [settings.STUDIO["email"]]
    link = request.build_absolute_uri(reverse("admin:studio_testimonial_change", args=[item.pk]))
    who = request.user.get_full_name() or request.user.email
    allowed = "Yes, it may go on the site." if item.permission else "No. Keep it private (don't publish it)."
    body = (
        f"{who} ({request.user.email}) wrote a review:\n\n{item.quote}\n\n"
        f"Name to show: {item.name}\nRole: {item.role or '-'}\nCountry: {item.country or '-'}\n"
        f"Permission to publish: {allowed}\n\nOpen it: {link}\n"
    )
    EmailMessage(f"New review from {who}", body, settings.DEFAULT_FROM_EMAIL, to).send(fail_silently=True)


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


def is_prefetch(request):
    """Chrome fetches a page while the pointer rests on its link (see app_base.html). Such a
    request may never be shown, so it mustn't change anything, like marking messages read."""
    return "prefetch" in request.headers.get("Sec-Purpose", "") or request.headers.get("Purpose") == "prefetch"


def open_project(request, project):
    """Mark the conversation read, or leave that to the page when it was fetched ahead of a click."""
    if is_prefetch(request):
        return {"read_on_open": True}
    project.mark_read(request.user)
    return {}


@_client_only
def project(request, pk):
    project = get_object_or_404(Project.objects.select_related("service"), pk=pk, client=request.user)
    extra = open_project(request, project)
    return render(request, "portal/project.html", {**thread_context(request, project), **extra})


PAGE = 50  # messages loaded at a time; older ones load when the reader scrolls up


def pay_settings(request):
    """Payment settings, read once per request."""
    found = getattr(request, "_pay_settings", None)
    if found is None:
        found = request._pay_settings = PaymentSettings.load()
    return found


EDIT_SUFFIX = re.compile(r"([ _.\-]*(edited|edit|final|retouched|retouch|done|clipped|cutout|ze|v\d+|\(\d+\)|copy))+$")


def photo_stem(name):
    """'Shoe_01-edited.PNG' -> 'shoe_01': how a retouched file is matched to the client's original."""
    stem = (name or "").rsplit(".", 1)[0].strip().lower()
    return EDIT_SUFFIX.sub("", stem) or stem


def originals_by_stem(project):
    """The client's own photos that have a preview, by file-name stem, for before/after."""
    out = {}
    for f in project.files.filter(from_staff=False, is_uploaded=True).order_by("created"):
        f.project = project
        if f.has_preview:
            out.setdefault(photo_stem(f.name), f)
    return out


MESSAGE_QUERY_COLUMNS_MAX = 100  # Cloudflare D1's limit on columns in one result


def load_messages(project, after=0, before=0, ids=None):
    """Messages with everything the templates need, in as few queries as possible."""
    # D1 answers at most 100 columns per query, so only the core joins go in the main query; the rest is prefetched.
    qs = project.messages.select_related("sender", "quote", "payment").prefetch_related(
        "attachments", "reply_to", "reply_to__sender", "reply_to__attachments", "about_file", "resolved_by",
    )
    if ids is not None:
        rows, more = list(qs.filter(pk__in=ids).order_by("id")), False
    elif after:
        rows, more = list(qs.filter(pk__gt=after).order_by("id")), False
    else:
        if before:
            qs = qs.filter(pk__lt=before)
        rows = list(qs.order_by("-id")[:PAGE + 1])
        more = len(rows) > PAGE
        rows = rows[:PAGE][::-1]
    originals = None
    for m in rows:  # every file already knows its project, so checking locks costs no queries
        m.project = project
        if m.about_file:
            m.about_file.project = project
        for a in m.attachments.all():
            a.project = project
            if a.from_staff and a.has_preview:
                if originals is None:
                    originals = originals_by_stem(project)
                a.original = originals.get(photo_stem(a.name))
    return rows, more


def thread_context(request, project):
    msgs, more = load_messages(project)
    return {
        "project": project,
        "thread": msgs,
        "more": more,
        "last_id": msgs[-1].pk if msgs else 0,
        "stamp": _stamp(project),
        "pay": pay_settings(request),
        "max_mb": settings.PORTAL_MAX_FILE_MB if r2.configured() else settings.PORTAL_DIRECT_MAX_MB,
        "direct_upload": r2.configured(),
        # The one-photo limit applies until the client approves a quote.
        "free_test_for_client": project.is_free_test and not request.user.is_staff
        and not project.quotes.filter(status=Quote.Status.APPROVED).exists(),
        "client_file_count": project.client_files().count() if project.is_free_test else 0,
        "upload_locked": project.is_free_test and not request.user.is_staff and project.free_test_full(),
        "auto_lock": request.user.is_staff and project.locks_studio_files(),
        "seen_at": _other_read_at(request, project),
        **side_context(request, project),
    }


def side_context(request, project):
    files = list(project.files.filter(is_uploaded=True).order_by("-created"))
    for f in files:
        f.project = project
    approved = project.approved_quote()
    payments = list(project.payments.all())
    received = sum(p.amount_cents for p in payments if p.status == Payment.Status.CONFIRMED)
    money = None
    if approved:
        due = max(approved.total_cents - received, 0)
        asked = sum(p.amount_cents for p in payments if p.is_open)
        # What a new request should ask for: the rest, minus requests that are still open.
        money = {"total": approved.total, "received": Quote.money(received), "due": Quote.money(due),
                 "to_ask_cents": max(due - asked, 0)}
    user = request.user
    studio_files = [f for f in files if f.from_staff]
    client_files = [f for f in files if not f.from_staff]
    changes = list(
        project.messages.filter(kind=Message.Kind.CHANGE, deleted_at__isnull=True).select_related("about_file").order_by("-created")
    )
    return {
        "studio_files": studio_files,
        "client_files": client_files,
        "studio_downloads": [f.get_download_url() for f in studio_files if not f.locked_for(user)],
        "client_downloads": [f.get_download_url() for f in client_files if not f.locked_for(user)],
        "changes": changes,
        "open_changes": sum(1 for c in changes if not c.resolved_at),
        "quote": approved or project.open_quote(),
        "payments": payments,
        "open_payments": [p for p in payments if p.is_open],
        "to_pay": [p for p in payments if p.status == Payment.Status.REQUESTED],
        "money": money,
        "pay": pay_settings(request),
        "steps": project.progress(approved or False),
    }


def _other_read_at(request, project):
    when = project.client_read_at if request.user.is_staff else project.staff_read_at
    return when.isoformat() if when else ""


def _stamp(project):
    """Changes whenever something in the chat changes: a new message, or an edit, delete or change-request update."""
    times = [t for t in (project.last_message_at, project.chat_changed_at) if t]
    return max(times).isoformat() if times else ""


def touch_message(project, msg, **fields):
    """Save an edit or status change to a message so open chats pick it up on their next check."""
    now = timezone.now()
    for name, value in {**fields, "changed_at": now}.items():
        setattr(msg, name, value)
    msg.save(update_fields=[*fields, "changed_at"])
    Project.objects.filter(pk=project.pk).update(chat_changed_at=now)
    project.chat_changed_at = now


def panels(request, project):
    """Side panel and progress bar, re-rendered when something changes in the chat."""
    ctx = {"project": project, **side_context(request, project)}
    return {
        "side_html": render_to_string("portal/_side.html", ctx, request=request),
        "tracker_html": render_to_string("portal/_tracker.html", ctx, request=request),
    }


def card_context(request, project):
    return {"project": project, "user": request.user, "pay": pay_settings(request), "STUDIO": settings.STUDIO}


def render_cards(request, project):
    """Fresh HTML for every quote and payment card, so cards already in the chat show their current state."""
    ctx = card_context(request, project)
    cards = {}
    for q in project.quotes.all():
        cards[f"q{q.pk}"] = render_to_string("portal/_quote_card.html", {**ctx, "q": q})
    for pay in project.payments.all():
        cards[f"p{pay.pk}"] = render_to_string("portal/_payment_card.html", {**ctx, "p": pay})
    return cards


def record_message(project, msg):
    fields = {"last_message_at": msg.created}
    fields["last_staff_message_at" if msg.from_staff else "last_client_message_at"] = msg.created
    fields["staff_read_at" if msg.from_staff else "client_read_at"] = msg.created
    if msg.from_staff and project.status == Project.Status.NEW:
        fields["status"] = Project.Status.IN_PROGRESS
    Project.objects.filter(pk=project.pk).update(**fields)
    for name, value in fields.items():  # keep the object in memory in step with the database
        setattr(project, name, value)


def notify(request, msg, attach=None):
    """Email the other side about a new message, at most once every 10 minutes per side."""
    project = msg.project
    if msg.kind == Message.Kind.TEXT:
        earlier = project.messages.filter(from_staff=msg.from_staff, kind=Message.Kind.TEXT).exclude(pk=msg.pk).order_by("-created").first()
        if earlier and (msg.created - earlier.created).total_seconds() < 600:
            return
    if msg.from_staff:
        to = [project.client.email] if project.client.email else []
        link = request.build_absolute_uri(project.get_absolute_url())
        subject = f"New message about {project.title}"
        intro = f"{settings.STUDIO['name']} sent you a message about {project.title}:"
    else:
        # Straight to the team's own inboxes (HQ email settings), not to the studio address: mail
        # there would land in HQ Email as a new conversation for every chat message.
        from hq.models import MailSettings

        to = MailSettings.load().addresses() or [settings.STUDIO["email"]]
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
    elif msg.kind == Message.Kind.PAYMENT and msg.payment:
        pay = msg.payment
        subject = f"Payment request for {project.title}: {pay.amount}"
        intro = (f"{settings.STUDIO['name']} asked for {pay.label.lower()} of {pay.amount} for {project.title}"
                 f"{' (' + pay.note + ')' if pay.note else ''}. The invoice is attached; open the project to see how to pay.")
        if attach is None and msg.from_staff:
            attach = payment_attachment(request, pay)
    elif msg.kind == Message.Kind.EVENT:
        subject = f"{project.title}: {msg.body}"
        intro = msg.body
    elif msg.kind == Message.Kind.CHANGE:
        photo = msg.about_file.name if msg.about_file else "a photo"
        subject = f"Change requested on {photo}: {project.title}"
        intro = f"{project.client.get_full_name() or project.client.email} asked for a change on {photo}:"
    files = msg.attachments.count()
    body = f"{intro}\n\n{msg.body or '(no text)'}\n" if msg.kind in (Message.Kind.TEXT, Message.Kind.CHANGE) else f"{intro}\n"
    if files:
        body += f"\n{files} file{'s' if files != 1 else ''} attached.\n"
    body += f"\nOpen the project: {link}\n"
    email = EmailMessage(subject, body, settings.DEFAULT_FROM_EMAIL, to)
    if attach:
        email.attach(*attach)
    email.send(fail_silently=True)


def payment_attachment(request, payment):
    """(filename, bytes, type) of a payment's invoice or receipt, for an email."""
    from . import pdf

    try:
        return pdf.filename(payment), pdf.payment_pdf(payment, pay_settings(request)), "application/pdf"
    except Exception:
        log.exception("Could not make the PDF for %s", payment.number)
        return None


# ---------- Chat (shared by clients and HQ) ----------

def _viewable_project(request, pk):
    project = get_object_or_404(Project, pk=pk)
    if not project.can_view(request.user):
        raise Http404
    return project


def render_messages(request, project, msgs):
    return render_to_string("portal/_messages.html", {"thread": msgs, "project": project, "pay": pay_settings(request)}, request=request)


def chat_reply(request, project, after, stamp=""):
    """JSON for the chat page: messages after `after`, plus fresh panels and cards when something changed.

    The page sends back the `stamp` it was given. When it still matches, nothing new was posted,
    so the answer is built from the project row alone, without looking at messages.
    """
    current = _stamp(project)
    data = {"stamp": current, "seen_at": _other_read_at(request, project), "last_id": after}
    if project.is_free_test and not request.user.is_staff:
        data["upload_locked"] = project.free_test_full()
    if after and stamp and stamp == current:
        return JsonResponse(data)
    msgs, _ = load_messages(project, after=after)
    updates = changed_messages(request, project, after, stamp)
    if msgs:
        if request.GET.get("hidden") != "1":  # a tab in the background hasn't been read yet
            project.mark_read(request.user)
        data["html"] = render_messages(request, project, msgs)
        data["last_id"] = msgs[-1].pk
        data["from_other"] = sum(1 for m in msgs if m.from_staff != request.user.is_staff and m.kind != Message.Kind.EVENT)
    if updates:
        data["updates"] = updates
    if msgs or updates:
        data["cards"] = render_cards(request, project)
        data.update(panels(request, project))
        if request.user.is_staff:
            data["auto_lock"] = project.locks_studio_files()
    return JsonResponse(data)


def changed_messages(request, project, after, stamp):
    """Fresh HTML for messages the page already shows that were edited, deleted or marked done since `stamp`."""
    if not after or not stamp or not project.chat_changed_at:
        return {}
    try:
        since = datetime.fromisoformat(stamp)
    except ValueError:
        return {}
    ids = list(project.messages.filter(changed_at__gt=since, pk__lte=after).values_list("pk", flat=True))
    if not ids:
        return {}
    rows, _ = load_messages(project, ids=ids)
    return {str(m.pk): render_messages(request, project, [m]) for m in rows}


def _after(request):
    try:
        return int(request.GET.get("after") or request.POST.get("after") or 0)
    except ValueError:
        return 0


def _reply(request, project):
    """After an action: back to the page it came from (HQ lists), or the chat's JSON."""
    nxt = request.POST.get("next")
    if nxt and url_has_allowed_host_and_scheme(nxt, {request.get_host()}, require_https=request.is_secure()):
        return redirect(nxt)
    return chat_reply(request, project, _after(request), request.POST.get("stamp", ""))


def _error(request, text):
    if request.POST.get("next"):
        messages.error(request, text)
        return redirect(request.POST["next"] if url_has_allowed_host_and_scheme(
            request.POST["next"], {request.get_host()}, require_https=request.is_secure()) else "hq:payments")
    return JsonResponse({"error": text}, status=400)


def post_event(project, user, text):
    """A short status line in the chat, e.g. 'Quote Q-0003 approved'."""
    msg = Message.objects.create(project=project, sender=user, from_staff=user.is_staff, kind=Message.Kind.EVENT, body=text)
    record_message(project, msg)
    return msg


@login_required
def thread(request, pk):
    """GET: messages newer than ?after= (or older than ?before=). POST: send a message with any uploaded files."""
    project = _viewable_project(request, pk)
    if request.method == "POST":
        body = (request.POST.get("body") or "").strip()[:10000]
        ids = [int(x) for x in request.POST.getlist("files") if x.isdigit()]
        pending = list(project.files.filter(pk__in=ids, uploaded_by=request.user, message__isnull=True, is_uploaded=True))
        if not body and not pending:
            return JsonResponse({"error": "Write a message or add a file."}, status=400)
        reply_id, about_id = request.POST.get("reply_to") or "", request.POST.get("about_file") or ""
        reply_to = project.messages.filter(pk=int(reply_id), deleted_at__isnull=True).first() if reply_id.isdigit() else None
        about = project.files.filter(pk=int(about_id), from_staff=True, is_uploaded=True).first() if about_id.isdigit() else None
        change = request.POST.get("change") == "1" and about is not None and not request.user.is_staff
        if change and not body:
            return JsonResponse({"error": "Say what you'd like us to change."}, status=400)
        msg = Message.objects.create(
            project=project, sender=request.user, from_staff=request.user.is_staff, body=body,
            kind=Message.Kind.CHANGE if change else Message.Kind.TEXT, reply_to=reply_to, about_file=about,
        )
        lock = False
        if request.user.is_staff and pending:
            choice = request.POST.get("lock")
            lock = choice == "1" if choice in ("0", "1") else project.locks_studio_files()
        project.files.filter(pk__in=[a.pk for a in pending]).update(message=msg, is_final=lock)
        record_message(project, msg)
        if lock and pending and project.status in (Project.Status.NEW, Project.Status.IN_PROGRESS):
            Project.objects.filter(pk=project.pk).update(status=Project.Status.DELIVERED)
            project.status = Project.Status.DELIVERED
        notify(request, msg)
        return chat_reply(request, project, _after(request))
    if request.GET.get("read") == "1":  # first check from a page that was fetched ahead of the click
        project.mark_read(request.user)
    before = request.GET.get("before", "")
    if before.isdigit():
        msgs, more = load_messages(project, before=int(before))
        return JsonResponse({"html": render_messages(request, project, msgs), "more": more,
                             "first_id": msgs[0].pk if msgs else 0})
    return chat_reply(request, project, _after(request), request.GET.get("stamp", ""))


@login_required
@require_POST
def message_edit(request, pk):
    """Change the text of your own message, within a few minutes of sending it."""
    msg = get_object_or_404(Message.objects.select_related("project"), pk=pk)
    project = _viewable_project(request, msg.project_id)
    if not msg.can_edit(request.user):
        return JsonResponse({"error": f"Messages can only be changed for {Message.EDIT_MINUTES} minutes after sending."}, status=400)
    body = (request.POST.get("body") or "").strip()[:10000]
    if not body and not msg.attachments.exists():
        return JsonResponse({"error": "Write something, or delete the message instead."}, status=400)
    if body != msg.body:
        touch_message(project, msg, body=body, edited_at=timezone.now())
    return chat_reply(request, project, _after(request), request.POST.get("stamp", ""))


@login_required
@require_POST
def message_delete(request, pk):
    """Delete your own message within a few minutes. Files already sent stay in the project."""
    msg = get_object_or_404(Message.objects.select_related("project"), pk=pk)
    project = _viewable_project(request, msg.project_id)
    if not msg.can_edit(request.user):
        return JsonResponse({"error": f"Messages can only be deleted for {Message.EDIT_MINUTES} minutes after sending."}, status=400)
    if msg.attachments.exists():
        return JsonResponse({"error": "Messages with files can't be deleted. Write a new message instead."}, status=400)
    touch_message(project, msg, body="", deleted_at=timezone.now())
    return chat_reply(request, project, _after(request), request.POST.get("stamp", ""))


@login_required
@require_POST
def message_resolve(request, pk):
    """HQ marks a client's change request as done, or opens it again."""
    msg = get_object_or_404(Message.objects.select_related("project"), pk=pk, kind=Message.Kind.CHANGE)
    project = _viewable_project(request, msg.project_id)
    if not request.user.is_staff:
        raise Http404
    if msg.resolved_at:
        touch_message(project, msg, resolved_at=None, resolved_by=None)
    else:
        touch_message(project, msg, resolved_at=timezone.now(), resolved_by=request.user)
    return chat_reply(request, project, _after(request), request.POST.get("stamp", ""))


# ---------- Quotes ----------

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
        delivery_date=d.get("delivery_date"), note=d.get("note") or "", advance_percent=min(d.get("advance") or 0, 100),
    )
    msg = Message.objects.create(project=project, sender=request.user, from_staff=True, kind=Message.Kind.QUOTE, quote=quote)
    record_message(project, msg)
    notify(request, msg)
    return chat_reply(request, project, _after(request))


@login_required
@require_POST
def quote_approve(request, pk):
    quote = get_object_or_404(Quote.objects.select_related("project", "created_by"), pk=pk)
    project = quote.project
    if request.user.pk != project.client_id:
        raise Http404
    now = timezone.now()
    # Only one request can move the quote from sent to approved (a double click sends two, and
    # each would ask for the advance).
    if quote.status != Quote.Status.SENT or not Quote.objects.filter(pk=quote.pk, status=Quote.Status.SENT).update(
        status=Quote.Status.APPROVED, approved_at=now, approved_by=request.user
    ):
        return JsonResponse({"error": "This quote can't be approved any more. Ask us for a new one."}, status=400)
    quote.status, quote.approved_at, quote.approved_by = Quote.Status.APPROVED, now, request.user
    if project.status in (Project.Status.NEW, Project.Status.DELIVERED):
        Project.objects.filter(pk=project.pk).update(status=Project.Status.IN_PROGRESS)
        project.status = Project.Status.IN_PROGRESS
    if project.deadline_from_quote(quote):
        Project.objects.filter(pk=project.pk).update(deadline=project.deadline)
    msg = post_event(project, request.user, f"Quote {quote.number} approved: {quote.total}")
    notify(request, msg)
    if quote.advance_percent and quote.advance_cents:
        full = quote.advance_percent >= 100
        payment = Payment.objects.create(
            project=project, quote=quote, created_by=quote.created_by,
            kind=Payment.Kind.FULL if full else Payment.Kind.ADVANCE, amount_cents=quote.advance_cents,
            note=f"Full payment for quote {quote.number}" if full else f"{quote.advance_percent}% advance for quote {quote.number}",
        )
        send_payment_request(request, payment, quote.created_by or request.user)
    return chat_reply(request, project, _after(request))


# ---------- Payments ----------

def send_payment_request(request, payment, staff_user):
    msg = Message.objects.create(project=payment.project, sender=staff_user, from_staff=True,
                                 kind=Message.Kind.PAYMENT, payment=payment)
    record_message(payment.project, msg)
    notify(request, msg)
    return msg


@login_required
@require_POST
def payment_create(request, pk):
    project = _viewable_project(request, pk)
    if not request.user.is_staff:
        raise Http404
    form = PaymentRequestForm(request.POST)
    if not form.is_valid():
        first = next(iter(form.errors.values()))[0]
        return JsonResponse({"error": first}, status=400)
    d = form.cleaned_data
    payment = Payment.objects.create(
        project=project, quote=project.approved_quote(), created_by=request.user, kind=d["kind"],
        amount_cents=to_cents(d["amount"]), note=d.get("note") or "", pay_link=d.get("pay_link") or "",
    )
    send_payment_request(request, payment, request.user)
    return chat_reply(request, project, _after(request))


@login_required
@require_POST
def payment_report(request, pk):
    """The client says they've paid."""
    payment = get_object_or_404(Payment.objects.select_related("project", "project__client"), pk=pk)
    project = payment.project
    if request.user.pk != project.client_id:
        raise Http404
    if not payment.is_open:
        return JsonResponse({"error": "This payment request is already closed."}, status=400)
    form = PaymentReportForm(request.POST)
    if not form.is_valid():
        first = next(iter(form.errors.values()))[0]
        return JsonResponse({"error": first}, status=400)
    payment.status = Payment.Status.REPORTED
    payment.method = form.cleaned_data["method"]
    payment.reference = form.cleaned_data.get("reference") or ""
    payment.reported_at = timezone.now()
    if not Payment.objects.filter(pk=payment.pk, status=Payment.Status.REQUESTED).update(
        status=payment.status, method=payment.method, reference=payment.reference, reported_at=payment.reported_at
    ):
        return JsonResponse({"error": "This payment request is already closed."}, status=400)
    ref = f", reference {payment.reference}" if payment.reference else ""
    msg = post_event(project, request.user,
                     f"{payment.number} ({payment.amount}) marked as paid by the client: {payment.method_text}{ref}")
    notify(request, msg)
    return chat_reply(request, project, _after(request))


@login_required
@require_POST
def payment_confirm(request, pk):
    """Staff confirm the money arrived. Paid in full unlocks the final files."""
    if not request.user.is_staff:
        raise Http404
    payment = get_object_or_404(Payment.objects.select_related("project"), pk=pk)
    project = payment.project
    if not payment.is_open:
        return _error(request, "This payment request is already closed.")
    payment.status = Payment.Status.CONFIRMED
    payment.confirmed_at = timezone.now()
    payment.confirmed_by = request.user
    if not Payment.objects.filter(pk=payment.pk, status__in=Payment.OPEN).update(
        status=payment.status, confirmed_at=payment.confirmed_at, confirmed_by=payment.confirmed_by
    ):
        return _error(request, "This payment request is already closed.")
    quote = project.approved_quote()
    if quote:
        in_full = project.received_cents() >= quote.total_cents
    else:
        in_full = payment.kind in (Payment.Kind.FULL, Payment.Kind.BALANCE)
    if in_full and not project.paid_at:
        project.paid_at = timezone.now()
        project.save(update_fields=["paid_at"])
        text = f"{payment.amount} received, thank you. Paid in full: final files are unlocked."
    elif payment.kind == Payment.Kind.ADVANCE:
        text = f"Advance of {payment.amount} received, thank you. Work is underway."
    else:
        text = f"{payment.label} of {payment.amount} received, thank you."
    msg = post_event(project, request.user, text)
    notify(request, msg, attach=payment_attachment(request, payment))
    if request.POST.get("next"):
        messages.success(request, f"{payment.number} marked as received.")
    return _reply(request, project)


@login_required
@require_POST
def payment_cancel(request, pk):
    if not request.user.is_staff:
        raise Http404
    payment = get_object_or_404(Payment.objects.select_related("project"), pk=pk)
    if not payment.is_open:
        return _error(request, "This payment request is already closed.")
    if not Payment.objects.filter(pk=payment.pk, status__in=Payment.OPEN).update(status=Payment.Status.CANCELLED):
        return _error(request, "This payment request is already closed.")
    payment.status = Payment.Status.CANCELLED
    post_event(payment.project, request.user, f"Payment request {payment.number} ({payment.amount}) cancelled")
    if request.POST.get("next"):
        messages.info(request, f"{payment.number} cancelled.")
    return _reply(request, payment.project)


@login_required
def payment_document(request, pk):
    """The invoice for a payment request as a PDF; a receipt once the money is confirmed."""
    from . import pdf

    payment = get_object_or_404(Payment.objects.select_related("project", "project__client", "quote"), pk=pk)
    if not payment.project.can_view(request.user):
        raise Http404
    if payment.status == Payment.Status.CANCELLED and not request.user.is_staff:
        raise Http404
    response = HttpResponse(pdf.payment_pdf(payment, pay_settings(request)), content_type="application/pdf")
    response["Content-Disposition"] = f'{"attachment" if request.GET.get("download") else "inline"}; filename="{pdf.filename(payment)}"'
    response["Cache-Control"] = "private, no-store"
    return response


@login_required
@require_POST
def mark_paid(request, pk):
    """Unlock (or lock again) the final files by hand, e.g. for money that arrived outside a request."""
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
    # The browser makes a small preview of photos it can read; the original is still stored untouched.
    thumb = str(data.get("thumb") or "")
    key = Attachment.new_key(project, name)
    att = Attachment.objects.create(
        project=project, uploaded_by=request.user, from_staff=request.user.is_staff,
        name=name, key=key, size=size, content_type=str(data.get("type") or "")[:120],
        thumb_key=f"{key}.thumb.{thumb}" if direct and thumb in THUMB_TYPES else "",
    )
    reply = {"id": att.pk, "done_url": reverse("portal:file_done", args=[att.pk])}
    if direct:
        reply["upload"] = {"method": "PUT", "url": r2.presign("PUT", r2.object_key(att.key), expires=6 * 3600)}
        if att.thumb_key:
            reply["thumb_upload"] = {"method": "PUT", "url": r2.presign("PUT", r2.object_key(att.thumb_key), expires=3600)}
    else:
        reply["upload"] = {"method": "POST", "url": reverse("portal:file_direct", args=[att.pk])}
        if thumb in THUMB_TYPES:
            reply["thumb_upload"] = {"method": "POST", "url": reverse("portal:file_thumb", args=[att.pk])}
    return JsonResponse(reply)


THUMB_TYPES = {"webp": "image/webp", "jpg": "image/jpeg"}
THUMB_MAX_BYTES = 1536 * 1024


@login_required
@require_POST
def file_thumb(request, pk):
    """The small preview of a photo, when uploads go through the site."""
    att = _own_pending(request, pk)
    upload = request.FILES.get("thumb")
    if not upload or upload.size > THUMB_MAX_BYTES:
        return JsonResponse({"error": "Preview too large."}, status=400)
    head = upload.read(12)
    upload.seek(0)
    if head[:3] == b"\xff\xd8\xff":
        ext = "jpg"
    elif head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        ext = "webp"
    else:
        return JsonResponse({"error": "Previews must be JPEG or WebP."}, status=400)
    att.thumb_key = default_storage.save(f"{att.key}.thumb.{ext}", upload)
    att.save(update_fields=["thumb_key"])
    return JsonResponse({"ok": True})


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


def _remove_upload(att):
    try:
        if att.is_uploaded or default_storage.exists(att.key):
            default_storage.delete(att.key)
        if att.thumb_key:
            default_storage.delete(att.thumb_key)
    except Exception:
        log.exception("Could not delete %s", att.key)
    att.delete()


def _refuse_extra(att):
    _remove_upload(att)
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
        # The size the browser announced was checked at the start; this is what really arrived.
        limit_mb = settings.PORTAL_MAX_FILE_MB if r2.configured() else settings.PORTAL_DIRECT_MAX_MB
        if att.size > limit_mb * 1024 * 1024:
            _remove_upload(att)
            return JsonResponse({"error": f"{att.name} is larger than {limit_mb} MB. Share a Drive or WeTransfer link in the chat instead."}, status=400)
        if att.thumb_key and r2.configured():
            try:
                if not default_storage.exists(att.thumb_key):
                    att.thumb_key = ""
            except Exception:
                att.thumb_key = ""
        att.is_uploaded = True
        att.save(update_fields=["size", "is_uploaded", "thumb_key"])
    return JsonResponse({"id": att.pk, "ok": True})


@login_required
@require_POST
def file_discard(request, pk):
    att = _own_pending(request, pk)
    for key in (att.key if att.is_uploaded else "", att.thumb_key):
        if not key:
            continue
        try:
            default_storage.delete(key)
        except Exception:
            log.exception("Could not delete %s", key)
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
        response = redirect(url)
        if inline:  # the browser can reuse the link instead of asking again for every picture
            response["Cache-Control"] = "private, max-age=3000"
        return response
    if not default_storage.exists(att.key):
        raise Http404
    response = FileResponse(default_storage.open(att.key, "rb"), as_attachment=not inline, filename=att.name)
    # Stored files never change, so pictures shown in the chat can be kept by the browser.
    response["Cache-Control"] = "private, max-age=86400" if inline else "private, no-store"
    return response


@login_required
def thumb(request, pk):
    """The small preview of a photo, shown in the chat instead of the full original."""
    att = get_object_or_404(Attachment.objects.select_related("project"), pk=pk, is_uploaded=True)
    if not att.thumb_key or not att.project.can_view(request.user) or att.locked_for(request.user):
        raise Http404
    if r2.configured():
        response = redirect(r2.presign("GET", r2.object_key(att.thumb_key), expires=3600))
        response["Cache-Control"] = "private, max-age=3000"
        return response
    try:
        handle = default_storage.open(att.thumb_key, "rb")
    except Exception:
        raise Http404
    kind = THUMB_TYPES["webp"] if att.thumb_key.endswith(".webp") else THUMB_TYPES["jpg"]
    response = FileResponse(handle, content_type=kind)
    response["Cache-Control"] = "private, max-age=604800, immutable"
    return response
