# backend/gtvmediasales/api_urls.py
"""Routes de l'API, montées sous ``/api/`` par ``gtvmediasales/urls.py``.

Les URL sont SANS slash final (comme l'ancien backend Express : ``/api/rate-cards/active``).
"""

from django.urls import include, path, re_path

from api.dashboard import AdminDashboardView
from core.views import ApiNotFoundView, health

urlpatterns = [
    path("health", health, name="health"),
    path("auth/", include("accounts.urls")),  # partie I : csrf, login, logout, me
    # Partie J : catalogue, tarifs, audience, scoring
    path("", include("catalog.urls")),
    path("", include("pricing.urls")),
    path("", include("audience.urls")),
    path("", include("scoring.urls")),
    # Partie K : clients, projets, relances, comptes et tableau de bord admin
    path("", include("crm.urls")),
    path("", include("projects.urls")),
    path("", include("accounts.admin_urls")),
    path("admin/dashboard", AdminDashboardView.as_view(), name="admin-dashboard"),
    # Partie L : espace visiteur public + boîte de réception interne
    path("", include("api.urls")),
    #
    # ⚠️ Cette route fourre-tout DOIT rester la dernière (H6).
    re_path(r"^.*$", ApiNotFoundView.as_view(), name="api-not-found"),
]
