"""Visuels des formats : envoi par l'administration, diffusion sur le site public."""

import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from accounts.models import Role
from catalog.models import Format, FormatImage
from core.models import AuditLog
from core.tests.factories import client_for, create_format, create_user, setup_catalog

pytestmark = pytest.mark.django_db


def picture(kind="PNG", size=(40, 20), color="red", name="visuel.png"):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, kind)
    return SimpleUploadedFile(name, buffer.getvalue())


@pytest.fixture
def admin():
    return create_user(Role.ADMIN)


@pytest.mark.parametrize("kind", ["JPEG", "PNG", "WEBP", "GIF", "BMP"])
def test_creation_avec_image(admin, kind):
    r = client_for(admin).post(
        "/api/admin/formats",
        {
            "code": "spot_img",
            "label": "Spot illustré",
            "category": "SPOT",
            "durationSec": "20",
            "image": picture(kind),
        },
        format="multipart",
    )
    assert r.status_code == 201, r.content
    body = r.json()["data"]
    assert (body["code"], body["durationSec"], body["isActive"]) == ("SPOT_IMG", 20, True)
    served = client_for().get("/api" + body["imageUrl"])  # visiteur anonyme
    assert served.status_code == 200 and served["Content-Type"] == "image/webp"
    assert Image.open(io.BytesIO(served.content)).size == (40, 20)


def test_creation_avec_fichier_non_image_ne_cree_rien(admin):
    r = client_for(admin).post(
        "/api/admin/formats",
        {
            "code": "SPOT_X",
            "label": "X",
            "category": "SPOT",
            "image": SimpleUploadedFile("faux.png", b"<script>alert(1)</script>"),
        },
        format="multipart",
    )
    assert r.status_code == 400 and r.json()["error"]["code"] == "INVALID_IMAGE"
    assert not Format.objects.filter(code="SPOT_X").exists()


def test_remplacement_change_l_url_et_reduit_les_grandes_images(admin):
    fmt = create_format()
    api = client_for(admin)
    url = f"/api/admin/formats/{fmt.id}/image"
    first = api.put(url, {"image": picture()}, format="multipart").json()["data"]["imageUrl"]
    second = api.put(url, {"image": picture(size=(3200, 1600), color="blue")}, format="multipart")
    assert second.status_code == 200
    assert second.json()["data"]["imageUrl"] != first
    assert FormatImage.objects.count() == 1
    assert Image.open(io.BytesIO(bytes(FormatImage.objects.get().content))).size == (1600, 800)
    assert AuditLog.objects.filter(action="FORMAT_IMAGE_UPDATED", entity_id=fmt.id).count() == 2
    listed = api.get("/api/admin/formats").json()["data"][0]
    assert listed["imageUrl"] == second.json()["data"]["imageUrl"]
    patched = api.patch(f"/api/admin/formats/{fmt.id}", {"label": "Autre"}).json()["data"]
    assert patched["imageUrl"] == listed["imageUrl"]


def test_image_trop_lourde_ou_absente_refusee(admin):
    fmt = create_format()
    url = f"/api/admin/formats/{fmt.id}/image"
    big = SimpleUploadedFile("gros.png", b"0" * (5 * 1024 * 1024 + 1))
    assert client_for(admin).put(url, {"image": big}, format="multipart").status_code == 413
    assert client_for(admin).put(url, {}, format="multipart").status_code == 400
    assert not FormatImage.objects.exists()


def test_envoi_reserve_a_l_administrateur():
    fmt = create_format()
    r = client_for(create_user(Role.COMMERCIAL)).put(
        f"/api/admin/formats/{fmt.id}/image", {"image": picture()}, format="multipart"
    )
    assert r.status_code == 403


def test_catalogue_public_expose_l_image_ou_null(admin):
    ctx = setup_catalog(admin)
    client_for(admin).put(
        f"/api/admin/formats/{ctx['fmt_a'].id}/image", {"image": picture()}, format="multipart"
    )
    lines = client_for().get("/api/public/catalog").json()["data"]["lines"]
    by_format = {line["formatId"]: line["imageUrl"] for line in lines}
    assert by_format[str(ctx["fmt_a"].id)].startswith(f"/public/formats/{ctx['fmt_a'].id}/image?v=")
    assert by_format[str(ctx["fmt_b"].id)] is None
    assert client_for().get(f"/api/public/formats/{ctx['fmt_b'].id}/image").status_code == 404
