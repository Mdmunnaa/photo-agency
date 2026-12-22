from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import google, views

app_name = "portal"

urlpatterns = [
    # Accounts
    path("account/login/", views.login_view, name="login"),
    path("account/signup/", views.signup_view, name="signup"),
    path("account/logout/", views.logout_view, name="logout"),
    path("account/google/", google.start, name="google_start"),
    path("account/google/callback/", google.callback, name="google_callback"),
    path("account/password-reset/", views.PasswordResetView.as_view(
        template_name="portal/password_reset.html",
        email_template_name="portal/email/password_reset.txt",
        subject_template_name="portal/email/password_reset_subject.txt",
        success_url=reverse_lazy("portal:password_reset_done"),
    ), name="password_reset"),
    path("account/password-reset/sent/", auth_views.PasswordResetDoneView.as_view(
        template_name="portal/password_reset_done.html"), name="password_reset_done"),
    path("account/password-reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="portal/password_reset_confirm.html",
        success_url=reverse_lazy("portal:password_reset_complete"),
    ), name="password_reset_confirm"),
    path("account/password-reset/complete/", auth_views.PasswordResetCompleteView.as_view(
        template_name="portal/password_reset_complete.html"), name="password_reset_complete"),

    # Client projects
    path("portal/", views.home, name="home"),
    path("portal/new/", views.new_project, name="new_project"),
    path("portal/review/", views.review, name="review"),
    path("portal/p/<int:pk>/", views.project, name="project"),
    path("portal/p/<int:pk>/messages/", views.thread, name="thread"),
    path("portal/p/<int:pk>/files/", views.file_start, name="file_start"),
    path("portal/messages/<int:pk>/edit/", views.message_edit, name="message_edit"),
    path("portal/messages/<int:pk>/delete/", views.message_delete, name="message_delete"),
    path("portal/messages/<int:pk>/resolve/", views.message_resolve, name="message_resolve"),
    path("portal/p/<int:pk>/quote/", views.quote_create, name="quote_create"),
    path("portal/p/<int:pk>/paid/", views.mark_paid, name="mark_paid"),
    path("portal/p/<int:pk>/payments/", views.payment_create, name="payment_create"),
    path("portal/quotes/<int:pk>/approve/", views.quote_approve, name="quote_approve"),
    path("portal/payments/<int:pk>/paid/", views.payment_report, name="payment_report"),
    path("portal/payments/<int:pk>/confirm/", views.payment_confirm, name="payment_confirm"),
    path("portal/payments/<int:pk>/cancel/", views.payment_cancel, name="payment_cancel"),
    path("portal/payments/<int:pk>/pdf/", views.payment_document, name="payment_pdf"),
    path("portal/files/<int:pk>/direct/", views.file_direct, name="file_direct"),
    path("portal/files/<int:pk>/done/", views.file_done, name="file_done"),
    path("portal/files/<int:pk>/thumb/", views.file_thumb, name="file_thumb"),
    path("portal/files/<int:pk>/preview/", views.thumb, name="thumb"),
    path("portal/files/<int:pk>/discard/", views.file_discard, name="file_discard"),
    path("portal/files/<int:pk>/download/", views.download, name="download"),
]
