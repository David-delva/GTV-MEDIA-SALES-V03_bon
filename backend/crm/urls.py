from django.urls import path

from . import views

urlpatterns = [
    path("clients", views.ClientListView.as_view(), name="clients"),
    path("clients/<uuid:client_id>", views.ClientDetailView.as_view(), name="client-detail"),
    path(
        "clients/<uuid:client_id>/contacts",
        views.ClientContactListCreateView.as_view(),
        name="client-contacts",
    ),
    path(
        "clients/<uuid:client_id>/contacts/<uuid:contact_id>",
        views.ClientContactDetailView.as_view(),
        name="client-contact-detail",
    ),
    path(
        "clients/account-managers", views.AccountManagerListView.as_view(), name="account-managers"
    ),
    path("clients/<uuid:client_id>/assign", views.ClientAssignView.as_view(), name="client-assign"),
    path("clients/<uuid:client_id>/claim", views.ClientClaimView.as_view(), name="client-claim"),
    path(
        "clients/<uuid:client_id>/assignments",
        views.ClientAssignmentListView.as_view(),
        name="client-assignments",
    ),
    path(
        "admin/clients/reassign",
        views.AdminClientReassignView.as_view(),
        name="admin-clients-reassign",
    ),
    path("admin/clients", views.AdminClientListCreateView.as_view(), name="admin-clients"),
    path(
        "admin/clients/<uuid:client_id>",
        views.AdminClientDetailView.as_view(),
        name="admin-client-detail",
    ),
    path(
        "admin/clients/<uuid:client_id>/active",
        views.AdminClientActiveView.as_view(),
        name="admin-client-active",
    ),
]
