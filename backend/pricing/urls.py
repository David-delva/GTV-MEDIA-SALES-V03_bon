from django.urls import path

from . import views

urlpatterns = [
    path("rate-cards/active", views.ActiveRateCardView.as_view(), name="rate-cards-active"),
    path("rate-cards", views.RateCardCreateView.as_view(), name="rate-cards-create"),
    path("rate-cards/<uuid:card_id>", views.RateCardDetailView.as_view(), name="rate-card-detail"),
    path(
        "rate-cards/<uuid:card_id>/activate",
        views.RateCardActivateView.as_view(),
        name="rate-cards-activate",
    ),
    path("admin/rate-cards", views.AdminRateCardListView.as_view(), name="admin-rate-cards"),
    path(
        "admin/rate-cards/<uuid:card_id>/lines",
        views.RateCardLinesView.as_view(),
        name="admin-rate-card-lines",
    ),
    path(
        "admin/rate-cards/<uuid:card_id>/lines/<uuid:line_id>",
        views.RateCardLineDetailView.as_view(),
        name="admin-rate-card-line",
    ),
]
