from django.urls import path

from . import views

urlpatterns = [
    path("scoring/batch", views.ScoringBatchView.as_view(), name="scoring-batch"),
]
