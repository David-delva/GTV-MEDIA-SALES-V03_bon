from django.urls import path

from . import tabular_views as views

urlpatterns = [
    path("export", views.ExportView.as_view(), name="export-table"),
    path("import/clients", views.ClientImportView.as_view(), name="import-clients"),
    path("admin/import/formats", views.FormatImportView.as_view(), name="admin-import-formats"),
    path(
        "admin/rate-cards/<uuid:card_id>/import",
        views.RateLineImportView.as_view(),
        name="admin-import-rate-lines",
    ),
]
