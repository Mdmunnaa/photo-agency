from django.urls import path

from . import views

app_name = "hq"

urlpatterns = [
    path("", views.home, name="home"),
    path("inbox/", views.inbox, name="inbox"),
    path("inbox/list/", views.convos, name="convos"),
    path("deliveries/", views.deliveries, name="deliveries"),
    path("p/<int:pk>/deadline/", views.set_deadline, name="set_deadline"),
    path("payments/", views.payments, name="payments"),
    path("payments/settings/", views.payment_settings, name="payment_settings"),
    path("p/<int:pk>/", views.project, name="project"),
    path("p/<int:pk>/status/", views.project_status, name="project_status"),
    path("clients/", views.clients, name="clients"),
    path("free-tests/", views.tests, name="tests"),
    path("free-tests/<int:pk>/", views.test_detail, name="test"),
    path("messages/", views.inquiries, name="inquiries"),
    path("mail/", views.mail_list, name="mail"),
    path("mail/new/", views.mail_new, name="mail_new"),
    path("mail/settings/", views.mail_settings, name="mail_settings"),
    path("mail/bulk/", views.mail_bulk, name="mail_bulk"),
    path("pulse/", views.pulse, name="pulse"),
    path("mail/updates/", views.mail_updates, name="mail_updates"),
    path("mail/templates/", views.mail_templates, name="mail_templates"),
    path("mail/preview/", views.mail_preview, name="mail_preview"),
    path("mail/file/<int:pk>/", views.mail_file, name="mail_file"),
    path("mail/message/<int:pk>/html/", views.mail_html, name="mail_html"),
    path("ses-events/", views.ses_events, name="ses_events"),
    path("mail/<int:pk>/", views.mail_thread, name="mail_thread"),
    path("mail/<int:pk>/live/", views.mail_live, name="mail_live"),
    path("contacts/", views.contacts, name="contacts"),
    path("contacts/import/", views.contacts_import, name="contacts_import"),
    path("campaigns/", views.campaigns, name="campaigns"),
    path("campaigns/new/", views.campaign_edit, name="campaign_new"),
    path("campaigns/<int:pk>/", views.campaign, name="campaign"),
    path("campaigns/<int:pk>/edit/", views.campaign_edit, name="campaign_edit"),
    path("campaigns/<int:pk>/test/", views.campaign_test, name="campaign_test"),
    path("campaigns/<int:pk>/copy/", views.campaign_copy, name="campaign_copy"),
    path("campaigns/<int:pk>/start/", views.campaign_start, name="campaign_start"),
    path("campaigns/<int:pk>/send-batch/", views.campaign_send_batch, name="campaign_send_batch"),
]
