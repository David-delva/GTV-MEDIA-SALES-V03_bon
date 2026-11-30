"""Montées sous ``/api/`` par ``gtvmediasales/api_urls.py`` (routes ``/api/admin/users…``)."""

from django.urls import path

from . import admin_views

urlpatterns = [
    path("admin/users", admin_views.AdminUserListCreateView.as_view(), name="admin-users"),
    path(
        "admin/users/<uuid:user_id>",
        admin_views.AdminUserDetailView.as_view(),
        name="admin-user-detail",
    ),
    path(
        "admin/users/<uuid:user_id>/active",
        admin_views.AdminUserActiveView.as_view(),
        name="admin-user-active",
    ),
]
