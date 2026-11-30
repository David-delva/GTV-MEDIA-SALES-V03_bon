from django.urls import path

from . import views

urlpatterns = [
    path("formats", views.FormatListView.as_view(), name="formats"),
    path("admin/formats", views.AdminFormatListCreateView.as_view(), name="admin-formats"),
    path(
        "admin/formats/<uuid:format_id>",
        views.AdminFormatDetailView.as_view(),
        name="admin-format-detail",
    ),
]
