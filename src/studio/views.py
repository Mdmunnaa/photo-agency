import mimetypes
from io import StringIO
from pathlib import PurePosixPath

from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.contrib.auth.forms import UserCreationForm
from django.core.files.storage import default_storage
from django.core.mail import EmailMessage
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.generic import TemplateView

from hq.models import Contact

from .forms import ContactForm, TrialRequestForm
from .models import FAQ, PortfolioItem, Service, TeamMember, TrialFile


def _portfolio():
    return PortfolioItem.objects.filter(service__is_active=True).for_display().select_related("service")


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
    return render(
        request,
        "studio/home.html",
        {
            "hero_item": hero,
            "lab_items": lab,
            "more_items": more,
            "reel_items": items[:16],
            "services": Service.objects.filter(is_active=True),
            "faqs": FAQ.objects.filter(show_on_home=True)[:5],
        },
    )


def services(request):
    return render(request, "studio/services.html", {"services": Service.objects.filter(is_active=True)})


def service_detail(request, slug):
    service = get_object_or_404(Service, slug=slug, is_active=True)
    items = [i for i in _portfolio() if i.service_id == service.id]
    others = Service.objects.filter(is_active=True).exclude(pk=service.pk)
    return render(
        request,
        "studio/service_detail.html",
        {"service": service, "items": items, "others": others},
    )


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
    return render(request, "studio/about.html", {"team": TeamMember.objects.all()})


def free_test(request):
    initial = {}
    if request.GET.get("service"):
        found = Service.objects.filter(slug=request.GET["service"]).first()
        if found:
            initial["service"] = found
    if request.method == "POST":
        form = TrialRequestForm(request.POST, request.FILES)
        if form.is_valid():
            trial = form.save()
            Contact.remember(trial.email, trial.name, trial.company, Contact.Source.FREE_TEST, form.cleaned_data.get("news"))
            for f in form.cleaned_data.get("photos", []):
                TrialFile.objects.create(request=trial, file=f)
            admin_url = request.build_absolute_uri(reverse("hq:test", args=[trial.pk]))
            EmailMessage(
                subject=f"Free test request from {trial.name}",
                body=(
                    f"Name: {trial.name}\nEmail: {trial.email}\nCompany: {trial.company}\n"
                    f"Website: {trial.website}\nService: {trial.service or 'Not sure'}\n"
                    f"Volume: {trial.get_volume_display()}\nLink: {trial.photos_link}\n"
                    f"Files uploaded: {trial.files.count()}\n\nNotes:\n{trial.notes}\n\nOpen in HQ: {admin_url}"
                ),
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[settings.STUDIO["email"]],
                reply_to=[trial.email],
            ).send(fail_silently=True)
            return redirect("studio:free_test_thanks")
    else:
        form = TrialRequestForm(initial=initial)
    return render(request, "studio/free_test.html", {"form": form})


def contact(request):
    if request.method == "POST":
        form = ContactForm(request.POST)
        if form.is_valid():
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
    One-time setup: create the first admin and load the starting content.
    Needs the ADMIN_SETUP_TOKEN. Turns itself off once both are done.
    """
    from django.utils.crypto import constant_time_compare

    expected = settings.ADMIN_SETUP_TOKEN or ""
    if len(expected) < 16 or not constant_time_compare(token, expected):
        raise Http404
    User = get_user_model()
    if User.objects.filter(is_superuser=True).exists():
        # Admin already exists. If loading the content failed last time, finish it now.
        if Service.objects.exists():
            raise Http404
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
    return render(request, "studio/setup_admin.html", {"form": form})


PRIVATE_MEDIA_PREFIXES = ("trials/", "portal/")


def media(request, name):
    """Serve uploaded files. Customers' test photos are only visible to staff."""
    path = PurePosixPath(name)
    if ".." in path.parts or path.is_absolute():
        raise Http404
    if name.startswith(PRIVATE_MEDIA_PREFIXES) and not request.user.is_staff:
        raise Http404
    if not default_storage.exists(name):
        raise Http404
    with default_storage.open(name, "rb") as fh:
        data = fh.read()
    content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
    response = HttpResponse(data, content_type=content_type)
    response["X-Content-Type-Options"] = "nosniff"
    if name.startswith(PRIVATE_MEDIA_PREFIXES):
        response["Content-Disposition"] = f'attachment; filename="{path.name}"'
        response["Cache-Control"] = "private, no-store"
    else:
        response["Cache-Control"] = "public, max-age=86400"
    return response


class Page(TemplateView):
    """Simple pages that only need a template."""


def page_not_found(request, exception):
    return render(request, "404.html", status=404)


def server_error(request):
    return render(request, "500.html", status=500)
