from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.utils import timezone

from accounts.models import Role
from core.models import Notification
from core.tests.factories import client_for, create_user, setup_catalog
from quotes.models import QuoteRequest, TrackingToken

pytestmark = pytest.mark.django_db


@pytest.fixture
def ctx():
    return setup_catalog(create_user(Role.ADMIN))


def make_request(ctx, email="awa@acme.ga", expires_in=timedelta(days=2), status="SOUMISE"):
    body = {
        "rateCardId": None, "selections": [],
        "brief": {"objective": "NOTORIETE"},
        "contact": {"companyName": "ACME", "fullName": "Awa Mbala", "email": email},
    }
    ref = client_for().post("/api/public/quote-requests", body).json()["data"]
    qr = QuoteRequest.objects.get(reference=ref["reference"])
    QuoteRequest.objects.filter(pk=qr.pk).update(status=status)
    TrackingToken.objects.filter(subject_id=qr.id).update(expires_at=timezone.now() + expires_in)
    Notification.objects.all().delete()
    return qr, ref["trackingToken"]


def run(*args):
    out = StringIO()
    call_command("send_expiry_reminders", *args, stdout=out)
    return out.getvalue().strip()


def test_rappel_envoye_une_seule_fois_sans_le_lien(ctx, mailoutbox):
    qr, token = make_request(ctx)
    assert run() == "1 rappel(s) mis en file."
    assert len(mailoutbox) == 1
    mail = mailoutbox[0]
    assert mail.to == ["awa@acme.ga"] and qr.reference in mail.subject and "expire" in mail.subject
    assert token not in mail.body and "/demande/" not in mail.body  # seul le hachage existe
    assert qr.reference in mail.body
    assert Notification.objects.get().status == "SENT"
    assert TrackingToken.objects.get(subject_id=qr.id).reminder_sent_at is not None
    assert run() == "0 rappel(s) mis en file." and len(mailoutbox) == 1  # pas de second rappel


def test_fenetre_expires_et_demandes_closes_ignores(ctx, mailoutbox):
    make_request(ctx, email="loin@x.ga", expires_in=timedelta(days=10))      # trop tôt
    make_request(ctx, email="expire@x.ga", expires_in=timedelta(hours=-1))   # déjà expiré
    make_request(ctx, email="clos@x.ga", status="CLOS")                      # demande close
    make_request(ctx, email="refus@x.ga", status="REFUSE")
    ok, _ = make_request(ctx, email="ok@x.ga", expires_in=timedelta(days=3) - timedelta(minutes=1))
    assert run() == "1 rappel(s) mis en file."
    assert [m.to for m in mailoutbox] == [["ok@x.ga"]]
    assert ok.reference in mailoutbox[0].subject


def test_jeton_revoque_ou_demande_supprimee_ignores(ctx, mailoutbox):
    a, _ = make_request(ctx, email="a@x.ga")
    b, _ = make_request(ctx, email="b@x.ga")
    TrackingToken.objects.filter(subject_id=a.id).update(revoked_at=timezone.now())
    QuoteRequest.objects.filter(pk=b.pk).update(deleted_at=timezone.now())
    assert run() == "0 rappel(s) mis en file." and not mailoutbox


def test_dry_run_ne_modifie_rien(ctx, mailoutbox):
    qr, _ = make_request(ctx)
    assert run("--dry-run") == "1 à rappeler (simulation)."
    assert not mailoutbox and not Notification.objects.exists()
    assert TrackingToken.objects.get(subject_id=qr.id).reminder_sent_at is None


def test_option_days(ctx, mailoutbox):
    make_request(ctx, expires_in=timedelta(days=6))
    assert run() == "0 rappel(s) mis en file."
    assert run("--days", "7") == "1 rappel(s) mis en file."


def test_echec_denvoi_consigne_mais_le_rappel_est_marque(ctx, monkeypatch):
    qr, _ = make_request(ctx)
    monkeypatch.setattr("quotes.notifications.send_mail", lambda *a, **k: (_ for _ in ()).throw(OSError("SMTP")))
    assert run() == "1 rappel(s) mis en file."
    assert Notification.objects.get().status == "FAILED"
    assert TrackingToken.objects.get(subject_id=qr.id).reminder_sent_at is not None
