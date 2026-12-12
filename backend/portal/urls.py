from django.urls import path

from . import staff_views, views

urlpatterns = [
    # connexion (publique)
    path("portal/login", views.PortalLoginView.as_view(), name="portal-login"),
    path("portal/otp/verify", views.PortalOtpVerifyView.as_view(), name="portal-otp-verify"),
    path("portal/otp/resend", views.PortalOtpResendView.as_view(), name="portal-otp-resend"),
    path("portal/activate/<str:token>", views.PortalActivateView.as_view(), name="portal-activate"),
    path(
        "portal/password/forgot",
        views.PortalForgotPasswordView.as_view(),
        name="portal-password-forgot",
    ),
    path(
        "portal/password/reset/<str:token>",
        views.PortalResetPasswordView.as_view(),
        name="portal-password-reset",
    ),
    path("portal/logout", views.PortalLogoutView.as_view(), name="portal-logout"),
    # mon compte (personne connectée)
    path("portal/account", views.PortalAccountView.as_view(), name="portal-account"),
    path("portal/account/password", views.PortalPasswordView.as_view(), name="portal-password"),
    path(
        "portal/account/devices/<uuid:device_id>",
        views.PortalDeviceView.as_view(),
        name="portal-device",
    ),
    path("portal/account/sessions", views.PortalSessionsView.as_view(), name="portal-sessions"),
    path(
        "portal/account/sessions/<uuid:session_id>",
        views.PortalSessionView.as_view(),
        name="portal-session",
    ),
    path("portal/me", views.PortalMeView.as_view(), name="portal-me"),
    path("portal/updates", views.PortalUpdatesView.as_view(), name="portal-updates"),
    path("portal/company", views.PortalCompanyView.as_view(), name="portal-company"),
    path("portal/quotes", views.PortalQuoteListView.as_view(), name="portal-quotes"),
    path(
        "portal/quotes/<uuid:quote_id>", views.PortalQuoteDetailView.as_view(), name="portal-quote"
    ),
    path(
        "portal/quotes/<uuid:quote_id>/decision",
        views.PortalQuoteDecisionView.as_view(),
        name="portal-quote-decision",
    ),
    path(
        "portal/quotes/<uuid:quote_id>/pdf",
        views.PortalQuotePdfView.as_view(),
        name="portal-quote-pdf",
    ),
    path("portal/invoices", views.PortalInvoiceListView.as_view(), name="portal-invoices"),
    path(
        "portal/invoices/<uuid:invoice_id>/pdf",
        views.PortalInvoicePdfView.as_view(),
        name="portal-invoice-pdf",
    ),
    path(
        "portal/invoices/<uuid:invoice_id>/pay",
        views.PortalInvoicePayView.as_view(),
        name="portal-invoice-pay",
    ),
    path("portal/payments", views.PortalPaymentListView.as_view(), name="portal-payments"),
    path(
        "portal/payments/<uuid:payment_id>/receipt",
        views.PortalReceiptView.as_view(),
        name="portal-receipt",
    ),
    path("portal/catalog", views.PortalCatalogView.as_view(), name="portal-catalog"),
    path("portal/requests", views.PortalRequestListView.as_view(), name="portal-requests"),
    path("portal/messages", views.PortalMessagesView.as_view(), name="portal-messages"),
    path("messages/threads", views.MessageThreadsView.as_view(), name="message-threads"),
    path(
        "clients/<uuid:client_id>/portal-access",
        views.ClientPortalAccessView.as_view(),
        name="client-portal-access",
    ),
    path(
        "clients/<uuid:client_id>/portal-users",
        staff_views.ClientPortalUsersView.as_view(),
        name="client-portal-users",
    ),
    path(
        "clients/<uuid:client_id>/portal-users/<uuid:user_id>",
        staff_views.ClientPortalUserView.as_view(),
        name="client-portal-user",
    ),
    path(
        "clients/<uuid:client_id>/portal-users/<uuid:user_id>/resend",
        staff_views.ClientPortalUserResendView.as_view(),
        name="client-portal-user-resend",
    ),
    path(
        "clients/<uuid:client_id>/portal-users/<uuid:user_id>/sessions",
        staff_views.ClientPortalUserSessionsView.as_view(),
        name="client-portal-user-sessions",
    ),
    path(
        "clients/<uuid:client_id>/messages",
        views.ClientMessagesView.as_view(),
        name="client-messages",
    ),
]
