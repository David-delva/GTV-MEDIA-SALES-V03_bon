from django.urls import path

from . import booking_views, views

urlpatterns = [
    path("quotes", views.QuoteListView.as_view(), name="quotes"),
    path("quotes/<uuid:quote_id>", views.QuoteDetailView.as_view(), name="quote-detail"),
    path("quotes/<uuid:quote_id>/send", views.QuoteSendView.as_view(), name="quote-send"),
    path(
        "quotes/<uuid:quote_id>/decision", views.QuoteDecisionView.as_view(), name="quote-decision"
    ),
    path("quotes/<uuid:quote_id>/pdf", views.QuotePdfView.as_view(), name="quote-pdf"),
    path(
        "quotes/<uuid:quote_id>/schedule", views.QuoteScheduleView.as_view(), name="quote-schedule"
    ),
    path("quotes/<uuid:quote_id>/cancel", views.QuoteCancelView.as_view(), name="quote-cancel"),
    path("rundown", booking_views.RundownView.as_view(), name="rundown"),
    path(
        "projects/<uuid:project_id>/quotes",
        views.ProjectQuotesView.as_view(),
        name="project-quotes",
    ),
    path("ad-breaks", booking_views.AdBreakListView.as_view(), name="ad-breaks"),
    path("ad-breaks/options", booking_views.AdBreakOptionsView.as_view(), name="ad-break-options"),
    path(
        "ad-breaks/<uuid:break_id>",
        booking_views.AdBreakDetailView.as_view(),
        name="ad-break-detail",
    ),
    path("public/ad-breaks", booking_views.PublicAdBreakView.as_view(), name="public-ad-breaks"),
    path("availability", booking_views.AvailabilityView.as_view(), name="availability"),
    path(
        "availability/detail",
        booking_views.AvailabilityDetailView.as_view(),
        name="availability-detail",
    ),
    path(
        "availability/capacities",
        booking_views.CapacityView.as_view(),
        name="availability-capacities",
    ),
]
