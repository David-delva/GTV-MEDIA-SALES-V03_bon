"""Montées sous ``/api/`` par ``gtvmediasales/api_urls.py`` (routes ``/api/admin/users…``)."""

from django.urls import path

from . import admin_views, delegation_views

urlpatterns = [
    path("delegations", delegation_views.DelegationListView.as_view(), name="delegations"),
    path(
        "delegations/colleagues",
        delegation_views.DelegationColleaguesView.as_view(),
        name="delegation-colleagues",
    ),
    path(
        "delegations/<uuid:delegation_id>",
        delegation_views.DelegationDetailView.as_view(),
        name="delegation-detail",
    ),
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
