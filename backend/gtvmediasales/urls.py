# backend/gtvmediasales/urls.py
"""URL racine : l'API sous ``/api/``, l'admin Django sous ``/django-admin/`` (pour ne pas
entrer en conflit avec les pages ``/admin`` du frontend React)."""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("api/", include("gtvmediasales.api_urls")),
]
