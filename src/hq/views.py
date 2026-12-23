import csv
import logging
import re
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import user_passes_test
from django.core.exceptions import ValidationError
from django.db.models import Count, Exists, F, Max, OuterRef, Q, Subquery, Sum
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from portal.models import Payment, PaymentSettings, Project, Quote
from portal.views import open_project, thread_context
from studio.email import send_batch
from studio.http import HttpError
from studio.models import ContactMessage, TrialRequest

from . import emails
from .forms import CampaignForm, ContactForm, DeadlineForm, ImportForm, PaymentSettingsForm, StatusForm
from .models import Campaign, Contact, SendKey

log = logging.getLogger(__name__)
User = get_user_model()

staff_required = user_passes_test(lambda u: u.is_active and u.is_staff, login_url="portal:login")
BATCH_SIZE = 50


def base_url(request):
    url = request.build_absolute_uri("/").rstrip("/")
    if settings.ON_CLOUDFLARE and url.startswith("http://"):
        url = "https://" + url[len("http://"):]
    return url


def unread_projects():
    return Project.objects.filter(last_client_message_at__isnull=False).filter(
        Q(staff_read_at__isnull=True) | Q(staff_read_at__lt=F("last_client_message_at"))
    )


def new_free_tests():
    """Free tests nobody has started on: new free-test projects, plus any old form requests."""
    return (
        Project.objects.filter(is_free_test=True, status=Project.Status.NEW).count()
        + TrialRequest.objects.filter(status="new").count()
    )


def sending_ready():
    from studio import ses

    return ses.configured() or bool(settings.RESEND_API_KEY) or not settings.ON_CLOUDFLARE


def batch_size():
    """SES takes one request per email, so its batches are smaller than Resend's."""
    from studio import ses

    return 20 if ses.configured() else BATCH_SIZE


# ---------- Overview ----------

@staff_required
def home(request):
    week = timezone.now() - timedelta(days=7)
    stats = {
        "unread": unread_projects().count(),
        "open": Project.objects.exclude(status=Project.Status.CLOSED).count(),
        "tests": new_free_tests(),
        "inquiries": ContactMessage.objects.filter(handled=False).count(),
        "clients": User.objects.filter(is_staff=False).count(),
        "new_clients": User.objects.filter(is_staff=False, date_joined__gte=week).count(),
        "subscribed": Contact.objects.filter(subscribed=True).count(),
        "to_confirm": Payment.objects.filter(status=Payment.Status.REPORTED).count(),
        "due_soon": due_soon_count(),
        "received_month": Quote.money(_sum(Payment.objects.filter(status=Payment.Status.CONFIRMED, confirmed_at__gte=_month_start()))),
        "waiting": Quote.money(_sum(Payment.objects.filter(status__in=Payment.OPEN))),
    }
    from studio import indexnow

    return render(request, "hq/home.html", {
        "stats": stats,
        "indexnow": {"endpoint": indexnow.ENDPOINT, "key": settings.INDEXNOW_KEY, "urls": indexnow.site_urls()},
        "projects": Project.objects.select_related("client")[:8],
        "tests": Project.objects.filter(is_free_test=True).select_related("client")[:6],
        "nav": "home",
    })


# ---------- Projects and chat ----------

CONVO_TABS = [("open", "Open"), ("unread", "Waiting"), ("free", "Free tests"), ("all", "All")]


def conversations(request):
    from django.db.models import OuterRef, Subquery

    from portal.models import Message

    last = Message.objects.filter(project=OuterRef("pk")).order_by("-created", "-id")
    qs = Project.objects.select_related("client").annotate(
        last_body=Subquery(last.values("body")[:1]),
        last_kind=Subquery(last.values("kind")[:1]),
        last_from_staff=Subquery(last.values("from_staff")[:1]),
    )
    show = request.GET.get("show", "open")
    q = request.GET.get("q", "").strip()
    if show == "unread":
        qs = qs.filter(pk__in=unread_projects().values("pk"))
    elif show == "free":
        qs = qs.filter(is_free_test=True)
    elif show == "open":
        qs = qs.exclude(status=Project.Status.CLOSED)
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(client__email__icontains=q) | Q(client__first_name__icontains=q) | Q(client__last_name__icontains=q))
    return {"convos": qs[:80], "show": show, "q": q, "convo_tabs": CONVO_TABS}


@staff_required
def convos(request):
    """The conversation list, refreshed by the chat pages every few seconds."""
    ctx = conversations(request)
    active = request.GET.get("active", "")
    ctx["project"] = Project(pk=int(active)) if active.isdigit() else None
    return JsonResponse({"html": render_to_string("hq/_convo_items.html", ctx), "unread": unread_projects().count()})


@staff_required
def inbox(request):
    return render(request, "hq/inbox.html", {**conversations(request), "nav": "inbox"})


@staff_required
def project(request, pk):
    project = get_object_or_404(Project.objects.select_related("client", "service", "client__client_profile"), pk=pk)
    ctx = thread_context(request, project)
    ctx.update(open_project(request, project))
    ctx.update(conversations(request))
    ctx.update({"status_form": StatusForm(instance=project), "deadline_form": DeadlineForm(instance=project),
                "nav": "inbox", "project": project, "now": timezone.now()})
    return render(request, "hq/project.html", ctx)


@staff_required
@require_POST
def project_status(request, pk):
    project = get_object_or_404(Project, pk=pk)
    form = StatusForm(request.POST, instance=project)
    if form.is_valid():
        form.save()
        messages.success(request, f"Marked as {project.get_status_display().lower()}.")
    return redirect("hq:project", pk=pk)


@staff_required
def clients(request):
    people = (
        User.objects.filter(is_staff=False)
        .select_related("client_profile")
        .annotate(n_projects=Count("projects"))
        .order_by("-date_joined")
    )
    q = request.GET.get("q", "").strip()
    if q:
        people = people.filter(Q(email__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(client_profile__company__icontains=q))
    return render(request, "hq/clients.html", {"people": people, "q": q, "nav": "clients"})


# ---------- Deliveries ----------

def pending_deliveries():
    """Projects whose work hasn't gone back to the client yet."""
    from portal.models import Attachment

    sent_back = Attachment.objects.filter(project=OuterRef("pk"), from_staff=True, is_uploaded=True)
    approved = Quote.objects.filter(project=OuterRef("pk"), status=Quote.Status.APPROVED)
    return (
        Project.objects.exclude(status__in=[Project.Status.DELIVERED, Project.Status.CLOSED])
        .annotate(sent_back=Exists(sent_back), has_quote=Exists(approved),
                  photos=Subquery(approved.order_by("-approved_at").values("photos")[:1]))
        # A free test is done once its sample has gone back, until a quote turns it into a paid job.
        .exclude(Q(is_free_test=True) & Q(sent_back=True) & Q(has_quote=False))
    )


def due_soon_count():
    return pending_deliveries().filter(deadline__lt=timezone.now() + timedelta(hours=24)).count()


DELIVERY_TABS = [("due", "All with a deadline"), ("overdue", "Overdue"), ("today", "Next 24 hours"), ("none", "No deadline")]


@staff_required
def deliveries(request):
    now = timezone.now()
    base = pending_deliveries().select_related("client", "client__client_profile")
    show = request.GET.get("show", "due")
    counts = {
        "overdue": base.filter(deadline__lt=now).count(),
        "today": base.filter(deadline__gte=now, deadline__lt=now + timedelta(hours=24)).count(),
        "none": base.filter(deadline__isnull=True).count(),
    }
    counts["due"] = base.filter(deadline__isnull=False).count()
    items = base
    if show == "overdue":
        items = items.filter(deadline__lt=now)
    elif show == "today":
        items = items.filter(deadline__gte=now, deadline__lt=now + timedelta(hours=24))
    elif show == "none":
        items = items.filter(deadline__isnull=True).order_by("-last_message_at")
    else:
        show = "due"
        items = items.filter(deadline__isnull=False)
    if show != "none":
        items = items.order_by("deadline")
    return render(request, "hq/deliveries.html", {
        "items": items[:200], "show": show, "tabs": DELIVERY_TABS, "counts": counts, "now": now, "nav": "deliveries",
    })


@staff_required
@require_POST
def set_deadline(request, pk):
    project = get_object_or_404(Project, pk=pk)
    form = DeadlineForm(request.POST, instance=project)
    if form.is_valid():
        form.save()
        if project.deadline:
            when = timezone.localtime(project.deadline)
            messages.success(request, f"Deadline set: {when.day} {when:%b}, {when:%I:%M %p} (Dhaka time).")
        else:
            messages.info(request, "Deadline removed.")
    else:
        messages.error(request, "Pick a date and time for the deadline.")
    nxt = request.POST.get("next", "")
    if nxt.startswith("/hq/"):
        return redirect(nxt)
    return redirect("hq:project", pk=pk)


# ---------- Payments ----------

def _month_start():
    return timezone.localtime().replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def _sum(qs):
    return qs.aggregate(s=Sum("amount_cents"))["s"] or 0


PAY_TABS = [("open", "Open"), ("reported", "To confirm"), ("confirmed", "Received"), ("all", "All")]


@staff_required
def payments(request):
    show = request.GET.get("show", "open")
    items = Payment.objects.select_related("project", "project__client")
    if show == "reported":
        items = items.filter(status=Payment.Status.REPORTED)
    elif show == "confirmed":
        items = items.filter(status=Payment.Status.CONFIRMED).order_by("-confirmed_at")
    elif show == "open":
        items = items.filter(status__in=Payment.OPEN)
    stats = {
        "to_confirm": Payment.objects.filter(status=Payment.Status.REPORTED).count(),
        "waiting": Quote.money(_sum(Payment.objects.filter(status__in=Payment.OPEN))),
        "month": Quote.money(_sum(Payment.objects.filter(status=Payment.Status.CONFIRMED, confirmed_at__gte=_month_start()))),
        "all": Quote.money(_sum(Payment.objects.filter(status=Payment.Status.CONFIRMED))),
    }
    return render(request, "hq/payments.html", {
        "items": items[:200], "show": show, "tabs": PAY_TABS, "stats": stats,
        "pay": PaymentSettings.load(), "nav": "payments",
    })


@staff_required
def payment_settings(request):
    form = PaymentSettingsForm(request.POST or None, instance=PaymentSettings.load())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Payment settings saved. New and open payment requests use them right away.")
        return redirect("hq:payments")
    return render(request, "hq/payment_settings.html", {"form": form, "nav": "payments"})


# ---------- Website requests ----------

@staff_required
def tests(request):
    items = Project.objects.filter(is_free_test=True).select_related("client", "service").annotate(
        n_files=Count("files", filter=Q(files__is_uploaded=True, files__from_staff=False))
    )
    show = request.GET.get("show", "")
    if show == "unread":
        items = items.filter(pk__in=unread_projects().values("pk"))
    elif show in Project.Status.values:
        items = items.filter(status=show)
    return render(request, "hq/tests.html", {
        "items": items, "show": show, "statuses": Project.Status.choices,
        "legacy": TrialRequest.objects.select_related("service").annotate(n_files=Count("files")),
        "nav": "tests",
    })


@staff_required
def test_detail(request, pk):
    item = get_object_or_404(TrialRequest.objects.select_related("service"), pk=pk)
    if request.method == "POST":
        status = request.POST.get("status")
        if status in dict(TrialRequest.STATUS):
            item.status = status
            item.save(update_fields=["status"])
            messages.success(request, "Status saved.")
        return redirect("hq:test", pk=pk)
    return render(request, "hq/test_detail.html", {"item": item, "statuses": TrialRequest.STATUS, "nav": "tests"})


@staff_required
def inquiries(request):
    if request.method == "POST":
        ContactMessage.objects.filter(pk=request.POST.get("id")).update(handled=request.POST.get("handled") == "1")
        return redirect(request.get_full_path())
    items = ContactMessage.objects.order_by("handled", "-created")
    return render(request, "hq/inquiries.html", {"items": items, "nav": "inquiries"})


# ---------- Contacts ----------

@staff_required
def contacts(request):
    items = Contact.objects.all()
    q = request.GET.get("q", "").strip()
    show = request.GET.get("show", "")
    if q:
        items = items.filter(Q(email__icontains=q) | Q(name__icontains=q) | Q(company__icontains=q))
    if show == "subscribed":
        items = items.filter(subscribed=True)
    elif show == "unsubscribed":
        items = items.filter(subscribed=False)
    elif show in Contact.Source.values:
        items = items.filter(source=show)

    if request.GET.get("export") == "csv":
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="contacts.csv"'
        writer = csv.writer(response)
        writer.writerow(["email", "name", "company", "source", "subscribed", "added"])
        for c in items:
            writer.writerow([c.email, c.name, c.company, c.get_source_display(), "yes" if c.subscribed else "no", c.created.date()])
        return response

    form = ContactForm(request.POST or None, initial={"subscribed": True})
    if request.method == "POST":
        if "toggle" in request.POST:
            c = get_object_or_404(Contact, pk=request.POST["toggle"])
            if c.subscribed:
                c.unsubscribe()
            elif c.mail_problem:
                messages.error(request, f"{c.email}: {c.get_mail_problem_display().lower()}, so campaigns stay off for this address.")
            else:
                c.subscribed, c.unsubscribed_at = True, None
                c.save(update_fields=["subscribed", "unsubscribed_at"])
            return redirect(request.get_full_path())
        if form.is_valid():
            contact = form.save(commit=False)
            contact.source = Contact.Source.MANUAL
            contact.save()
            messages.success(request, f"Added {contact.email}.")
            return redirect("hq:contacts")
    counts = {
        "all": Contact.objects.count(),
        "subscribed": Contact.objects.filter(subscribed=True).count(),
        "to_confirm": Payment.objects.filter(status=Payment.Status.REPORTED).count(),
        "due_soon": due_soon_count(),
        "received_month": Quote.money(_sum(Payment.objects.filter(status=Payment.Status.CONFIRMED, confirmed_at__gte=_month_start()))),
        "waiting": Quote.money(_sum(Payment.objects.filter(status__in=Payment.OPEN))),
    }
    return render(request, "hq/contacts.html", {
        "items": items[:500], "total": items.count(), "q": q, "show": show, "form": form,
        "counts": counts, "sources": Contact.Source.choices, "nav": "contacts",
    })


@staff_required
def contacts_import(request):
    form = ImportForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        added = updated = 0
        for email, name, company in form.rows():
            exists = Contact.objects.filter(email=email).exists()
            contact = Contact.remember(email, name, company, Contact.Source.IMPORT, opted_in=False)
            if not exists:
                contact.subscribed = True
                contact.save(update_fields=["subscribed"])
                added += 1
            else:
                updated += 1
        messages.success(request, f"Added {added} new contacts. {updated} were already in the list and were left as they were.")
        return redirect("hq:contacts")
    return render(request, "hq/contacts_import.html", {"form": form, "nav": "contacts"})


# ---------- Campaigns ----------

@staff_required
def campaigns(request):
    return render(request, "hq/campaigns.html", {
        "items": Campaign.objects.all(), "nav": "campaigns", "sending_ready": sending_ready(),
        "subscribed": Contact.objects.filter(subscribed=True).count(),
        "to_confirm": Payment.objects.filter(status=Payment.Status.REPORTED).count(),
        "due_soon": due_soon_count(),
        "received_month": Quote.money(_sum(Payment.objects.filter(status=Payment.Status.CONFIRMED, confirmed_at__gte=_month_start()))),
        "waiting": Quote.money(_sum(Payment.objects.filter(status__in=Payment.OPEN))),
    })


@staff_required
def campaign_edit(request, pk=None):
    campaign = get_object_or_404(Campaign, pk=pk) if pk else None
    if campaign and campaign.status != Campaign.Status.DRAFT:
        messages.info(request, "This campaign has been sent, so it can't be changed. Make a copy instead.")
        return redirect("hq:campaign", pk=campaign.pk)
    form = CampaignForm(request.POST or None, instance=campaign)
    if request.method == "POST" and form.is_valid():
        campaign = form.save()
        messages.success(request, "Saved.")
        return redirect("hq:campaign", pk=campaign.pk)
    return render(request, "hq/campaign_edit.html", {"form": form, "campaign": campaign, "nav": "campaigns"})


@staff_required
def campaign(request, pk):
    campaign = get_object_or_404(Campaign, pk=pk)
    sample = campaign.recipients().first() or Contact(email="preview@example.com", name="Anna Berg")
    preview = emails.build(campaign, sample, base_url(request))
    return render(request, "hq/campaign.html", {
        "campaign": campaign,
        "preview_html": preview.alternatives[0][0],
        "audience_count": campaign.recipients().count(),
        "sending_ready": sending_ready(),
        "nav": "campaigns",
    })


@staff_required
@require_POST
def campaign_test(request, pk):
    campaign = get_object_or_404(Campaign, pk=pk)
    to = (request.POST.get("to") or request.user.email or "").strip()
    if not to:
        messages.error(request, "Add an email address to send the test to.")
        return redirect("hq:campaign", pk=pk)
    contact = Contact(email=to, name=request.user.get_full_name() or "")
    msg = emails.build(campaign, contact, base_url(request))
    msg.subject = f"[Test] {msg.subject}"
    try:
        send_batch([msg])
        messages.success(request, f"Test sent to {to}.")
    except Exception as exc:
        log.exception("Test email failed")
        messages.error(request, f"The test didn't send: {getattr(exc, 'text', exc)}")
    return redirect("hq:campaign", pk=pk)


@staff_required
@require_POST
def campaign_copy(request, pk):
    old = get_object_or_404(Campaign, pk=pk)
    new = Campaign.objects.create(
        subject=old.subject, preview_text=old.preview_text, body=old.body,
        button_text=old.button_text, button_url=old.button_url, audience=old.audience,
    )
    return redirect("hq:campaign_edit", pk=new.pk)


@staff_required
@require_POST
def campaign_start(request, pk):
    campaign = get_object_or_404(Campaign, pk=pk)
    if not sending_ready():
        messages.error(request, "Email sending isn't set up yet. Add the Amazon SES keys to the Worker first.")
        return redirect("hq:campaign", pk=pk)
    if campaign.status == Campaign.Status.DRAFT:
        campaign.status = Campaign.Status.SENDING
        campaign.total = campaign.recipients().count()
        campaign.started_at = timezone.now()
        campaign.save(update_fields=["status", "total", "started_at"])
    return redirect("hq:campaign", pk=pk)


@staff_required
@require_POST
def campaign_send_batch(request, pk):
    """Send the next batch. The campaign page calls this in a loop until done."""
    campaign = get_object_or_404(Campaign, pk=pk)
    if campaign.status != Campaign.Status.SENDING:
        return JsonResponse({"error": "This campaign isn't sending."}, status=400)
    batch = list(campaign.recipients().filter(id__gt=campaign.last_contact_id)[:batch_size()])
    if batch:
        site = base_url(request)
        try:
            accepted = send_batch([emails.build(campaign, c, site) for c in batch])
        except HttpError as exc:
            log.error("Campaign %s batch failed: %s", campaign.pk, exc)
            return JsonResponse({"error": f"The email service refused the batch: {exc.text[:200]}"}, status=502)
        except Exception as exc:
            log.exception("Campaign %s batch failed", campaign.pk)
            return JsonResponse({"error": str(exc)[:200]}, status=502)
        campaign.sent_count += accepted
        campaign.last_contact_id = batch[-1].pk
    done = not campaign.recipients().filter(id__gt=campaign.last_contact_id).exists()
    if done:
        campaign.status = Campaign.Status.SENT
        campaign.finished_at = timezone.now()
    campaign.save(update_fields=["sent_count", "last_contact_id", "status", "finished_at"])
    return JsonResponse({"sent": campaign.sent_count, "total": campaign.total, "done": done})


# ---------- Unsubscribe (public) ----------

@csrf_exempt
def unsubscribe(request, token):
    contact = Contact.objects.filter(token=token).first()
    if contact is None:
        raise Http404
    if request.method == "POST":
        contact.unsubscribe()
        if request.POST.get("List-Unsubscribe") == "One-Click":
            return HttpResponse("Unsubscribed.")
        return render(request, "hq/unsubscribed.html", {"contact": contact, "done": True})
    return render(request, "hq/unsubscribed.html", {"contact": contact, "done": not contact.subscribed})


# ---------- Email (hello@ in HQ) ----------

MAIL_MAX_MB = 8


def _mail_files_ok(request, files):
    if sum(f.size for f in files) > MAIL_MAX_MB * 1024 * 1024:
        messages.error(request, f"Attachments can be up to {MAIL_MAX_MB} MB in all. For bigger files, send a link.")
        return False
    return True


def _mail_extras(request):
    """The optional button and design choice sent with a mail from HQ."""
    return {
        "button_text": (request.POST.get("button_text") or "").strip()[:60],
        "button_url": (request.POST.get("button_url") or "").strip(),
        "design": request.POST.get("plain") != "1" and request.POST.get("style") != "plain",
        "style": _style(request),
    }


def _style(request):
    """The look chosen for the mail (Designed unless another is picked); an old form's Plain text box still counts."""
    from .mail import STYLES

    if request.POST.get("plain") == "1":
        return "plain"
    style = request.POST.get("style") or "designed"
    return style if style in dict(STYLES) else "designed"


def _mail_ok(request, subject, body, extras):
    """Say what's wrong before sending: blanks left from a template, or a button link that isn't a web address."""
    from django.core.exceptions import ValidationError
    from django.core.validators import URLValidator

    from . import mail

    blanks = mail.unfilled(subject, body, extras["button_text"])
    if blanks:
        messages.error(request, "Fill in " + ", ".join(blanks) + " first. Nothing was sent.")
        return False
    if extras["button_url"]:
        try:
            URLValidator(schemes=["http", "https"])(extras["button_url"])
        except ValidationError:
            messages.error(request, "The button link has to be a full web address, starting with https://")
            return False
    return True


def _send_key():
    """A fresh one-time key for a mail form (see SendKey)."""
    import secrets

    return secrets.token_urlsafe(18)


def _tpl_dict(t):
    return {"id": t.pk, "name": t.name, "subject": t.subject, "body": t.body, "button_text": t.button_text, "button_url": t.button_url}


def _turn_order(versions):
    """A set's versions in the order they take turns: never sent first, then the one sent longest ago."""
    return sorted(versions, key=lambda t: (t.last_sent_at is not None, t.last_sent_at.timestamp() if t.last_sent_at else 0, t.order, t.pk))


def _mail_templates():
    """The templates to pick from. A set shows once, holding the version whose turn it is."""
    from .models import MailTemplate

    out, sets = [], {}
    for t in MailTemplate.objects.all():
        if not t.rotation:
            out.append(_tpl_dict(t))
            continue
        if t.rotation not in sets:
            sets[t.rotation] = []
            out.append({"set": t.rotation})  # filled in below, in the set's place
        sets[t.rotation].append(t)
    for i, item in enumerate(out):
        if "set" in item:
            versions = sets[item["set"]]
            nxt = _turn_order(versions)[0]
            out[i] = {**_tpl_dict(nxt), "name": f"{item['set']} ({len(versions)} versions)" if len(versions) > 1 else item["set"],
                      "version": versions.index(nxt) + 1, "versions": len(versions)}
    return out


def _template_sent(request):
    """The mail just sent started from this template: in a set, the next mail gets the next version."""
    from .models import MailTemplate

    pk = (request.POST.get("template") or "").strip()
    if pk.isdigit():
        tpl = MailTemplate.objects.filter(pk=int(pk)).first()
        if tpl:
            tpl.mark_sent()


MAIL_TABS = [
    ("inbox", "Inbox"), ("needs_reply", "Needs reply"), ("unread", "Unread"),
    ("starred", "Starred"), ("mine", "Mine"), ("archived", "Archived"),
]


def _mail_threads(request, show):
    """The conversations one tab of the inbox shows, with their last message's direction annotated."""
    from .models import MailMessage, MailThread

    last = MailMessage.objects.filter(thread=OuterRef("pk")).order_by("-created", "-id")
    threads = MailThread.objects.annotate(last_direction=Subquery(last.values("direction")[:1]))
    if show == "archived":
        return threads.filter(archived=True), last
    threads = threads.filter(archived=False)
    if show == "unread":
        threads = threads.filter(unread=True)
    elif show == "needs_reply":
        threads = threads.filter(last_direction=MailMessage.IN)
    elif show == "starred":
        threads = threads.filter(starred=True)
    elif show == "mine":
        threads = threads.filter(assigned_to=request.user)
    return threads, last


@staff_required
def mail_list(request):
    from . import mail
    from .models import MailMessage, MailThread

    show = request.GET.get("show", "inbox")
    if show not in dict(MAIL_TABS):
        show = "inbox"
    threads, last = _mail_threads(request, show)
    q = (request.GET.get("q") or "").strip()
    if q:
        matches = MailMessage.objects.filter(Q(body__icontains=q) | Q(from_name__icontains=q)).values("thread_id")
        threads = threads.filter(
            Q(contact_email__icontains=q) | Q(contact_name__icontains=q) | Q(subject__icontains=q) | Q(pk__in=matches)
        )
    threads = threads.select_related("assigned_to").annotate(
        snippet=Subquery(last.values("body")[:1]),
        count=Count("messages"),
        files=Count("messages__attachments", filter=Q(messages__attachments__content_id="")),
    ).order_by("-last_at", "-id")  # GROUP BY drops the model's default order, so newest first is set here
    threads = list(threads[:100])
    today = timezone.localdate()
    for t in threads:
        t.preview = mail.preview_text(t.snippet)
        t.when = timezone.localtime(t.last_at)
        t.is_today = t.when.date() == today
    open_threads = MailThread.objects.filter(archived=False)
    counts = {
        "inbox": open_threads.count(),
        "unread": open_threads.filter(unread=True).count(),
        "needs_reply": _mail_threads(request, "needs_reply")[0].count(),
        "mine": open_threads.filter(assigned_to=request.user).count(),
    }
    latest = MailThread.objects.order_by("-last_at").values_list("last_at", flat=True).first()
    return render(request, "hq/mail_list.html", {
        "threads": threads, "show": show, "q": q, "nav": "mail", "counts": counts, "tabs": MAIL_TABS,
        "sending_ready": sending_ready(), "studio_email": settings.STUDIO["email"],
        "latest": latest.isoformat() if latest else "",
    })


@staff_required
@require_POST
def mail_bulk(request):
    """Act on the ticked conversations: archive, read or unread, star, delete. Also the star on one row."""
    from .models import MailThread

    back = request.POST.get("next") or reverse("hq:mail")
    if not back.startswith("/hq/"):
        back = reverse("hq:mail")
    if request.POST.get("toggle_star"):
        thread = get_object_or_404(MailThread, pk=request.POST["toggle_star"])
        MailThread.objects.filter(pk=thread.pk).update(starred=not thread.starred)
        if request.headers.get("x-requested-with") == "fetch":
            return JsonResponse({"starred": not thread.starred})
        return redirect(back)
    ids = [int(i) for i in request.POST.getlist("ids") if str(i).isdigit()]
    action = request.POST.get("action")
    threads = MailThread.objects.filter(pk__in=ids)
    updates = {
        "archive": {"archived": True}, "inbox": {"archived": False}, "read": {"unread": False},
        "unread": {"unread": True}, "star": {"starred": True}, "unstar": {"starred": False},
    }
    if not ids:
        messages.error(request, "Tick one or more conversations first.")
    elif action in updates:
        n = threads.update(**updates[action])
        messages.success(request, f"{n} conversation{'s' if n != 1 else ''} updated.")
    elif action == "delete":
        n = 0
        for thread in threads:
            thread.delete_with_files()
            n += 1
        messages.success(request, f"Deleted {n} conversation{'s' if n != 1 else ''} for good.")
    return redirect(back)


@staff_required
def mail_updates(request):
    """For the open inbox page: has new mail come in since it loaded?"""
    from .models import MailThread

    latest = MailThread.objects.order_by("-last_at").values_list("last_at", flat=True).first()
    unread = MailThread.objects.filter(archived=False, unread=True).count()
    response = JsonResponse({"latest": latest.isoformat() if latest else "", "unread": unread})
    response["Cache-Control"] = "no-store"
    return response


def _newer_than_seen(thread, seen):
    """The newest message added after the one the writer saw when the page loaded, if any."""
    try:
        seen = int(seen)
    except (TypeError, ValueError):
        return None
    return thread.messages.filter(pk__gt=seen).select_related("sent_by").order_by("-pk").first()


WRITING_SECONDS = 45  # a "writing" note older than this is stale


@staff_required
def mail_live(request, pk):
    """For an open conversation: who else is writing a reply, and has a new message come in.
    POST marks the person as writing (the page sends it while they type)."""
    from datetime import timedelta

    from .models import MailThread

    thread = get_object_or_404(MailThread.objects.select_related("replying_by"), pk=pk)
    now = timezone.now()
    if request.method == "POST":
        if request.POST.get("stop"):
            MailThread.objects.filter(pk=pk, replying_by=request.user).update(replying_by=None, replying_at=None)
        else:
            MailThread.objects.filter(pk=pk).update(replying_by=request.user, replying_at=now)
        return JsonResponse({"ok": True})
    writing = ""
    if thread.replying_by_id and thread.replying_by_id != request.user.pk and thread.replying_at and now - thread.replying_at < timedelta(seconds=WRITING_SECONDS):
        writing = thread.replying_by.get_full_name() or thread.replying_by.username
    newer = _newer_than_seen(thread, request.GET.get("seen"))
    data = {"writing": writing, "new": bool(newer)}
    if newer is not None:
        data["new_who"] = newer.who if newer.direction == newer.OUT else (newer.from_name or newer.from_email)
        data["new_out"] = newer.direction == newer.OUT
    response = JsonResponse(data)
    response["Cache-Control"] = "no-store"
    return response


@staff_required
def mail_thread(request, pk):
    from . import mail
    from .models import MailThread

    thread = get_object_or_404(MailThread, pk=pk)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "archive":
            MailThread.objects.filter(pk=pk).update(archived=not thread.archived)
            messages.success(request, "Moved back to the inbox." if thread.archived else "Archived.")
            return redirect("hq:mail")
        if action == "unread":
            MailThread.objects.filter(pk=pk).update(unread=True)
            return redirect("hq:mail")
        if action == "star":
            MailThread.objects.filter(pk=pk).update(starred=not thread.starred)
            return redirect("hq:mail_thread", pk=pk)
        if action == "assign":
            who = User.objects.filter(pk=request.POST.get("assigned_to") or 0, is_staff=True).first()
            MailThread.objects.filter(pk=pk).update(assigned_to=who)
            messages.success(request, f"Assigned to {who.get_full_name() or who.username}." if who else "No one assigned.")
            return redirect("hq:mail_thread", pk=pk)
        if action == "delete":
            thread.delete_with_files()
            messages.success(request, "Conversation deleted.")
            return redirect("hq:mail")
        body = (request.POST.get("body") or "").strip()
        files = request.FILES.getlist("files")
        extras = _mail_extras(request)
        sender = mail.pick_sender(request.user, request.POST.get("sender"), thread)
        newer = _newer_than_seen(thread, request.POST.get("seen"))
        if newer is not None:
            # Someone answered (or the client wrote again) while this reply was being written: show it first.
            who = newer.who if newer.direction == newer.OUT else (newer.from_name or newer.from_email)
            did = "replied" if newer.direction == newer.OUT else "wrote again"
            messages.warning(
                request,
                f"Not sent yet: {who} {did} at {timezone.localtime(newer.created):%H:%M} while you were writing. "
                "Read it below. Your reply is kept; press Send reply again if it still fits.",
            )
        elif not body:
            messages.error(request, "Write a reply first.")
        elif not sending_ready():
            messages.error(request, "Email sending isn't set up yet, so nothing was sent.")
        elif not SendKey.claim(request.POST.get("send_key")):
            messages.info(request, "That reply was already sent.")  # the same form sent twice: once is enough
            return redirect("hq:mail_thread", pk=pk)
        elif _mail_ok(request, "", body, extras) and _mail_files_ok(request, files):
            try:
                mail.send(thread, request.user, body, files, sender=sender, **extras)
            except Exception as exc:  # noqa: BLE001 - show the email service's answer
                log.exception("Mail reply failed")
                messages.error(request, f"Not sent: {getattr(exc, 'text', str(exc))[:200]}")
            else:
                _template_sent(request)
                messages.success(request, f"Sent to {thread.contact_email} from {sender.email if sender else settings.STUDIO['email']}.")
                return redirect("hq:mail_thread", pk=pk)
        # Not sent: keep what was written so nothing has to be typed again.
        request.session["mail_draft"] = {"thread": pk, "body": body, "sender": sender.pk if sender else "", **extras}
        return redirect("hq:mail_thread", pk=pk)
    draft = request.session.pop("mail_draft", None) or {}
    if thread.unread:
        MailThread.objects.filter(pk=pk).update(unread=False)
    client = User.objects.filter(email__iexact=thread.contact_email, is_staff=False).first()
    items = list(thread.messages.prefetch_related("attachments").select_related("sent_by"))
    for m in items:
        m.main, m.quoted = mail.split_quote(m.body)
        m.files = [a for a in m.attachments.all() if not (m.html and a.content_id)]
    senders = mail.senders_for(request.user)
    chosen = mail.pick_sender(request.user, draft.get("sender"), thread) if draft.get("thread") == pk else mail.default_sender(thread, request.user, senders)
    return render(request, "hq/mail_thread.html", {
        "thread": thread,
        "items": items,
        "senders": senders, "chosen_sender": chosen,
        "seen": items[-1].pk if items else 0,
        "client": client,
        "client_project": Project.objects.filter(client=client).order_by("-last_message_at").first() if client else None,
        "sending_ready": sending_ready(), "nav": "mail", "max_mb": MAIL_MAX_MB,
        "templates": _mail_templates(), "draft": draft if draft.get("thread") == pk else {}, "send_key": _send_key(),
        "team": User.objects.filter(is_staff=True, is_active=True).order_by("first_name", "username"),
    })


@staff_required
def mail_new(request):
    from django.core.validators import validate_email
    from django.core.exceptions import ValidationError

    from . import mail
    from .models import MailThread

    form = {"to": request.GET.get("to", ""), "subject": "", "body": "", "button_text": "", "button_url": "", "design": True, "style": "designed"}
    if request.method == "POST":
        extras = _mail_extras(request)
        form = {**{k: (request.POST.get(k) or "").strip() for k in ("to", "subject", "body")}, **extras}
        files = request.FILES.getlist("files")
        try:
            validate_email(form["to"])
        except ValidationError:
            messages.error(request, "Check the email address.")
        else:
            if not form["subject"] or not form["body"]:
                messages.error(request, "Add a subject and a message.")
            elif not sending_ready():
                messages.error(request, "Email sending isn't set up yet, so nothing was sent.")
            elif not SendKey.claim(request.POST.get("send_key")):
                messages.info(request, f"That email to {form['to']} was already sent.")
                return redirect("hq:mail")
            elif _mail_ok(request, form["subject"], form["body"], extras) and _mail_files_ok(request, files):
                contact = User.objects.filter(email__iexact=form["to"]).first()
                thread = MailThread.objects.create(
                    subject=form["subject"], subject_key=mail.subject_key(form["subject"]),
                    contact_email=form["to"].lower(), contact_name=contact.get_full_name() if contact else "", unread=False,
                )
                try:
                    mail.send(thread, request.user, form["body"], files, subject=form["subject"],
                              sender=mail.pick_sender(request.user, request.POST.get("sender")), **extras)
                except Exception as exc:  # noqa: BLE001
                    thread.delete()
                    log.exception("New mail failed")
                    messages.error(request, f"Not sent: {getattr(exc, 'text', str(exc))[:200]}")
                else:
                    _template_sent(request)
                    messages.success(request, f"Sent to {form['to']}.")
                    return redirect("hq:mail_thread", pk=thread.pk)
    return render(request, "hq/mail_new.html", {
        "form": form, "nav": "mail", "sending_ready": sending_ready(), "max_mb": MAIL_MAX_MB,
        "from_email": settings.DEFAULT_FROM_EMAIL, "templates": _mail_templates(), "send_key": _send_key(),
        "senders": mail.senders_for(request.user),
        "chosen_sender": mail.pick_sender(request.user, request.POST.get("sender") if request.method == "POST" else ""),
    })


@staff_required
def mail_templates(request):
    """Saved emails the team starts from, and the name each person signs with."""
    from .models import MailTemplate

    editing = None
    if request.GET.get("edit"):
        editing = get_object_or_404(MailTemplate, pk=request.GET["edit"])
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "signature":
            request.user.first_name = (request.POST.get("first_name") or "").strip()[:150]
            request.user.last_name = (request.POST.get("last_name") or "").strip()[:150]
            request.user.save(update_fields=["first_name", "last_name"])
            messages.success(request, "Saved. Your emails are signed " + mail_sender(request.user) + ".")
            return redirect("hq:mail_templates")
        obj = get_object_or_404(MailTemplate, pk=request.POST["id"]) if request.POST.get("id") else MailTemplate()
        if action == "delete" and obj.pk:
            obj.delete()
            messages.success(request, f"Deleted “{obj.name}”.")
            return redirect("hq:mail_templates")
        if action == "copy" and obj.pk:
            # A new version of the same mail: same set (a set is made if it had none), then edit the wording.
            if not obj.rotation:
                obj.rotation = obj.name[:80]
                obj.save(update_fields=["rotation"])
            count = MailTemplate.objects.filter(rotation=obj.rotation).count()
            copy = MailTemplate.objects.create(
                name=f"{obj.rotation} {count + 1}"[:80], subject=obj.subject, body=obj.body, button_text=obj.button_text,
                button_url=obj.button_url, rotation=obj.rotation, order=(MailTemplate.objects.aggregate(m=Max("order"))["m"] or 0) + 1,
            )
            messages.success(request, f"Made “{copy.name}”. Change the wording so it reads differently from the others.")
            return redirect(f"{reverse('hq:mail_templates')}?edit={copy.pk}#tpl-form")
        for field in ("name", "subject", "body", "button_text", "button_url", "rotation"):
            setattr(obj, field, (request.POST.get(field) or "").strip())
        if not obj.pk:
            obj.order = (MailTemplate.objects.aggregate(m=Max("order"))["m"] or 0) + 1
        try:
            obj.full_clean()
        except ValidationError as exc:
            messages.error(request, " ".join(f"{k.replace('_', ' ').capitalize()}: {' '.join(v)}" for k, v in exc.message_dict.items()))
            editing = obj
        else:
            obj.save()
            messages.success(request, f"Saved “{obj.name}”.")
            return redirect("hq:mail_templates")
    items = list(MailTemplate.objects.all())
    sets = {}
    for t in items:
        if t.rotation:
            sets.setdefault(t.rotation, []).append(t)
    up_next = {_turn_order(v)[0].pk for v in sets.values() if len(v) > 1}
    for t in items:
        t.up_next = t.pk in up_next
        t.set_size = len(sets.get(t.rotation, []))
    return render(request, "hq/mail_templates.html", {
        "items": items, "editing": editing, "nav": "mail", "sender": mail_sender(request.user), "set_names": sorted(sets),
    })


def mail_sender(user):
    from .mail import sender_name

    return sender_name(user)


@staff_required
def mail_preview(request):
    """Show an email the way it will arrive: a saved template (GET ?template=), or the form being written (POST)."""
    from . import mail
    from .models import MailTemplate, MailThread

    thread = None
    if request.method == "POST":
        data = {k: request.POST.get(k) or "" for k in ("subject", "body", "button_text", "button_url")}
        style = _style(request)
        design = style != "plain"
        if request.POST.get("thread"):
            thread = MailThread.objects.filter(pk=request.POST["thread"]).first()
        to = thread.contact_email if thread else (request.POST.get("to") or "").strip()
        name = mail.person_name(to, thread.contact_name if thread else "")
        if thread:
            data["subject"] = thread.subject if mail.REPLY_PREFIX.match(thread.subject or "") else f"Re: {thread.subject}"
    else:
        tpl = get_object_or_404(MailTemplate, pk=request.GET.get("template"))
        data = {k: getattr(tpl, k) for k in ("subject", "body", "button_text", "button_url")}
        design, name, style = True, "Alex", (request.GET.get("style") if request.GET.get("style") in ("designed", "simple") else "designed")
    quote = thread.messages.filter(direction="in").last() if thread else None
    sender = mail.pick_sender(request.user, request.POST.get("sender"), thread) if request.method == "POST" else None
    built = mail.compose(user=request.user, name=name, quote=quote, design=design, signer=sender.name if sender else "", first_contact=quote is None, style=style, **data)
    if not design:
        return render(request, "hq/mail_preview_plain.html", {"built": built})
    response = HttpResponse(built.html)
    response["Cache-Control"] = "private, no-store"
    return response


@staff_required
def mail_settings(request):
    """Where copies of new mail go, kept off the inbox page."""
    from .models import MailSettings, MailTemplate

    from . import mail
    from .models import MailSender

    obj = MailSettings.load()
    mail.studio_sender()  # the team address is always on the list
    if request.method == "POST" and request.POST.get("action", "").startswith("sender"):
        if not request.user.is_superuser:
            messages.error(request, "Only the master admin can change the send-from addresses.")
            return redirect("hq:mail_settings")
        return _save_senders(request)
    if request.method == "POST":
        obj.forward_to = "\n".join(a.strip() for a in (request.POST.get("forward_to") or "").replace(",", "\n").splitlines() if "@" in a)
        obj.save()
        messages.success(request, "Saved. New mail is copied to: " + (", ".join(obj.addresses()) or "nobody (HQ only)") + ".")
        return redirect("hq:mail_settings")
    return render(request, "hq/mail_settings.html", {
        "settings_obj": obj, "nav": "mail", "studio_email": settings.STUDIO["email"],
        "template_count": MailTemplate.objects.count(), "sender": mail_sender(request.user),
        "mail_senders": MailSender.objects.prefetch_related("users"),
        "team": User.objects.filter(is_staff=True, is_active=True).order_by("first_name", "username"),
        "domain": settings.STUDIO["email"].split("@")[-1],
    })


def _save_senders(request):
    """Add, change or remove a send-from address (master admin only)."""
    from django.core.exceptions import ValidationError
    from django.core.validators import validate_email

    from . import mail
    from .models import MailSender

    action = request.POST["action"]
    domain = settings.STUDIO["email"].split("@")[-1].lower()
    if action == "sender_add":
        address = (request.POST.get("email") or "").strip().lower()
        if "@" not in address:
            address = f"{address}@{domain}"
        try:
            validate_email(address)
        except ValidationError:
            messages.error(request, "Check the address.")
            return redirect("hq:mail_settings")
        if address.split("@")[-1] != domain:
            messages.error(request, f"Addresses have to end in @{domain}, the domain HQ sends from.")
            return redirect("hq:mail_settings")
        sender, created = MailSender.objects.get_or_create(email=address, defaults={"name": (request.POST.get("name") or "").strip()[:80]})
        messages.success(request, f"Added {address}." if created else f"{address} is already there.")
        return redirect("hq:mail_settings")
    sender = get_object_or_404(MailSender, pk=request.POST.get("id"))
    if action == "sender_delete":
        if sender.pk == mail.studio_sender().pk:
            messages.error(request, "The team address stays.")
        else:
            sender.delete()
            messages.success(request, f"Removed {sender.email}. Mail already sent from it stays in its conversations.")
        return redirect("hq:mail_settings")
    sender.name = (request.POST.get("name") or "").strip()[:80]
    sender.everyone = bool(request.POST.get("everyone"))
    sender.save(update_fields=["name", "everyone"])
    sender.users.set(User.objects.filter(pk__in=request.POST.getlist("users"), is_staff=True))
    messages.success(request, f"Saved {sender.email}.")
    return redirect("hq:mail_settings")


@staff_required
def mail_file(request, pk):
    from django.core.files.storage import default_storage
    from django.http import FileResponse

    from .models import MailAttachment

    att = get_object_or_404(MailAttachment, pk=pk)
    if not default_storage.exists(att.key):
        raise Http404
    # Pictures inside an email are shown in place; everything else downloads.
    inline = request.GET.get("inline") == "1" and att.content_type.startswith("image/") and att.content_type != "image/svg+xml"
    response = FileResponse(default_storage.open(att.key, "rb"), as_attachment=not inline, filename=att.name)
    if inline:
        response["Content-Type"] = att.content_type
    response["Cache-Control"] = "private, max-age=86400" if inline else "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


# What an email's own HTML may do inside HQ: show text, styles and pictures. No scripts, forms or frames.
MAIL_HTML_CSP = (
    "default-src 'none'; img-src 'self' https: http: data:; style-src 'unsafe-inline' https:; "
    "font-src https: data:; script-src 'none'; form-action 'none'; frame-ancestors 'self'; base-uri 'none'; "
    # allow-same-origin lets HQ's page size the frame to the mail; scripts still never run (no allow-scripts).
    "sandbox allow-same-origin allow-popups allow-popups-to-escape-sandbox"
)


@staff_required
@xframe_options_sameorigin
def mail_html(request, pk):
    """An email's designed version, shown in a locked-down frame on the conversation page."""
    from django.urls import reverse

    from .models import MailMessage

    message = get_object_or_404(MailMessage.objects.prefetch_related("attachments"), pk=pk)
    if not message.html:
        raise Http404
    markup = message.html
    for att in message.attachments.all():
        if att.content_id:
            markup = markup.replace(f"cid:{att.content_id}", reverse("hq:mail_file", args=[att.pk]) + "?inline=1")
    head = (
        '<meta charset="utf-8"><base target="_blank">'
        "<style>html,body{margin:0!important;padding:0;background:#fff;overflow-x:auto;}"
        "body{font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.5;color:#14153A;}"
        "img{max-width:100%;height:auto;}a{color:#2F4FE8;}</style>"
    )
    if re.search(r"(?i)<head[^>]*>", markup):
        markup = re.sub(r"(?i)(<head[^>]*>)", lambda m: m.group(1) + head, markup, count=1)
    else:
        markup = head + markup
    response = HttpResponse(markup, content_type="text/html; charset=utf-8")
    response["Content-Security-Policy"] = MAIL_HTML_CSP
    response["Cache-Control"] = "private, no-store"
    response["Referrer-Policy"] = "no-referrer"
    return response


@csrf_exempt
@require_POST
def ses_events(request):
    """Bounces and spam complaints from Amazon SES, through SNS. Only signed messages from our topic count."""
    import json

    from . import bounces, sns

    try:
        msg = json.loads(request.body or b"{}")
    except ValueError:
        return HttpResponse(status=400)
    if not isinstance(msg, dict) or not sns.verify(msg):
        log.warning("SES event refused: not signed by our SNS topic (%s)", msg.get("TopicArn") if isinstance(msg, dict) else "?")
        return HttpResponse(status=403)
    if msg.get("Type") == "SubscriptionConfirmation":
        return HttpResponse("confirmed" if sns.confirm(msg) else "not confirmed")
    if msg.get("Type") == "Notification":
        try:
            event = json.loads(msg.get("Message") or "{}")
        except ValueError:
            return HttpResponse(status=400)
        bounces.record(event)
    return HttpResponse("ok")


@staff_required
def pulse(request):
    """Sidebar counts and the newest client message and email, checked by every HQ page."""
    from portal.models import Project

    from .context_processors import pulse_marks
    from .models import MailThread

    data = {"chats": unread_projects().count(), "mail": MailThread.objects.filter(unread=True, archived=False).count(), **pulse_marks()}
    latest = Project.objects.filter(last_client_message_at__isnull=False).select_related("client").order_by("-last_client_message_at").first()
    if latest:
        data["chat_who"] = f"{latest.client.get_full_name() or latest.client.email}: {latest.title}"
        data["chat_link"] = latest.get_hq_url()
    newest = MailThread.objects.filter(unread=True, archived=False).order_by("-last_at").first()
    if newest:
        data["mail_who"] = f"{newest.contact_name or newest.contact_email}: {newest.subject}"
        data["mail_link"] = reverse("hq:mail_thread", args=[newest.pk])
    response = JsonResponse(data)
    response["Cache-Control"] = "no-store"
    return response
