from django.urls import path

from . import views

urlpatterns = [
    path("portal/login-request", views.PortalLoginRequestView.as_view(), name="portal-login-request"),
    path("portal/login", views.PortalLoginView.as_view(), name="portal-login"),
    path("portal/password-request", views.PortalPasswordRequestView.as_view(), name="portal-password-request"),
    path("portal/login-password", views.PortalPasswordLoginView.as_view(), name="portal-login-password"),
    path("portal/password", views.PortalPasswordView.as_view(), name="portal-password"),
    path("portal/logout", views.PortalLogoutView.as_view(), name="portal-logout"),
    path("portal/me", views.PortalMeView.as_view(), name="portal-me"),
    path("portal/updates", views.PortalUpdatesView.as_view(), name="portal-updates"),
    path("portal/company", views.PortalCompanyView.as_view(), name="portal-company"),
    path("portal/quotes", views.PortalQuoteListView.as_view(), name="portal-quotes"),
    path("portal/quotes/<uuid:quote_id>", views.PortalQuoteDetailView.as_view(), name="portal-quote"),
    path("portal/quotes/<uuid:quote_id>/decision", views.PortalQuoteDecisionView.as_view(), name="portal-quote-decision"),
    path("portal/quotes/<uuid:quote_id>/pdf", views.PortalQuotePdfView.as_view(), name="portal-quote-pdf"),
    path("portal/invoices", views.PortalInvoiceListView.as_view(), name="portal-invoices"),
    path("portal/invoices/<uuid:invoice_id>/pdf", views.PortalInvoicePdfView.as_view(), name="portal-invoice-pdf"),
    path("portal/invoices/<uuid:invoice_id>/pay", views.PortalInvoicePayView.as_view(), name="portal-invoice-pay"),
    path("portal/payments", views.PortalPaymentListView.as_view(), name="portal-payments"),
    path("portal/payments/<uuid:payment_id>/receipt", views.PortalReceiptView.as_view(), name="portal-receipt"),
    path("portal/catalog", views.PortalCatalogView.as_view(), name="portal-catalog"),
    path("portal/requests", views.PortalRequestListView.as_view(), name="portal-requests"),
    path("portal/messages", views.PortalMessagesView.as_view(), name="portal-messages"),
    path("messages/threads", views.MessageThreadsView.as_view(), name="message-threads"),
    path("clients/<uuid:client_id>/portal-access", views.ClientPortalAccessView.as_view(), name="client-portal-access"),
    path("clients/<uuid:client_id>/messages", views.ClientMessagesView.as_view(), name="client-messages"),
]
