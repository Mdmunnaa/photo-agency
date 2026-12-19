def hq_counts(request):
    """Numbers for the HQ sidebar. Only computed for staff on HQ pages."""
    if not request.path.startswith("/hq/") or not getattr(request, "user", None) or not request.user.is_staff:
        return {}
    from portal.models import Payment
    from studio.models import ContactMessage

    from .models import MailThread
    from .views import due_soon_count, new_free_tests, unread_projects

    return {"hq_counts": {
        "unread": unread_projects().count(),
        "tests": new_free_tests(),
        "inquiries": ContactMessage.objects.filter(handled=False).count(),
        "payments": Payment.objects.filter(status=Payment.Status.REPORTED).count(),
        "deliveries": due_soon_count(),
        "mail": MailThread.objects.filter(unread=True, archived=False).count(),
    }}
