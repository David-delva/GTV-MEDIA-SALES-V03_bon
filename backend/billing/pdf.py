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
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import (
    Flowable,
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from core import settings_store

from .words import amount_to_words

# ── Palette GTV (alignée sur le design system de l'application) ──────────────
BLUE = colors.HexColor("#0055B8")
NAVY = colors.HexColor("#071B3A")
GREEN = colors.HexColor("#009A44")
YELLOW = colors.HexColor("#FCD116")
INK = colors.HexColor("#151A24")
INK_2 = colors.HexColor("#363E4E")
GREY = colors.HexColor("#636D80")
GREY_SOFT = colors.HexColor("#8C95A6")
GREY_LIGHT = colors.HexColor("#F6F7F9")
LIGHT = colors.HexColor("#EEF4FC")
LINE = colors.HexColor("#DFE3EA")
WHITE = colors.white

DAYPARTS = {"PRIME": "Prime time", "DAY": "Journée", "NUIT": "Nuit", "WEEKEND": "Week-end"}

PAGE_W = A4[0]
MARGIN = 16 * mm
CONTENT_W = PAGE_W - 2 * MARGIN  # 178 mm

# ── Styles ────────────────────────────────────────────────────────────────────
_styles = getSampleStyleSheet()
BODY = ParagraphStyle(
    "body",
    parent=_styles["Normal"],
    fontName="Helvetica",
    fontSize=8.8,
    leading=12.5,
    textColor=INK_2,
)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=7.4, leading=10, textColor=GREY)
BOLD = ParagraphStyle("bold", parent=BODY, fontName="Helvetica-Bold", textColor=INK)
RIGHT = ParagraphStyle("right", parent=BODY, alignment=TA_RIGHT)
RIGHT_BOLD = ParagraphStyle("rightbold", parent=BOLD, alignment=TA_RIGHT)
LABEL = ParagraphStyle(
    "label", parent=BODY, fontName="Helvetica-Bold", fontSize=6.4, leading=8.5, textColor=GREY
)
LABEL_R = ParagraphStyle("labelr", parent=LABEL, alignment=TA_RIGHT)
TH = ParagraphStyle("th", parent=LABEL, textColor=NAVY)
TH_R = ParagraphStyle("thr", parent=TH, alignment=TA_RIGHT)
WHITE_R = ParagraphStyle(
    "whiter", parent=RIGHT, textColor=WHITE, fontName="Helvetica-Bold", fontSize=10.5, leading=14
)
WHITE_L = ParagraphStyle(
    "whitel", parent=BODY, textColor=WHITE, fontName="Helvetica-Bold", fontSize=9, leading=14
)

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
    extra = " · ".join(
        x
        for x in (
            DAYPARTS.get(getattr(line, "daypart", None) or "", getattr(line, "daypart", None)),
            getattr(line, "channel", None),
        )
        if x
    )
    return f"{line.label} — {extra}" if extra else line.label


# ── Blocs réutilisables ───────────────────────────────────────────────────────


def _label(text: str, style=LABEL) -> Paragraph:
    """Petit intitulé en capitales espacées (« FACTURÉ À », « ÉCHÉANCE »…)."""
    return Paragraph(escape(text.upper()), style)


def _tricolor(width: float = CONTENT_W, height: float = 1.1 * mm) -> Table:
    third = width / 3
    bar = Table([["", "", ""]], colWidths=[third] * 3, rowHeights=[height])
    bar.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, 0), GREEN),
                ("BACKGROUND", (1, 0), (1, 0), YELLOW),
                ("BACKGROUND", (2, 0), (2, 0), BLUE),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return bar


def _party_lines(info: dict) -> list[str]:
    lines = []
    if info.get("address"):
        lines.append(escape(info["address"]))
    city = " ".join(
        x for x in (info.get("postal_code"), info.get("city"), info.get("country")) if x
    )
    if city:
        lines.append(escape(city))
    ids = []
    if info.get("tax_id"):
        ids.append(f"NIF {escape(info['tax_id'])}")
    if info.get("rccm"):
        ids.append(f"RCCM {escape(info['rccm'])}")
    if info.get("vat_number"):
        ids.append(f"TVA {escape(info['vat_number'])}")
    if ids:
        lines.append(" · ".join(ids))
    contact = " · ".join(escape(x) for x in (info.get("phone"), info.get("email")) if x)
    if contact:
        lines.append(contact)
    return lines


def _party_block(title: str, info: dict) -> list:
    name = escape(info.get("legal_name") or info.get("name") or "")
    return [
        _label(title),
        Spacer(1, 1.6 * mm),
        Paragraph(f"<font name='Helvetica-Bold' size='10' color='#151A24'>{name}</font>", BODY),
        Spacer(1, 0.8 * mm),
        Paragraph("<br/>".join(_party_lines(info)) or "—", BODY),
    ]


def _header(
    title: str,
    number: str,
    meta: list[tuple[str, str]],
    seller: dict,
    buyer: dict,
    highlight: tuple[str, str, str] | None = None,
    buyer_title: str = "Facturé à",
) -> list:
    """En-tête de document : identité de la régie, titre, références, client.

    ``highlight`` = (intitulé, montant, sous-titre) : encadré « Net à payer » à droite du client.
    """
    story = []

    # ── Identité émetteur (gauche) · titre du document (droite) ──
    logo_path = _logo_path()
    logo = (
        Image(logo_path, width=24 * mm, height=18 * mm, kind="proportional")
        if logo_path
        else Paragraph("<font size='14' color='#071B3A'><b>GTV</b></font>", BODY)
    )
    seller_name = escape(seller.get("name") or "Gabon Télévisions")
    seller_lines = _party_lines(seller)
    identity = [
        Paragraph(
            f"<font name='Helvetica-Bold' size='10.5' color='#071B3A'>{seller_name}</font>", BODY
        ),
        Paragraph(
            "<font color='#009A44' size='7'><b>RÉGIE PUBLICITAIRE · GTV MEDIA SALES</b></font>",
            BODY,
        ),
        Spacer(1, 1.2 * mm),
        Paragraph("<br/>".join(seller_lines), SMALL) if seller_lines else Spacer(1, 0),
    ]
    title_block = [
        Paragraph(
            f"<font name='Helvetica-Bold' size='22' color='#071B3A'>{escape(title.capitalize() if title.isupper() else title)}</font>",
            ParagraphStyle("doctitle", parent=RIGHT, leading=26),
        ),
        Spacer(1, 1.5 * mm),
        Paragraph(
            f"<font color='#636D80' size='8'>N°</font>&nbsp;&nbsp;"
            f"<font name='Helvetica-Bold' size='11' color='#151A24'>{escape(number)}</font>",
            RIGHT,
        ),
    ]
    top = Table([[logo, identity, title_block]], colWidths=[28 * mm, 82 * mm, 68 * mm])
    top.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ("LEFTPADDING", (1, 0), (1, 0), 4),
            ]
        )
    )
    story += [top, Spacer(1, 6 * mm), _tricolor(), Spacer(1, 6 * mm)]

    # ── Bandeau de références (date, échéance, devis…) ──
    if meta:
        width = CONTENT_W / len(meta)
        cells = [
            [
                [_label(k), Spacer(1, 1.2 * mm), Paragraph(f"<b>{escape(v)}</b>", BOLD)]
                for k, v in meta
            ]
        ]
        strip = Table(cells, colWidths=[width] * len(meta))
        style = [
            ("BACKGROUND", (0, 0), (-1, -1), GREY_LIGHT),
            ("LINEABOVE", (0, 0), (-1, 0), 0.6, LINE),
            ("LINEBELOW", (0, 0), (-1, 0), 0.6, LINE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ]
        for i in range(1, len(meta)):
            style.append(("LINEBEFORE", (i, 0), (i, 0), 0.6, LINE))
        strip.setStyle(TableStyle(style))
        story += [strip, Spacer(1, 7 * mm)]

    # ── Client (+ montant mis en avant) ──
    client = _party_block(buyer_title, buyer)
    if highlight:
        label, amount, sub = highlight
        box = Table(
            [
                [_label(label, LABEL_R)],
                [
                    Paragraph(
                        f"<font name='Helvetica-Bold' size='17' color='#071B3A'>{escape(amount)}</font>",
                        ParagraphStyle("hl", parent=RIGHT, leading=21),
                    )
                ],
                [Paragraph(escape(sub), ParagraphStyle("hlsub", parent=SMALL, alignment=TA_RIGHT))],
            ],
            colWidths=[70 * mm],
        )
        box.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), LIGHT),
                    ("LINEBEFORE", (0, 0), (0, -1), 2.2, BLUE),
                    ("LEFTPADDING", (0, 0), (-1, -1), 10),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                    ("TOPPADDING", (0, 0), (0, 0), 9),
                    ("TOPPADDING", (0, 1), (-1, -1), 2),
                    ("BOTTOMPADDING", (0, -1), (-1, -1), 9),
                ]
            )
        )
        right = box
    else:
        right = ""
    parties = Table([[client, right]], colWidths=[CONTENT_W - 72 * mm, 72 * mm])
    parties.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    story += [parties, Spacer(1, 8 * mm)]
    return story


def _subject(text: str) -> list:
    """Ligne « Objet » du document."""
    row = Table([[_label("Objet"), p(text, BOLD)]], colWidths=[16 * mm, CONTENT_W - 16 * mm])
    row.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (0, 0), 2.2),
                ("TOPPADDING", (1, 0), (1, 0), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return [row, Spacer(1, 5 * mm)]


def _lines_table(rows: list[list], currency: str) -> Table:
    header = [
        p("N°", TH),
        p("Désignation", TH),
        p("Qté", TH_R),
        p("P.U. HT", TH_R),
        p("Remise", TH_R),
        p("Total HT", TH_R),
    ]
    data = [header]
    for i, (label, qty, unit, disc, total) in enumerate(rows, start=1):
        data.append(
            [
                p(f"{i:02d}", SMALL),
                p(label),
                p(str(qty), RIGHT),
                p(money(unit, currency), RIGHT),
                p(pct(disc) if disc else "—", RIGHT),
                p(money(total, currency), RIGHT_BOLD),
            ]
        )
    table = Table(
        data, colWidths=[10 * mm, 70 * mm, 13 * mm, 30 * mm, 19 * mm, 36 * mm], repeatRows=1
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), GREY_LIGHT),
                ("LINEABOVE", (0, 0), (-1, 0), 0.6, LINE),
                ("LINEBELOW", (0, 0), (-1, 0), 1.0, NAVY),
                ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("VALIGN", (0, 0), (-1, 0), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, 0), 6),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
                ("TOPPADDING", (0, 1), (-1, -1), 6.5),
                ("BOTTOMPADDING", (0, 1), (-1, -1), 6.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return table


def _totals(rows: list[tuple[str, str, bool]]) -> Table:
    """Récapitulatif chiffré. La première ligne « forte » est le total TTC (bandeau navy),
    les suivantes (reste à payer) sont soulignées."""
    data, style = (
        [],
        [
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 4.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ],
    )
    first_strong = True
    for i, (label, value, strong) in enumerate(rows):
        if strong and first_strong:
            data.append([p(label, WHITE_L), p(value, WHITE_R)])
            style += [
                ("BACKGROUND", (0, i), (-1, i), NAVY),
                ("TOPPADDING", (0, i), (-1, i), 7),
                ("BOTTOMPADDING", (0, i), (-1, i), 7),
            ]
            first_strong = False
        elif strong:
            data.append(
                [
                    p(label, BOLD),
                    p(value, ParagraphStyle("due", parent=RIGHT_BOLD, fontSize=10.5, leading=14)),
                ]
            )
            style += [
                ("BACKGROUND", (0, i), (-1, i), LIGHT),
                ("LINEBEFORE", (0, i), (0, i), 2.2, BLUE),
            ]
        else:
            data.append([p(label), p(value, RIGHT)])
            style.append(("LINEBELOW", (0, i), (-1, i), 0.4, LINE))
    table = Table(data, colWidths=[40 * mm, 44 * mm])
    table.setStyle(TableStyle(style))
    table.hAlign = "RIGHT"
    return table


def _summary(totals: Table, left: list) -> Table:
    """Bloc final : mentions (montant en lettres, règlement…) à gauche, totaux à droite."""
    block = Table([[left or "", totals]], colWidths=[CONTENT_W - 84 * mm, 84 * mm])
    block.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (0, 0), 8 * mm),
                ("RIGHTPADDING", (1, 0), (1, 0), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    return block


def _words(prefix: str, amount, currency: str) -> list:
    return [
        _label("Arrêté à la somme de"),
        Spacer(1, 1.2 * mm),
        Paragraph(
            f"<i>{escape(amount_to_words(amount, currency))} TTC</i>",
            ParagraphStyle("words", parent=BODY, textColor=INK),
        ),
        Paragraph(escape(prefix), SMALL) if prefix else Spacer(1, 0),
    ]


def _info_box(title: str, lines: list[str]) -> Table:
    """Encadré d'information (règlement, conditions…)."""
    content = [_label(title), Spacer(1, 1.5 * mm)] + [Paragraph(line, BODY) for line in lines]
    box = Table([[content]], colWidths=[CONTENT_W])
    box.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.6, LINE),
                ("LEFTPADDING", (0, 0), (-1, -1), 9),
                ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
            ]
        )
    )
    return box


# ── Mise en page (pied, numérotation, tampon) ─────────────────────────────────

# Couleurs des tampons de statut
STAMP_GREEN = "#008A3D"
STAMP_RED = "#B03126"
STAMP_GREY = "#8C95A6"


class Stamp(Flowable):
    """Tampon incliné (« ACQUITTÉE », « ACCEPTÉ »…), à la manière d'un cachet apposé."""

    def __init__(self, text: str, color: str, sub: str = ""):
        super().__init__()
        self.text, self.color, self.sub = text, colors.HexColor(color), sub
        self.w = (
            max(stringWidth(text, "Helvetica-Bold", 15), stringWidth(sub, "Helvetica", 7)) + 14 * mm
        )
        self.h = 15 * mm if sub else 11 * mm

    def wrap(self, avail_w, avail_h):
        return self.w + 6 * mm, self.h + 10 * mm

    def draw(self):
        c = self.canv
        c.saveState()
        c.translate(self.w / 2 + 3 * mm, self.h / 2 + 5 * mm)
        c.rotate(8)
        c.setStrokeColor(self.color)
        c.setFillColor(self.color)
        c.setFillAlpha(0.9)
        c.setStrokeAlpha(0.9)
        w, h = self.w, self.h
        c.setLineWidth(1.6)
        c.roundRect(-w / 2, -h / 2, w, h, 2.2 * mm, stroke=1, fill=0)
        c.setLineWidth(0.5)
        c.roundRect(
            -w / 2 + 1.2 * mm,
            -h / 2 + 1.2 * mm,
            w - 2.4 * mm,
            h - 2.4 * mm,
            1.6 * mm,
            stroke=1,
            fill=0,
        )
        c.setFont("Helvetica-Bold", 15)
        c.drawCentredString(0, 1.2 * mm if self.sub else -2 * mm, self.text)
        if self.sub:
            c.setFont("Helvetica", 7)
            c.drawCentredString(0, -4.2 * mm, self.sub)
        c.restoreState()


def _render(story: list, footer_text: str, doc_title: str) -> bytes:
    """Assemble le PDF (pied de page et numérotation « Page n / total »)."""
    buffer = BytesIO()

    class NumberedCanvas(pdfcanvas.Canvas):
        """Canvas en deux passes pour afficher « Page n / total »."""

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._pages)
            for state in self._pages:
                self.__dict__.update(state)
                self._decorate(total)
                super().showPage()
            super().save()

        def _decorate(self, total: int):
            self.saveState()
            # Filet tricolore fin + mentions légales
            y = 19 * mm
            third = CONTENT_W / 3
            for i, col in enumerate((GREEN, YELLOW, BLUE)):
                self.setFillColor(col)
                self.rect(MARGIN + i * third, y, third, 0.7 * mm, fill=1, stroke=0)
            self.setFont("Helvetica", 6.8)
            self.setFillColor(GREY)
            line_y = 14.5 * mm
            for chunk in _wrap(footer_text, 135)[:2]:
                self.drawCentredString(PAGE_W / 2, line_y, chunk)
                line_y -= 3.3 * mm
            self.setFont("Helvetica", 6.8)
            self.setFillColor(GREY_SOFT)
            self.drawString(MARGIN, 7 * mm, doc_title)
            self.drawRightString(PAGE_W - MARGIN, 7 * mm, f"Page {self._pageNumber} / {total}")
            self.restoreState()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        # Le cadre ReportLab ajoute 6 pt de marge intérieure : on la compense pour que
        # tableaux et paragraphes s'alignent exactement sur MARGIN.
        leftMargin=MARGIN - 6,
        rightMargin=MARGIN - 6,
        topMargin=14 * mm - 6,
        bottomMargin=27 * mm - 6,
        title=doc_title,
        author="GTV Media Sales",
        creator="GTV Media Sales",
    )
    doc.build(story, canvasmaker=NumberedCanvas)
    return buffer.getvalue()


# ── Devis ─────────────────────────────────────────────────────────────────────


def quote_pdf(quote) -> bytes:
    seller = settings_store.company_info()
    client = quote.client
    project = quote.project
    meta = [
        (
            "Date",
            fdate(
                timezone.localtime(quote.sent_at).date() if quote.sent_at else timezone.localdate()
            ),
        ),
        ("Version", str(quote.version)),
    ]
    if quote.valid_until:
        meta.append(("Valable jusqu'au", fdate(quote.valid_until)))
    if project:
        meta.append(("Projet", project.reference))

    is_draft = quote.status == quote.Status.DRAFT
    doc_title = "Devis (brouillon)" if is_draft else "Devis"
    highlight = (
        "Montant TTC",
        money(quote.total_ttc, quote.currency),
        f"Offre valable jusqu'au {fdate(quote.valid_until)}"
        if quote.valid_until
        else "Proposition commerciale",
    )
    story = _header(
        doc_title, quote.reference or "—", meta, seller, client_info(client), highlight, "Client"
    )

    if project:
        period = ""
        if project.campaign_start and project.campaign_end:
            period = (
                f" — campagne du {fdate(project.campaign_start)} au {fdate(project.campaign_end)}"
            )
        story += _subject(f"{project.title}{period}")
    elif quote.subject:
        story += _subject(quote.subject)

    rows = [
        [
            line_label(ln)
            + (
                f" (diffusion du {fdate(ln.start_date)} au {fdate(ln.end_date)})"
                if ln.start_date
                else ""
            )
            + (f" — passage prévu vers {ln.ad_break.air_time:%H:%M}" if ln.ad_break_id else ""),
            ln.quantity,
            ln.unit_price_ht,
            ln.discount_pct,
            ln.total_ht,
        ]
        for ln in quote.lines.all()
    ]
    story += [_lines_table(rows, quote.currency), Spacer(1, 6 * mm)]
    totals = _totals(
        [
            ("Total HT", money(quote.total_ht, quote.currency), False),
            (f"TVA ({pct(quote.tva_rate)})", money(quote.total_tva, quote.currency), False),
            ("Total TTC", money(quote.total_ttc, quote.currency), True),
        ]
    )
    words = _words("", quote.total_ttc, quote.currency)
    story.append(_summary(totals, words))

    if quote.conditions:
        story += [
            Spacer(1, 7 * mm),
            _info_box(
                "Conditions particulières", [escape(quote.conditions).replace("\n", "<br/>")]
            ),
        ]

    stamp = None
    status_stamp = {
        quote.Status.ACCEPTED: ("ACCEPTÉ", STAMP_GREEN),
        quote.Status.REFUSED: ("REFUSÉ", STAMP_RED),
        quote.Status.EXPIRED: ("EXPIRÉ", STAMP_GREY),
        quote.Status.REPLACED: ("REMPLACÉ", STAMP_GREY),
        quote.Status.CANCELLED: ("ANNULÉ", STAMP_RED),
    }.get(quote.status)
    if status_stamp:
        decided = quote.cancelled_at or quote.client_decision_at
        when = f"le {fdate(timezone.localtime(decided).date())}" if decided else ""
        stamp = (status_stamp[0], status_stamp[1], when)
        if quote.status == quote.Status.REPLACED:
            story += [
                Spacer(1, 5 * mm),
                p("Ce devis a été remplacé par une version plus récente.", SMALL),
            ]
    elif is_draft:
        stamp = ("BROUILLON", STAMP_GREY, "document non contractuel")
    elif quote.status == quote.Status.SENT:
        signature = Table(
            [
                [
                    [
                        _label("Bon pour accord"),
                        Spacer(1, 1.2 * mm),
                        p("Date, nom, signature et cachet de l'annonceur", SMALL),
                    ],
                    [
                        _label("Pour la régie"),
                        Spacer(1, 1.2 * mm),
                        p(seller.get("name") or "Gabon Télévisions", SMALL),
                    ],
                ]
            ],
            colWidths=[CONTENT_W / 2, CONTENT_W / 2],
            rowHeights=[28 * mm],
        )
        signature.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (0, 0), 0.6, LINE),
                    ("BOX", (1, 0), (1, 0), 0.6, LINE),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                ]
            )
        )
        story += [
            Spacer(1, 9 * mm),
            KeepTogether(
                [
                    signature,
                    Spacer(1, 2.5 * mm),
                    p(
                        "Vous pouvez aussi accepter ce devis en ligne depuis votre espace client.",
                        SMALL,
                    ),
                ]
            ),
        ]
    if stamp:  # le tampon se place sous le montant en lettres, à côté des totaux
        words += [Spacer(1, 5 * mm), Stamp(*stamp)]
    return _render(story, _seller_footer(seller), f"Devis {quote.reference}")


# ── Facture / avoir ───────────────────────────────────────────────────────────


def invoice_pdf(invoice) -> bytes:
    is_credit = invoice.kind == invoice.Kind.CREDIT_NOTE
    cancelled = invoice.status == invoice.Status.CANCELLED
    paid = not is_credit and invoice.status == invoice.Status.PAID
    meta = [("Date d'émission", fdate(invoice.issue_date))]
    if not is_credit:
        meta.append(("Échéance", fdate(invoice.due_date)))
    if invoice.quote_id and invoice.quote.reference:
        meta.append(("Devis", invoice.quote.reference))
    if is_credit:
        meta.append(("Avoir sur facture", invoice.original_invoice.reference))
    meta.append(("Devise", invoice.currency))

    if is_credit:
        highlight = (
            "Montant de l'avoir",
            money(invoice.total_ttc, invoice.currency),
            f"Sur la facture {invoice.original_invoice.reference}",
        )
    elif cancelled:
        highlight = (
            "Montant TTC",
            money(invoice.total_ttc, invoice.currency),
            "Facture annulée par avoir",
        )
    elif paid:
        highlight = ("Net à payer", money(0, invoice.currency), "Facture intégralement réglée")
    else:
        highlight = (
            "Net à payer",
            money(invoice.balance_due, invoice.currency),
            f"À régler avant le {fdate(invoice.due_date)}",
        )

    doc_title = "Avoir" if is_credit else "Facture"
    story = _header(
        doc_title,
        invoice.reference,
        meta,
        invoice.seller_snapshot,
        invoice.billing_snapshot,
        highlight,
    )

    rows = [
        [ln.label, ln.quantity, ln.unit_price_ht, ln.discount_pct, ln.total_ht]
        for ln in invoice.lines.all()
    ]
    story += [_lines_table(rows, invoice.currency), Spacer(1, 6 * mm)]

    totals = [
        ("Total HT", money(invoice.total_ht, invoice.currency), False),
        (f"TVA ({pct(invoice.tva_rate)})", money(invoice.total_tva, invoice.currency), False),
        ("Total TTC", money(invoice.total_ttc, invoice.currency), True),
    ]
    if not is_credit and not cancelled:
        totals += [
            ("Déjà réglé", money(invoice.amount_paid, invoice.currency), False),
            ("Reste à payer", money(invoice.balance_due, invoice.currency), True),
        ]
    word = "Arrêté le présent avoir." if is_credit else "Arrêtée la présente facture."
    words = _words(word, abs(invoice.total_ttc), invoice.currency)
    story.append(_summary(_totals(totals), words))

    if not is_credit and not cancelled and not paid:
        bank = invoice.seller_snapshot.get("bank_details")
        lines = []
        if bank:
            lines.append(f"<b>Virement bancaire</b> — {escape(bank)}")
        lines.append(f"Échéance de paiement : <b>{fdate(invoice.due_date)}</b>.")
        lines.append(
            f"Merci de rappeler la référence <b>{escape(invoice.reference)}</b> lors de votre règlement."
        )
        story += [Spacer(1, 7 * mm), _info_box("Modalités de règlement", lines)]
    if invoice.notes:
        story += [
            Spacer(1, 4 * mm),
            _info_box("Notes", [escape(invoice.notes).replace("\n", "<br/>")]),
        ]

    stamp = None
    if cancelled:
        stamp = ("ANNULÉE", STAMP_RED, "par avoir")
    elif paid:
        stamp = ("ACQUITTÉE", STAMP_GREEN, "réglée intégralement")

    if stamp:  # le tampon se place sous le montant en lettres, à côté des totaux
        words += [Spacer(1, 5 * mm), Stamp(*stamp)]

    footer = settings_store.text_setting("invoice_footer") or _seller_footer(
        invoice.seller_snapshot
    )
    return _render(
        story,
        f"{_seller_footer(invoice.seller_snapshot)} — {footer}",
        f"{'Avoir' if is_credit else 'Facture'} {invoice.reference}",
    )


# ── Reçu ──────────────────────────────────────────────────────────────────────


def receipt_pdf(payment) -> bytes:
    invoice = payment.invoice
    paid_until = sum(
        (
            pm.amount
            for pm in invoice.payments.all()
            if pm.status == pm.Status.CONFIRMED
            and pm.cancelled_at is None
            and (pm.created_at, pm.reference) <= (payment.created_at, payment.reference)
        ),
        Decimal(0),
    )
    credited = sum((-c.total_ttc for c in invoice.credit_notes.all()), Decimal(0))
    remaining = max(invoice.total_ttc - credited - paid_until, Decimal(0))
    meta = [
        ("Date du paiement", fdate(payment.paid_on)),
        ("Facture", invoice.reference),
        ("Mode", payment.get_method_display()),
    ]
    amount = money(payment.amount, invoice.currency)
    story = _header(
        "Reçu de paiement",
        payment.reference,
        meta,
        invoice.seller_snapshot,
        invoice.billing_snapshot,
        ("Montant reçu", amount, f"Reste dû : {money(remaining, invoice.currency)}"),
        "Reçu de",
    )

    rows = [
        ["Montant reçu", f"<b>{escape(amount)}</b>"],
        ["En lettres", f"<i>{escape(amount_to_words(payment.amount, invoice.currency))}</i>"],
        ["Mode de paiement", escape(payment.get_method_display())],
        ["Référence de transaction", escape(payment.transaction_ref or "—")],
        [
            "Facture réglée",
            escape(
                f"{invoice.reference} du {fdate(invoice.issue_date)}"
                f" — {money(invoice.total_ttc, invoice.currency)} TTC"
            ),
        ],
        ["Reste dû après ce paiement", f"<b>{escape(money(remaining, invoice.currency))}</b>"],
        (
            ["Encaissé par", escape(payment.received_by.name)]
            if payment.received_by_id
            else ["Déclaré par", "Le client, depuis son espace client"]
        ),
    ]
    table = Table(
        [[_label(k), Paragraph(v, BODY)] for k, v in rows], colWidths=[58 * mm, CONTENT_W - 58 * mm]
    )
    table.setStyle(
        TableStyle(
            [
                ("LINEABOVE", (0, 0), (-1, 0), 1.0, NAVY),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
                ("TOPPADDING", (0, 0), (-1, -1), 6.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (0, -1), 8),
            ]
        )
    )
    story += [table, Spacer(1, 8 * mm)]

    stamp = None
    if payment.cancelled_at:
        when = fdate(timezone.localtime(payment.cancelled_at).date())
        stamp = ("ANNULÉ", STAMP_RED, f"le {when}")
        story += [p(f"Reçu annulé le {when} : {payment.cancel_reason or ''}", BOLD)]
    else:
        if payment.status == payment.Status.CONFIRMED:
            stamp = ("PAYÉ", STAMP_GREEN, fdate(payment.paid_on))
        else:
            stamp = ("EN ATTENTE", STAMP_GREY, "de validation par la régie")
        story += [
            p("Pour GTV Media Sales — reçu établi électroniquement, valable sans signature.", SMALL)
        ]

    story += [Spacer(1, 4 * mm), Stamp(*stamp)]
    return _render(story, _seller_footer(invoice.seller_snapshot), f"Reçu {payment.reference}")
