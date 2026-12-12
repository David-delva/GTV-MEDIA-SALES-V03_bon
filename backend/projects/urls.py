from django.urls import path

from . import views

urlpatterns = [
    path("projects", views.ProjectListCreateView.as_view(), name="projects"),
    path("projects/<uuid:project_id>", views.ProjectDetailView.as_view(), name="project-detail"),
    path(
        "projects/<uuid:project_id>/status",
        views.ProjectStatusView.as_view(),
        name="project-status",
    ),
    path(
        "projects/<uuid:project_id>/submit",
        views.ProjectSubmitView.as_view(),
        name="project-submit",
    ),
    path(
        "projects/<uuid:project_id>/follow-ups",
        views.FollowUpListCreateView.as_view(),
        name="project-follow-ups",
    ),
    path(
        "projects/<uuid:project_id>/follow-ups/<uuid:follow_up_id>",
        views.FollowUpDetailView.as_view(),
        name="project-follow-up",
    ),
    path(
        "projects/<uuid:project_id>/simulations",
        views.SimulationListCreateView.as_view(),
        name="project-simulations",
    ),
]
