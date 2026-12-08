from django.conf import settings
from django.core.mail import send_mail
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.generic import TemplateView

from .forms import ContactForm, TrialRequestForm
from .models import FAQ, PortfolioItem, Service, TeamMember, TrialFile


def _portfolio():
    return PortfolioItem.objects.for_display().select_related("service")


def home(request):
    items = list(_portfolio())
    hero = next((i for i in items if i.featured), items[0] if items else None)
    # One pair per service for the before/after lab on the home page.
    lab, seen = [], set()
    for item in items:
        if item.service_id not in seen and item is not hero:
            lab.append(item)
            seen.add(item.service_id)
    return render(
        request,
        "studio/home.html",
        {
            "hero_item": hero,
            "lab_items": lab[:5],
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
            for f in form.cleaned_data.get("photos", []):
                TrialFile.objects.create(request=trial, file=f)
            admin_url = request.build_absolute_uri(
                reverse("admin:studio_trialrequest_change", args=[trial.pk])
            )
            send_mail(
                subject=f"Free test request from {trial.name}",
                message=(
                    f"Name: {trial.name}\nEmail: {trial.email}\nCompany: {trial.company}\n"
                    f"Website: {trial.website}\nService: {trial.service or 'Not sure'}\n"
                    f"Volume: {trial.get_volume_display()}\nLink: {trial.photos_link}\n"
                    f"Files uploaded: {trial.files.count()}\n\nNotes:\n{trial.notes}\n\nOpen in admin: {admin_url}"
                ),
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[settings.STUDIO["email"]],
                fail_silently=True,
            )
            return redirect("studio:free_test_thanks")
    else:
        form = TrialRequestForm(initial=initial)
    return render(request, "studio/free_test.html", {"form": form})


def contact(request):
    if request.method == "POST":
        form = ContactForm(request.POST)
        if form.is_valid():
            msg = form.save()
            send_mail(
                subject=f"Website message: {msg.subject or 'no subject'}",
                message=f"From: {msg.name} <{msg.email}>\n\n{msg.message}",
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[settings.STUDIO["email"]],
                fail_silently=True,
            )
            return redirect("studio:contact_thanks")
    else:
        form = ContactForm()
    return render(request, "studio/contact.html", {"form": form})


class Page(TemplateView):
    """Simple pages that only need a template."""


def page_not_found(request, exception):
    return render(request, "404.html", status=404)


def server_error(request):
    return render(request, "500.html", status=500)
