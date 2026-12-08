def hq_counts(request):
    """Numbers for the HQ sidebar. Only computed for staff on HQ pages."""
    if not request.path.startswith("/hq/") or not getattr(request, "user", None) or not request.user.is_staff:
        return {}
    from studio.models import ContactMessage, TrialRequest

    from .views import unread_projects

    return {"hq_counts": {
        "unread": unread_projects().count(),
        "tests": TrialRequest.objects.filter(status="new").count(),
        "inquiries": ContactMessage.objects.filter(handled=False).count(),
    }}
