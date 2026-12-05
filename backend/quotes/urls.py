from django.urls import path

from . import views

urlpatterns = [
    path("quotes", views.QuoteListView.as_view(), name="quotes"),
    path("quotes/<uuid:quote_id>", views.QuoteDetailView.as_view(), name="quote-detail"),
    path("quotes/<uuid:quote_id>/send", views.QuoteSendView.as_view(), name="quote-send"),
    path("quotes/<uuid:quote_id>/decision", views.QuoteDecisionView.as_view(), name="quote-decision"),
    path("quotes/<uuid:quote_id>/pdf", views.QuotePdfView.as_view(), name="quote-pdf"),
    path("projects/<uuid:project_id>/quotes", views.ProjectQuotesView.as_view(), name="project-quotes"),
]
