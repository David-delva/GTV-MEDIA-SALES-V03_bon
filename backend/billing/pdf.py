"""Documents PDF (R2, R3, R4) : devis, facture / avoir, reçu de paiement — ReportLab.

Les PDF sont générés à la demande à partir de données inaltérables (devis envoyé, facture,
paiement) : deux téléchargements du même document donnent le même contenu. Les coordonnées
imprimées sur une facture sont celles figées à l'émission (``billing_snapshot`` /
``seller_snapshot``), jamais la fiche client actuelle.
"""

import os
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from django.conf import settings
from django.utils import timezone
from django.utils.formats import date_format
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core import settings_store

from .words import amount_to_words

# ── Palette GTV ───────────────────────────────────────────────────────────────
BLUE       = colors.HexColor("#0055B8")
BLUE_DARK  = colors.HexColor("#00338D")
NAVY       = colors.HexColor("#071B3A")
GREEN      = colors.HexColor("#009A44")
YELLOW     = colors.HexColor("#FCD116")
GREY       = colors.HexColor("#64748B")
GREY_LIGHT = colors.HexColor("#F1F0EB")
LIGHT      = colors.HexColor("#EEF3FB")
LINE       = colors.HexColor("#E7E3DA")
WHITE      = colors.white

DAYPARTS = {"PRIME": "Prime time", "DAY": "Journée", "NUIT": "Nuit", "WEEKEND": "Week-end"}

# ── Styles ────────────────────────────────────────────────────────────────────
_styles = getSampleStyleSheet()
BODY       = ParagraphStyle("body",      parent=_styles["Normal"], fontName="Helvetica",      fontSize=9,  leading=13)
SMALL      = ParagraphStyle("small",     parent=BODY,              fontSize=7.5, leading=10,  textColor=GREY)
BOLD       = ParagraphStyle("bold",      parent=BODY,              fontName="Helvetica-Bold")
RIGHT      = ParagraphStyle("right",     parent=BODY,              alignment=TA_RIGHT)
RIGHT_BOLD = ParagraphStyle("rightbold", parent=BOLD,              alignment=TA_RIGHT)
CENTER     = ParagraphStyle("center",    parent=BODY,              alignment=TA_CENTER)
WHITE_BOLD = ParagraphStyle("whitebold", parent=BOLD,              textColor=WHITE)
WHITE_SM   = ParagraphStyle("whitesm",   parent=SMALL,             textColor=colors.HexColor("#CBD5E1"))
YELLOW_BIG = ParagraphStyle("yellowbig", parent=BODY,              fontName="Helvetica-Bold",
                             fontSize=20, leading=24, textColor=YELLOW)
RIGHT_WHITE = ParagraphStyle("rightwhite", parent=RIGHT, textColor=WHITE)
RIGHT_WHITE_BOLD = ParagraphStyle("rightwb", parent=RIGHT_BOLD, textColor=WHITE)


# ── Utilitaires ───────────────────────────────────────────────────────────────

def money(value, currency: str = "FCFA") -> str:
    value = Decimal(value or 0)
    sign = "-" if value < 0 else ""
    value = abs(value)
    whole = int(value)
    cents = int(round((value - whole) * 100))
    text = f"{whole:,}".replace(",", "\u202f")
    if cents:
        text += f",{cents:02d}"
    return f"{sign}{text} {currency}"


def pct(value) -> str:
    value = Decimal(value or 0).normalize()
    return f"{format(value, 'f').replace('.', ',')} %"


def fdate(value) -> str:
    return date_format(value, "j F Y") if value else "—"


def p(text: str, style=BODY) -> Paragraph:
    return Paragraph(escape(str(text or "")).replace("\n", "<br/>"), style)


def _logo_path() -> str | None:
    """Chemin absolu vers Logo_GabonTV.png dans le dossier static du frontend."""
    candidates = [
        os.path.join(settings.BASE_DIR, "..", "frontend", "public", "images", "Logo_GabonTV.png"),
        os.path.join(settings.BASE_DIR, "staticfiles", "images", "Logo_GabonTV.png"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            return os.path.abspath(path)
    return None


def _wrap(text: str, width: int) -> list[str]:
    words, lines, current = (text or "").split(), [], ""
    for word in words:
        if len(current) + len(word) + 1 > width:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        lines.append(current)
    return lines


def _seller_footer(seller: dict) -> str:
    parts = [seller.get("name", "")]
    for key, label in (("tax_id", "NIF"), ("rccm", "RCCM")):
        if seller.get(key):
            parts.append(f"{label} {seller[key]}")
    if seller.get("bank_details"):
        parts.append(f"Banque : {seller['bank_details']}")
    return " · ".join(x for x in parts if x)


def client_info(client) -> dict:
    return {
        "name": client.name,
        "legal_name": client.legal_name or client.name,
        "address": client.address or "",
        "city": client.city or "",
        "country": client.country or "",
        "tax_id": client.tax_id or "",
        "rccm": client.rccm or "",
        "phone": client.phone or "",
        "email": client.email or "",
        "postal_code": client.postal_code or "",
        "vat_number": client.vat_number or "",
        "legal_form": client.legal_form or "",
    }


def line_label(line) -> str:
    extra = " · ".join(x for x in (
        DAYPARTS.get(getattr(line, "daypart", None) or "", getattr(line, "daypart", None)),
        getattr(line, "channel", None),
    ) if x)
    return f"{line.label} — {extra}" if extra else line.label


# ── Blocs réutilisables ───────────────────────────────────────────────────────

def _party_block(title: str, info: dict) -> list:
    lines = [f"<b>{escape(info.get('legal_name') or info.get('name') or '')}</b>"]
    if info.get("address"):
        lines.append(escape(info["address"]))
    city = " ".join(x for x in (info.get("postal_code"), info.get("city"), info.get("country")) if x)
    if city:
        lines.append(escape(city))
    ids = []
    if info.get("tax_id"):
        ids.append(f"NIF : {escape(info['tax_id'])}")
    if info.get("rccm"):
        ids.append(f"RCCM : {escape(info['rccm'])}")
    if info.get("vat_number"):
        ids.append(f"N° TVA : {escape(info['vat_number'])}")
    if ids:
        lines.append(" · ".join(ids))
    contact = " · ".join(escape(x) for x in (info.get("phone"), info.get("email")) if x)
    if contact:
        lines.append(contact)
    return [
        Paragraph(f"<font color='#009A44' size='7'><b>{title.upper()}</b></font>", BODY),
        Paragraph("<br/>".join(lines), BODY),
    ]


def _header(title: str, number: str, meta: list[tuple[str, str]], seller: dict, buyer: dict) -> list:
    story = []

    # ── Bandeau supérieur : logo + titre document + numéro ──
    logo_path = _logo_path()
    if logo_path:
        logo_cell = Image(logo_path, width=28 * mm, height=22 * mm, kind="proportional")
    else:
        logo_cell = Paragraph(
            "<font color='white' size='11'><b>GTV</b></font>",
            WHITE_BOLD,
        )

    title_cell = Paragraph(
        f"<font color='#FCD116' size='20'><b>{escape(title)}</b></font><br/>"
        f"<font color='white' size='7'>Gabon Télévisions · GTV Media Sales</font>",
        BODY,
    )
    number_cell = [
        Paragraph("<font color='white' size='7'>Numéro</font>", RIGHT_WHITE),
        Paragraph(f"<font color='white' size='13'><b>{escape(number)}</b></font>", RIGHT_WHITE_BOLD),
    ]

    banner = Table(
        [[logo_cell, title_cell, number_cell]],
        colWidths=[32 * mm, 100 * mm, 48 * mm],
    )
    banner.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (-1, -1), NAVY),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING",   (0, 0), (-1, -1), 8),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 8),
        ("TOPPADDING",    (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    story.append(banner)

    # ── Barre tricolore gabonaise ──
    tricolor = Table(
        [["", "", ""]],
        colWidths=[60 * mm, 60 * mm, 60 * mm],
        rowHeights=[3 * mm],
    )
    tricolor.setStyle(TableStyle([
        ("BACKGROUND",    (0, 0), (0, 0), GREEN),
        ("BACKGROUND",    (1, 0), (1, 0), YELLOW),
        ("BACKGROUND",    (2, 0), (2, 0), BLUE),
        ("TOPPADDING",    (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ("LEFTPADDING",   (0, 0), (-1, -1), 0),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 0),
    ]))
    story.append(tricolor)
    story.append(Spacer(1, 6 * mm))

    # ── Bloc émetteur / client / méta ──
    meta_rows = [[
        Paragraph(f"<font color='#64748B' size='7.5'>{escape(k)}</font>", BODY),
        Paragraph(f"<b>{escape(v)}</b>", RIGHT_BOLD),
    ] for k, v in meta]
    meta_table = Table(meta_rows, colWidths=[26 * mm, 28 * mm])
    meta_table.setStyle(TableStyle([
        ("LINEBELOW",     (0, 0), (-1, -2), 0.3, LINE),
        ("TOPPADDING",    (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
    ]))

    parties = Table(
        [[_party_block("Émetteur", seller), _party_block("Client", buyer), meta_table]],
        colWidths=[65 * mm, 65 * mm, 50 * mm],
    )
    parties.setStyle(TableStyle([
        ("VALIGN",        (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND",    (1, 0), (1, 0),   LIGHT),
        ("BOX",           (1, 0), (1, 0),   0.5, LINE),
        ("LINEAFTER",     (0, 0), (0, 0),   0.5, LINE),
        ("LEFTPADDING",   (0, 0), (-1, -1), 7),
        ("RIGHTPADDING",  (0, 0), (-1, -1), 7),
        ("TOPPADDING",    (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(parties)
    story.append(Spacer(1, 7 * mm))
    return story


def _lines_table(rows: list[list], currency: str) -> Table:
    header = [p("Désignation", BOLD), p("Qté", RIGHT_BOLD), p("P.U. HT", RIGHT_BOLD),
              p("Remise", RIGHT_BOLD), p("Total HT", RIGHT_BOLD)]
    data = [header]
    for label, qty, unit, disc, total in rows:
        data.append([p(label), p(str(qty), RIGHT), p(money(unit, currency), RIGHT),
                     p(pct(disc) if disc else "—", RIGHT), p(money(total, currency), RIGHT)])
    table = Table(data, colWidths=[78 * mm, 14 * mm, 32 * mm, 20 * mm, 36 * mm], repeatRows=1)
    style = [
        ("BACKGROUND",    (0, 0), (-1, 0),  NAVY),
        ("TEXTCOLOR",     (0, 0), (-1, 0),  WHITE),
        ("FONTNAME",      (0, 0), (-1, 0),  "Helvetica-Bold"),
        ("FONTSIZE",      (0, 0), (-1, 0),  8),
        ("LINEBELOW",     (0, 0), (-1, 0),  1.0, BLUE),
        ("LINEBELOW",     (0, 1), (-1, -1), 0.3, LINE),
        ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING",    (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    for i in range(1, len(data)):
        if i % 2 == 0:
            style.append(("BACKGROUND", (0, i), (-1, i), GREY_LIGHT))
    table.setStyle(TableStyle(style))
    return table


def _totals(rows: list[tuple[str, str, bool]]) -> Table:
    data = [[p(label, RIGHT_BOLD if strong else RIGHT), p(value, RIGHT_BOLD if strong else RIGHT)]
            for label, value, strong in rows]
    table = Table(data, colWidths=[140 * mm, 40 * mm])
    style = [("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
    for i, (_, _, strong) in enumerate(rows):
        if strong:
            style += [
                ("BACKGROUND",  (0, i), (-1, i), LIGHT),
                ("LINEABOVE",   (0, i), (-1, i), 1.0, BLUE),
                ("TEXTCOLOR",   (0, i), (-1, i), BLUE),
                ("FONTNAME",    (0, i), (-1, i), "Helvetica-Bold"),
            ]
    table.setStyle(TableStyle(style))
    return table


def _render(story: list, footer_text: str, doc_title: str) -> bytes:
    buffer = BytesIO()

    def on_page(canvas, doc):
        canvas.saveState()
        # Barre tricolore en pied de page
        w = 180 * mm
        x0 = 15 * mm
        y0 = 18 * mm
        h = 1.5 * mm
        canvas.setFillColor(GREEN)
        canvas.rect(x0, y0, w / 3, h, fill=1, stroke=0)
        canvas.setFillColor(YELLOW)
        canvas.rect(x0 + w / 3, y0, w / 3, h, fill=1, stroke=0)
        canvas.setFillColor(BLUE)
        canvas.rect(x0 + 2 * w / 3, y0, w / 3, h, fill=1, stroke=0)
        # Texte pied de page
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(GREY)
        y = 13 * mm
        for chunk in _wrap(footer_text, 150)[:2]:
            canvas.drawCentredString(105 * mm, y, chunk)
            y -= 3.5 * mm
        canvas.setFillColor(GREY)
        canvas.drawRightString(195 * mm, 7 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        leftMargin=15 * mm, rightMargin=15 * mm,
        topMargin=12 * mm, bottomMargin=26 * mm,
        title=doc_title, author="GTV Media Sales",
    )
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buffer.getvalue()


# ── Devis ─────────────────────────────────────────────────────────────────────

def quote_pdf(quote) -> bytes:
    seller = settings_store.company_info()
    client = quote.client
    project = quote.project
    meta = [
        ("Date", fdate(timezone.localtime(quote.sent_at).date() if quote.sent_at else timezone.localdate())),
        ("Version", str(quote.version)),
    ]
    if quote.valid_until:
        meta.append(("Valable jusqu'au", fdate(quote.valid_until)))
    if project:
        meta.append(("Projet", project.reference))

    doc_title = "DEVIS" if quote.status != quote.Status.DRAFT else "DEVIS (BROUILLON)"
    story = _header(doc_title, quote.reference or "—", meta, seller, client_info(client))

    if project:
        period = ""
        if project.campaign_start and project.campaign_end:
            period = f" — campagne du {fdate(project.campaign_start)} au {fdate(project.campaign_end)}"
        story += [p(f"Objet : {project.title}{period}", BOLD), Spacer(1, 4 * mm)]
    elif quote.subject:
        story += [p(f"Objet : {quote.subject}", BOLD), Spacer(1, 4 * mm)]

    rows = [[
        line_label(ln)
        + (f" (diffusion du {fdate(ln.start_date)} au {fdate(ln.end_date)})" if ln.start_date else "")
        + (f" — passage prévu vers {ln.ad_break.air_time:%H:%M}" if ln.ad_break_id else ""),
        ln.quantity, ln.unit_price_ht, ln.discount_pct, ln.total_ht,
    ] for ln in quote.lines.all()]
    story += [_lines_table(rows, quote.currency), Spacer(1, 5 * mm)]
    story.append(_totals([
        ("Total HT",              money(quote.total_ht,  quote.currency), False),
        (f"TVA ({pct(quote.tva_rate)})", money(quote.total_tva, quote.currency), False),
        ("Total TTC",             money(quote.total_ttc, quote.currency), True),
    ]))
    story += [
        Spacer(1, 3 * mm),
        p(f"Arrêté le présent devis à la somme de : {amount_to_words(quote.total_ttc, quote.currency)} TTC.", SMALL),
    ]
    if quote.conditions:
        story += [Spacer(1, 6 * mm), p("Conditions particulières", BOLD), p(quote.conditions, SMALL)]

    status_note = {
        quote.Status.ACCEPTED:  "✓ Devis ACCEPTÉ",
        quote.Status.REFUSED:   "✗ Devis REFUSÉ",
        quote.Status.EXPIRED:   "Devis EXPIRÉ",
        quote.Status.REPLACED:  "Devis REMPLACÉ par une version plus récente",
        quote.Status.CANCELLED: "Commande ANNULÉE",
    }.get(quote.status)
    if status_note:
        decided = quote.cancelled_at or quote.client_decision_at
        when = f" le {fdate(timezone.localtime(decided).date())}" if decided else ""
        story += [Spacer(1, 6 * mm), p(status_note + when, BOLD)]
    elif quote.status == quote.Status.SENT:
        story += [
            Spacer(1, 10 * mm),
            Table(
                [[p("Bon pour accord (date, nom, signature et cachet) :", SMALL), ""]],
                colWidths=[90 * mm, 90 * mm], rowHeights=[24 * mm],
                style=TableStyle([
                    ("BOX",    (0, 0), (0, 0), 0.5, LINE),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]),
            ),
            Spacer(1, 2 * mm),
            p("Vous pouvez aussi accepter ce devis en ligne depuis votre espace client.", SMALL),
        ]
    return _render(story, _seller_footer(seller), f"Devis {quote.reference}")


# ── Facture / avoir ───────────────────────────────────────────────────────────

def invoice_pdf(invoice) -> bytes:
    is_credit = invoice.kind == invoice.Kind.CREDIT_NOTE
    meta = [("Date d'émission", fdate(invoice.issue_date))]
    if not is_credit:
        meta.append(("Échéance", fdate(invoice.due_date)))
    if invoice.quote_id and invoice.quote.reference:
        meta.append(("Devis", invoice.quote.reference))
    if is_credit:
        meta.append(("Avoir sur facture", invoice.original_invoice.reference))

    doc_title = "AVOIR" if is_credit else "FACTURE"
    story = _header(doc_title, invoice.reference, meta, invoice.seller_snapshot, invoice.billing_snapshot)

    rows = [[ln.label, ln.quantity, ln.unit_price_ht, ln.discount_pct, ln.total_ht]
            for ln in invoice.lines.all()]
    story += [_lines_table(rows, invoice.currency), Spacer(1, 5 * mm)]

    totals = [
        ("Total HT",                    money(invoice.total_ht,  invoice.currency), False),
        (f"TVA ({pct(invoice.tva_rate)})", money(invoice.total_tva, invoice.currency), False),
        ("Total TTC",                   money(invoice.total_ttc, invoice.currency), True),
    ]
    cancelled = invoice.status == invoice.Status.CANCELLED
    if not is_credit and not cancelled:
        totals += [
            ("Déjà réglé",   money(invoice.amount_paid,  invoice.currency), False),
            ("Reste à payer", money(invoice.balance_due, invoice.currency), True),
        ]
    story.append(_totals(totals))

    word = "le présent avoir" if is_credit else "la présente facture"
    story += [
        Spacer(1, 3 * mm),
        p(f"Arrêté{'e' if not is_credit else ''} {word} à la somme de : "
          f"{amount_to_words(abs(invoice.total_ttc), invoice.currency)} TTC.", SMALL),
    ]
    if cancelled:
        story += [Spacer(1, 4 * mm), p("Facture annulée par avoir.", BOLD)]
    elif not is_credit and invoice.status == invoice.Status.PAID:
        story += [Spacer(1, 4 * mm), p("✓ FACTURE ACQUITTÉE", BOLD)]

    if not is_credit and not cancelled and invoice.seller_snapshot.get("bank_details"):
        story += [
            Spacer(1, 6 * mm),
            p("Règlement", BOLD),
            p(f"Virement : {invoice.seller_snapshot['bank_details']}", SMALL),
            p(f"Merci de rappeler la référence {invoice.reference} lors de votre paiement.", SMALL),
        ]
    if invoice.notes:
        story += [Spacer(1, 4 * mm), p(invoice.notes, SMALL)]

    footer = settings_store.text_setting("invoice_footer") or _seller_footer(invoice.seller_snapshot)
    return _render(story, f"{_seller_footer(invoice.seller_snapshot)} — {footer}",
                   f"{'Avoir' if is_credit else 'Facture'} {invoice.reference}")


# ── Reçu ──────────────────────────────────────────────────────────────────────

def receipt_pdf(payment) -> bytes:
    invoice = payment.invoice
    paid_until = sum(
        (pm.amount for pm in invoice.payments.all()
         if pm.status == pm.Status.CONFIRMED and pm.cancelled_at is None
         and (pm.created_at, pm.reference) <= (payment.created_at, payment.reference)),
        Decimal(0),
    )
    credited = sum((-c.total_ttc for c in invoice.credit_notes.all()), Decimal(0))
    remaining = max(invoice.total_ttc - credited - paid_until, Decimal(0))
    meta = [("Date du paiement", fdate(payment.paid_on)), ("Facture", invoice.reference)]
    story = _header("REÇU DE PAIEMENT", payment.reference, meta,
                    invoice.seller_snapshot, invoice.billing_snapshot)

    amount = money(payment.amount, invoice.currency)
    rows = [
        ["Montant reçu",              amount],
        ["En lettres",                amount_to_words(payment.amount, invoice.currency)],
        ["Mode de paiement",          payment.get_method_display()],
        ["Référence de transaction",  payment.transaction_ref or "—"],
        ["Facture réglée",            f"{invoice.reference} du {fdate(invoice.issue_date)}"
                                      f" — {money(invoice.total_ttc, invoice.currency)} TTC"],
        ["Reste dû après ce paiement", money(remaining, invoice.currency)],
        (["Encaissé par",  payment.received_by.name] if payment.received_by_id
         else ["Déclaré par", "Le client, depuis son espace client"]),
    ]
    table = Table([[p(k, BOLD), p(v)] for k, v in rows], colWidths=[58 * mm, 122 * mm])
    style = [
        ("LINEBELOW",     (0, 0), (-1, -1), 0.3, LINE),
        ("TOPPADDING",    (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("VALIGN",        (0, 0), (-1, -1), "TOP"),
    ]
    for i in range(0, len(rows), 2):
        style.append(("BACKGROUND", (0, i), (-1, i), GREY_LIGHT))
    style.append(("BACKGROUND", (0, 0), (-1, 0), LIGHT))
    table.setStyle(TableStyle(style))
    story += [table, Spacer(1, 8 * mm)]

    if payment.cancelled_at:
        story += [p(
            f"REÇU ANNULÉ le {fdate(timezone.localtime(payment.cancelled_at).date())} : "
            f"{payment.cancel_reason or ''}",
            BOLD,
        )]
    else:
        story += [p("Pour GTV Media Sales — reçu établi électroniquement, valable sans signature.", SMALL)]

    return _render(story, _seller_footer(invoice.seller_snapshot), f"Reçu {payment.reference}")
