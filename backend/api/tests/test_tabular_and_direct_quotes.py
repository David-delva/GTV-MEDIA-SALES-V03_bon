"""Exports / imports de tableaux, fiche client complète, devis sans projet."""

from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook, load_workbook

from accounts.models import Role
from billing.tests.helpers import sales_context
from core.tests.factories import client_for, create_user
from crm.models import Client

pytestmark = pytest.mark.django_db


@pytest.fixture
def ctx():
    return sales_context()


def _xlsx(rows) -> SimpleUploadedFile:
    book = Workbook()
    for row in rows:
        book.active.append(row)
    out = BytesIO()
    book.save(out)
    return SimpleUploadedFile("clients.xlsx", out.getvalue())


def test_export_excel_et_pdf(ctx):
    payload = {
        "format": "xlsx",
        "title": "Clients",
        "columns": ["Nom", "Montant"],
        "rows": [["=1+1", 1500.5], [None, 2]],
    }
    r = ctx["api"].post("/api/export", payload, format="json")
    assert r.status_code == 200, r.content
    sheet = load_workbook(BytesIO(r.content)).active
    assert [c.value for c in sheet[1]] == ["Nom", "Montant"]
    assert sheet["A2"].value == "=1+1" and sheet["A2"].data_type == "s"  # pas une formule
    assert sheet["B2"].value == 1500.5
    r = ctx["api"].post("/api/export", {**payload, "format": "pdf"}, format="json")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    assert client_for().post("/api/export", payload, format="json").status_code == 401


def test_import_des_clients_cree_complete_et_signale(ctx):
    rows = [
        ["Nom complet", "Raison sociale", "E-mail", "Code postal", "Forme juridique", "Numéro TVA"],
        ["Awa Ndong", "Ndong SARL", "awa@ndong.ga", 241, "SARL", "TVA-1"],
        [None, "Banque Atlantique", None, "BP 12", None, None],
        ["Erreur", "Erreur SA", "pas-un-email", None, None, None],
    ]
    r = ctx["api"].post("/api/import/clients", {"file": _xlsx(rows)}, format="multipart")
    assert r.status_code == 200, r.content
    body = r.json()["data"]
    assert (body["created"], body["updated"], body["errorCount"]) == (1, 1, 1)
    assert body["errors"][0]["row"] == 4
    awa = Client.objects.get(name="Ndong SARL")
    assert (awa.full_name, awa.postal_code, awa.legal_form, awa.vat_number) == (
        "Awa Ndong",
        "241",
        "SARL",
        "TVA-1",
    )
    ctx["client"].refresh_from_db()
    assert (
        ctx["client"].postal_code == "BP 12" and ctx["client"].email == "compta@banque.ga"
    )  # rien d'effacé


def test_import_refuse_un_fichier_illisible_et_le_lecteur(ctx):
    bad = SimpleUploadedFile("x.xlsx", b"pas un classeur")
    r = ctx["api"].post("/api/import/clients", {"file": bad}, format="multipart")
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_FILE"
    viewer = client_for(create_user(Role.DG))
    assert (
        viewer.post(
            "/api/import/clients", {"file": _xlsx([["Nom"]])}, format="multipart"
        ).status_code
        == 403
    )


def test_creation_client_sans_nom_affiche(ctx):
    r = ctx["api"].post(
        "/api/clients",
        {"fullName": "Jean Obame", "civility": "M.", "clientType": "Particulier"},
        format="json",
    )
    assert r.status_code == 201, r.content
    assert r.json()["data"]["name"] == "Jean Obame"
    assert ctx["api"].post("/api/clients", {"city": "Libreville"}, format="json").status_code == 400
    listed = ctx["api"].get("/api/clients?details=1").json()["data"]
    assert next(c for c in listed if c["name"] == "Jean Obame")["clientType"] == "Particulier"


def test_devis_sans_projet_jusqu_a_la_facture(ctx, django_capture_on_commit_callbacks):
    payload = {
        "clientId": str(ctx["client"].id),
        "subject": "Campagne directe",
        "tvaRate": 18,
        "lines": [
            {
                "formatId": str(ctx["fmt_a"].id),
                "daypart": "PRIME",
                "channel": "GTV1",
                "quantity": 2,
                "discountPct": 0,
            },
            {"label": "Frais de production", "unitPriceHt": 100000, "quantity": 1},
        ],
    }
    r = ctx["api"].post("/api/quotes", payload, format="json")
    assert r.status_code == 201, r.content
    quote = r.json()["data"]
    assert quote["projectId"] is None and quote["projectTitle"] == "Campagne directe"
    assert (quote["totalHt"], quote["totalTva"], quote["totalTtc"]) == (
        1_100_000,
        198_000,
        1_298_000,
    )
    assert ctx["api"].get(f"/api/quotes/{quote['id']}/pdf").content[:4] == b"%PDF"
    with django_capture_on_commit_callbacks(execute=True):
        assert ctx["api"].post(f"/api/quotes/{quote['id']}/send", {}).status_code == 200
        assert (
            ctx["api"]
            .post(f"/api/quotes/{quote['id']}/decision", {"decision": "ACCEPT"})
            .status_code
            == 200
        )
        # accepté : le devis quitte le tableau des devis et entre dans les commandes
        listed = lambda scope: [
            q["id"] for q in ctx["api"].get(f"/api/quotes{scope}").json()["data"]
        ]  # noqa: E731
        assert quote["id"] not in listed("") and quote["id"] in listed("?scope=orders")
        assert quote["id"] in listed("?scope=all")
        r = ctx["api"].post(f"/api/quotes/{quote['id']}/invoice", {})
    assert r.status_code == 201, r.content
    assert r.json()["data"]["totalTva"] == 198_000 and r.json()["data"]["projectId"] is None
    order = ctx["api"].get("/api/quotes?scope=orders").json()["data"][0]
    assert order["invoice"]["sentAt"] is None
    assert ctx["api"].get("/api/dashboard").status_code == 200
    other = client_for(create_user(Role.COMMERCIAL))
    assert other.get(f"/api/quotes/{quote['id']}").status_code == 404
    assert other.get("/api/invoices").json()["data"] == []


def test_devis_direct_refuse_une_remise_hors_plafond(ctx):
    r = ctx["api"].post(
        "/api/quotes",
        {
            "clientId": str(ctx["client"].id),
            "subject": "X",
            "lines": [
                {
                    "formatId": str(ctx["fmt_a"].id),
                    "daypart": "PRIME",
                    "channel": "GTV1",
                    "quantity": 1,
                    "discountPct": 99,
                }
            ],
        },
        format="json",
    )
    assert r.status_code == 400 and r.json()["error"]["code"] == "DISCOUNT_EXCEEDED"
