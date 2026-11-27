from django.urls import path

from . import views

urlpatterns = [
    path("formats", views.FormatListView.as_view(), name="formats"),
]
