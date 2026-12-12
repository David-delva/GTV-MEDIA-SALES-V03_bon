from django.urls import path

from . import views

urlpatterns = [
    path("quotes/<uuid:quote_id>/invoice", views.QuoteInvoiceView.as_view(), name="quote-invoice"),
    path("invoices", views.InvoiceListView.as_view(), name="invoices"),
    path("invoices/<uuid:invoice_id>", views.InvoiceDetailView.as_view(), name="invoice-detail"),
    path("invoices/<uuid:invoice_id>/send", views.InvoiceSendView.as_view(), name="invoice-send"),
    path("invoices/<uuid:invoice_id>/pdf", views.InvoicePdfView.as_view(), name="invoice-pdf"),
    path(
        "invoices/<uuid:invoice_id>/credit-note",
        views.CreditNoteView.as_view(),
        name="invoice-credit-note",
    ),
    path(
        "invoices/<uuid:invoice_id>/payments",
        views.InvoicePaymentsView.as_view(),
        name="invoice-payments",
    ),
    path("payments", views.PaymentListView.as_view(), name="payments"),
    path(
        "payments/<uuid:payment_id>/receipt",
        views.PaymentReceiptView.as_view(),
        name="payment-receipt",
    ),
    path(
        "payments/<uuid:payment_id>/confirm",
        views.PaymentConfirmView.as_view(),
        name="payment-confirm",
    ),
    path(
        "payments/<uuid:payment_id>/cancel",
        views.PaymentCancelView.as_view(),
        name="payment-cancel",
    ),
    path("billing/tva", views.TvaView.as_view(), name="billing-tva"),
    path(
        "admin/billing-settings", views.BillingSettingsView.as_view(), name="admin-billing-settings"
    ),
]
