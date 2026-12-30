import mimetypes
from datetime import timedelta
from io import StringIO
from pathlib import PurePosixPath

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.forms import UserCreationForm
from django.core.files.storage import default_storage
from django.core.mail import EmailMessage
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.generic import TemplateView

from hq.models import Contact

from .forms import ContactForm
from .models import FAQ, PortfolioItem, Service, ServicePrice, TeamMember, Testimonial, TrialRequest


def _portfolio():
    return PortfolioItem.objects.filter(service__is_active=True).for_display().select_related("service")


def _reel_rows(items):
    """Two rows for the sliding photo strips; with only a few photos both rows show all of them."""
    if len(items) >= 10:
        half = (len(items) + 1) // 2
        return [items[:half], items[half:]]
    if len(items) >= 4:
        return [items, items[len(items) // 2:] + items[: len(items) // 2]]
    return [items] if items else []


def home(request):
    items = list(_portfolio())
    hero = next((i for i in items if i.featured), items[0] if items else None)
    rest = [i for i in items if i is not hero]
    # One pair per service for the before/after lab, the next few for the grid of sliders.
    lab, seen = [], set()
    for item in rest:
        if item.service_id not in seen:
            lab.append(item)
            seen.add(item.service_id)
    lab = lab[:6]
    more = [i for i in rest if i not in lab][:6]
    # The hero rotates through the featured photo and one photo from each of a few other services.
    hero_items = [hero] if hero else []
    for item in lab:
        if len(hero_items) >= 4:
            break
        if hero and item.service_id == hero.service_id:
            continue
        hero_items.append(item)
    return render(
        request,
        "studio/home.html",
        {
            "hero_item": hero,
            "hero_items": hero_items,
            "lab_items": lab,
            "more_items": more,
            "reel_items": items[:16],
            "reel_rows": _reel_rows(items[:16]),
            "services": active_services(),
            "from_price": lowest_price(),
            "faqs": FAQ.objects.filter(show_on_home=True)[:5],
            "testimonials": list(Testimonial.for_site()[:6]),
        },
    )


def outsourcing(request):
    """For studios, agencies and big catalogs: outsourcing, white label, volume."""
    return render(request, "studio/outsourcing.html", {
        "services": active_services(),
        "from_price": lowest_price(),
        "testimonials": list(Testimonial.for_site()[:6]),
    })


def active_services():
    """Active services with their starting prices loaded in the same trip to the database."""
    return Service.objects.filter(is_active=True).prefetch_related("prices")


def lowest_price():
    """The lowest starting price on the site ("From $0.30 per photo"), or None."""
    prices = [p.simple for p in ServicePrice.objects.filter(service__is_active=True).only("simple")]
    return min(prices, default=None)


def services(request):
    return render(request, "studio/services.html", {"services": active_services()})


def price_questions(services, lowest):
    """Plain answers to the price questions people (and AI assistants) ask, built from the live prices."""
    from .templatetags.studio_tags import usd

    name = settings.STUDIO["name"]
    starts = [f"{s.title.lower()} from {usd(s.from_price)}" for s in services if s.from_price is not None]
    pairs = []
    if lowest is not None and starts:
        pairs.append((
            "How much does photo editing cost per image?",
            f"At {name} you pay per photo, from {usd(lowest)}. Starting prices: {', '.join(starts)}. "
            "A simple product on white costs the least; hair, lace, jewelry and fine detail cost more. "
            "The exact price per photo comes with your free test.",
        ))
    pairs += [
        ("Are bigger batches cheaper?",
         "Yes. Every job is priced on its own, and the price per photo is lower for bigger batches and for "
         "steady monthly volume. From about 2,000 photos a month you can also have a retoucher who works only "
         "on your photos, for a fixed monthly price."),
        ("What is included in the price?",
         "The edit, a check by a second retoucher before delivery, free revisions until the photo matches your "
         "brief, and the file types you ask for: layered PSD, TIFF, transparent PNG, JPG or WebP. Extras like "
         "shadows, color variants or retouching on top of a cutout are priced per photo and listed in your quote "
         "before we start."),
        ("How do I pay?",
         "By invoice in US dollars, per batch or once a month, paid by card or bank transfer. The free test needs "
         "no card."),
    ]
    return pairs


def pricing(request):
    services = list(active_services())
    rows = [price for s in services for price in s.prices.all()]
    lowest = lowest_price()
    return render(request, "studio/pricing.html", {
        "price_rows": rows, "from_price": lowest, "price_faqs": price_questions(services, lowest),
    })


def service_detail(request, slug):
    from django.template import TemplateDoesNotExist
    from django.template.loader import get_template

    from .content import SERVICE_FAQS, guides_for_service

    service = get_object_or_404(Service.objects.prefetch_related("prices"), slug=slug, is_active=True)
    items = [i for i in _portfolio() if i.service_id == service.id]
    others = Service.objects.filter(is_active=True).exclude(pk=service.pk)
    more = f"studio/service_more/{service.slug}.html"
    try:
        get_template(more)
    except TemplateDoesNotExist:
        more = None
    return render(
        request,
        "studio/service_detail.html",
        {
            "service": service, "items": items, "others": others, "more_template": more,
            "faqs": SERVICE_FAQS.get(service.slug, []), "guides": guides_for_service(service.slug),
        },
    )


# Landing pages for the two biggest kinds of work. Each shows the real before/after pairs of the
# services it covers (by service slug).
LANDINGS = {
    "product": {
        "template": "studio/landing/product_photo_editing.html",
        "services": ["background-removal", "clipping-path", "shadows-and-reflections", "jewelry-retouching", "color-correction"],
    },
    "masking": {
        "template": "studio/landing/image_masking.html",
        "services": ["background-removal", "clipping-path", "beauty-retouching"],
        "examples": False,  # no masking samples of our own yet: say what we do instead of showing other work
    },
    "clothing": {
        "template": "studio/landing/clothing_photo_editing.html",
        "services": ["ghost-mannequin", "color-correction", "beauty-retouching"],
        # Only the clothing photos of these services (no kitchens or sofas from color correction).
        "only": ("ghost", "shirt", "denim", "blouse", "tee", "dress"),
    },
}


def _landing(request, key):
    page = LANDINGS[key]
    services = [s for s in active_services() if s.slug in page["services"]]
    order = {slug: i for i, slug in enumerate(page["services"])}
    services.sort(key=lambda s: order[s.slug])
    ids = {s.id for s in services}
    items = sorted((i for i in _portfolio() if i.service_id in ids), key=lambda i: (order[i.service.slug], i.order))
    if page.get("only"):
        items = [i for i in items if any(w in (i.before_src or "").lower() for w in page["only"])]
    if page.get("examples") is False:
        items = []
    from django.conf import settings

    from .content import GUIDES, LANDING_FAQS
    from .templatetags.studio_tags import usd

    from_price = lowest_price()
    facts = {
        "from_price": usd(from_price) if from_price is not None else "a low price",
        "team_size": settings.STUDIO.get("team_size", ""), "daily_capacity": settings.STUDIO.get("daily_capacity", ""),
    }
    return render(request, page["template"], {
        "services": services, "items": items[:6], "from_price": from_price,
        "faqs": [(q.format(**facts), a.format(**facts)) for q, a in LANDING_FAQS[key]],
        "guides": [g for g in GUIDES if set(g["services"]) & set(page["services"])],
    })


def product_photo_editing(request):
    return _landing(request, "product")


def clothing_photo_editing(request):
    return _landing(request, "clothing")


def image_masking(request):
    return _landing(request, "masking")


def guides(request):
    from .content import GUIDES

    return render(request, "studio/guides/index.html", {"guides": GUIDES})


def guide_detail(request, slug):
    from .content import GUIDES, GUIDES_BY_SLUG

    guide = GUIDES_BY_SLUG.get(slug)
    if guide is None:
        raise Http404
    services = {s.slug: s for s in active_services()}
    return render(request, f"studio/guides/{slug}.html", {
        "guide": guide,
        "related_services": [services[s] for s in guide["services"] if s in services],
        "more_guides": [g for g in GUIDES if g["slug"] != slug],
    })


def work(request):
    items = _portfolio()
    active = request.GET.get("type", "")
    services_with_work = Service.objects.filter(is_active=True, portfolio_items__in=items).distinct()
    if active:
        items = items.filter(service__slug=active)
    return render(
        request,
        "studio/work.html",
        {"items": items, "filters": services_with_work, "active": active},
    )


def faq(request):
    groups = []
    for key, label in FAQ.TOPICS:
        questions = FAQ.objects.filter(topic=key)
        if questions:
            groups.append({"key": key, "label": label, "questions": questions})
    return render(request, "studio/faq.html", {"groups": groups})


def about(request):
    return render(request, "studio/about.html", {"team": TeamMember.objects.all(), "from_price": lowest_price()})


def free_test(request):
    """
    One free photo per client account, on one page: a visitor signs up, describes the job and
    attaches the photo in a single form. The free test becomes a project in their portal, where
    the retouched photo comes back in the same chat.

    With JavaScript the page sends the form first (no file), then uploads the photo at full
    quality straight to storage, the same way the project chat does. Without it, the photo comes
    with the form (up to PORTAL_DIRECT_MAX_MB).
    """
    from django.http import JsonResponse
    from django.middleware.csrf import get_token
    from django.urls import reverse

    from portal import google

    from . import r2
    from portal.forms import FreeTestForm, SignupForm
    from portal.models import Attachment, Message, Project
    from portal.views import create_client, notify, record_message

    slug = request.GET.get("service") or ""
    service = Service.objects.filter(slug=slug, is_active=True).first() if slug else None
    user = request.user
    if user.is_authenticated and user.is_staff:
        messages.info(request, "You're logged in as staff. Clients fill in the free test form; their requests appear here.")
        return redirect("hq:tests")
    if user.is_authenticated:
        used = user.projects.filter(is_free_test=True).first()
        if used:
            return render(request, "studio/free_test.html", {"used": used})

    is_ajax = request.headers.get("x-requested-with") == "fetch"
    max_mb = settings.PORTAL_MAX_FILE_MB if r2.configured() else settings.PORTAL_DIRECT_MAX_MB
    data = request.POST if request.method == "POST" else None
    form = FreeTestForm(data, initial={"service": service} if service else None)
    signup = None if user.is_authenticated else SignupForm(data)
    photo_error = ""
    if data is not None:
        ok = form.is_valid()
        ok = (signup.is_valid() if signup else True) and ok
        if ok and signup:
            from portal.views import _form_ok

            ok = _form_ok(request, signup)
        photo = request.FILES.get("photo")
        has_link = "http" in (data.get("notes") or "")
        if not is_ajax:
            if photo and photo.size > settings.PORTAL_DIRECT_MAX_MB * 1024 * 1024:
                photo_error = f"Photos sent this way can be up to {settings.PORTAL_DIRECT_MAX_MB} MB. Paste a Drive or WeTransfer link in the notes instead."
            elif not photo and not has_link:
                photo_error = "Add your photo, or paste a link to it in the notes."
        elif data.get("has_photo") != "1" and not has_link:
            photo_error = "Add your photo, or paste a link to it in the notes."
        if ok and not photo_error:
            if signup:
                user = create_client(request, signup.cleaned_data)
            d = form.cleaned_data
            label = d["service"].tab_label if d["service"] else "1 photo"
            # We promise the free photo back within 24 hours.
            project = Project.objects.create(client=user, is_free_test=True, service=d["service"], title=f"Free test: {label}",
                                             deadline=timezone.now() + timedelta(hours=24))
            lines = [d["notes"].strip(), "", f"Usual volume: {dict(TrialRequest.VOLUMES)[d['volume']]}"]
            if d["website"]:
                lines.append(f"Website: {d['website']}")
            msg = Message.objects.create(project=project, sender=user, body="\n".join(lines))
            if photo and not is_ajax:
                att = Attachment.objects.create(
                    project=project, uploaded_by=user, name=photo.name[:255], key=Attachment.new_key(project, photo.name),
                    size=photo.size, content_type=(photo.content_type or "")[:120], message=msg,
                )
                att.key = default_storage.save(att.key, photo)
                att.is_uploaded = True
                att.save(update_fields=["key", "is_uploaded"])
            record_message(project, msg)
            notify(request, msg)
            if is_ajax:
                # The photo follows from the browser, straight to storage, as its own message.
                return JsonResponse({
                    "project_url": project.get_absolute_url(),
                    "start_url": reverse("portal:file_start", args=[project.pk]),
                    "thread_url": reverse("portal:thread", args=[project.pk]),
                    "csrf": get_token(request),
                })
            messages.success(request, "Got it. We'll send your photo back here, retouched, usually within 24 hours.")
            return redirect(project)
        if is_ajax:
            errors = {name: [str(e) for e in errs] for f in (form, signup) if f for name, errs in f.errors.items()}
            if photo_error:
                errors["photo"] = [photo_error]
            return JsonResponse({"errors": errors}, status=400)
    return render(request, "studio/free_test.html", {
        "form": form, "signup": signup, "photo_error": photo_error, "service": service,
        "google": google.enabled(), "max_mb": max_mb,
    })


def contact(request):
    if request.method == "POST":
        form = ContactForm(request.POST)
        from portal.views import _form_ok

        if form.is_valid() and _form_ok(request, form):
            msg = form.save()
            Contact.remember(msg.email, msg.name, "", Contact.Source.CONTACT_FORM, form.cleaned_data.get("news"))
            EmailMessage(
                subject=f"Website message: {msg.subject or 'no subject'}",
                body=f"From: {msg.name} <{msg.email}>\n\n{msg.message}",
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[settings.STUDIO["email"]],
                reply_to=[msg.email],
            ).send(fail_silently=True)
            return redirect("studio:contact_thanks")
    else:
        form = ContactForm()
    return render(request, "studio/contact.html", {"form": form})


def load_starting_content():
    from django.core.management import call_command

    call_command("seed_studio", stdout=StringIO())


def setup_admin(request, token):
    """
    Create an admin account: the first one when the site is new, or another one when
    nobody can log in (for example a forgotten password). Loads the starting content on
    a new site. Works only while the ADMIN_SETUP_TOKEN secret is set in Cloudflare and
    matches the link, so delete that secret once you're done and the page switches off.
    """
    from django.utils.crypto import constant_time_compare

    expected = settings.ADMIN_SETUP_TOKEN or ""
    if len(expected) < 16 or not constant_time_compare(token, expected):
        raise Http404
    User = get_user_model()
    admins = list(User.objects.filter(is_superuser=True).order_by("id").values_list("username", flat=True))
    if admins and not Service.objects.exists() and request.method == "GET":
        # Admin already exists. If loading the content failed last time, finish it now.
        load_starting_content()
        return redirect("admin:index")
    form = UserCreationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.is_staff = True
        user.is_superuser = True
        user.save()
        if not Service.objects.exists():
            load_starting_content()
        login(request, user)
        return redirect("admin:index")
    return render(request, "studio/setup_admin.html", {"form": form, "admins": admins})


# The only stored files anyone may open: pictures the studio put on the website. Everything else
# (free-test photos, client files, email attachments) is for staff here, or goes through its own
# checked download address.
PUBLIC_MEDIA_PREFIXES = ("services/", "work/", "team/")


def media(request, name):
    """Serve the website's own pictures. Anything else is only for staff."""
    path = PurePosixPath(name)
    if ".." in path.parts or path.is_absolute():
        raise Http404
    public = name.startswith(PUBLIC_MEDIA_PREFIXES)
    if not public and not request.user.is_staff:
        raise Http404
    if not default_storage.exists(name):
        raise Http404
    with default_storage.open(name, "rb") as fh:
        data = fh.read()
    content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
    response = HttpResponse(data, content_type=content_type)
    response["X-Content-Type-Options"] = "nosniff"
    if not public:
        response["Content-Disposition"] = f'attachment; filename="{path.name}"'
        response["Cache-Control"] = "private, no-store"
    else:
        response["Cache-Control"] = "public, max-age=86400"
    return response


def indexnow_key(request, key):
    """IndexNow's proof that we own the site: the key, at /<key>.txt."""
    if key != settings.INDEXNOW_KEY:
        raise Http404
    return HttpResponse(key, content_type="text/plain; charset=utf-8")


class Page(TemplateView):
    """Simple pages that only need a template."""


def page_not_found(request, exception):
    return render(request, "404.html", status=404)


def server_error(request):
    return render(request, "500.html", status=500)
