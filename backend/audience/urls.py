from django.urls import path

from . import views

urlpatterns = [
    path("audience/segments", views.SegmentsView.as_view(), name="audience-segments"),
    path("audience/segments/all", views.AllSegmentsView.as_view(), name="audience-segments-all"),
]
