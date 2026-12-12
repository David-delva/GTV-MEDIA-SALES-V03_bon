from django.urls import path

from . import views

urlpatterns = [
    path("public/catalog", views.PublicCatalogView.as_view(), name="public-catalog"),
    path(
        "public/scoring/batch", views.PublicScoringBatchView.as_view(), name="public-scoring-batch"
    ),
    path(
        "public/quote-requests",
        views.PublicQuoteRequestCreateView.as_view(),
        name="public-quote-create",
    ),
    path(
        "public/quote-requests/<str:token>",
        views.PublicQuoteRequestTrackView.as_view(),
        name="public-quote-track",
    ),
    path("visitor/quote-requests", views.InboxListView.as_view(), name="visitor-inbox"),
    path(
        "visitor/quote-requests/<str:reference>",
        views.InboxDeleteView.as_view(),
        name="visitor-inbox-delete",
    ),
    path(
        "visitor/quote-requests/<str:reference>/status",
        views.InboxStatusView.as_view(),
        name="visitor-inbox-status",
    ),
    path(
        "visitor/quote-requests/<str:reference>/convert",
        views.InboxConvertView.as_view(),
        name="visitor-inbox-convert",
    ),
    path(
        "visitor/quote-requests/<str:reference>/quote",
        views.InboxQuoteView.as_view(),
        name="visitor-inbox-quote",
    ),
]
