"""Tableaux <-> fichiers : export Excel / PDF et lecture d'un classeur Excel importé."""

import re
import unicodedata
import zipfile
from io import BytesIO
from xml.sax.saxutils import escape

from django.utils import timezone
from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core.errors import AppError

MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_UNZIPPED_BYTES = 30 * 1024 * 1024
MAX_IMPORT_ROWS = 2000
BLUE = "0055B8"


def ascii_text(value) -> str:
    return unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode()


def _clean(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Oui" if value else "Non"
    if isinstance(value, (int, float)):
        return value
    return ILLEGAL_CHARACTERS_RE.sub("", str(value))


def to_xlsx(title: str, columns: list[str], rows: list[list]) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = re.sub(r"[\[\]:*?/\\]", " ", title)[:31] or "Export"
    for r, row in enumerate([columns, *rows], start=1):
        for c, value in enumerate(row, start=1):
            cell = sheet.cell(row=r, column=c, value=_clean(value))
            if isinstance(cell.value, str):
                cell.data_type = "s"  # jamais interprété comme une formule (injection Excel)
            elif isinstance(cell.value, (int, float)):
                cell.number_format = "#,##0" if float(cell.value).is_integer() else "#,##0.00"
    for c, name in enumerate(columns, start=1):
        header = sheet.cell(row=1, column=c)
        header.font = Font(bold=True, color="FFFFFF")
        header.fill = PatternFill("solid", fgColor=BLUE)
        header.alignment = Alignment(vertical="center", wrap_text=True)
        longest = max([len(str(name))] + [len(str(_clean(row[c - 1]))) for row in rows])
        sheet.column_dimensions[get_column_letter(c)].width = min(max(longest + 3, 10), 50)
    sheet.freeze_panes = "A2"
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def _pdf_text(value) -> str:
    value = _clean(value)
    if isinstance(value, (int, float)):
        value = f"{value:,.0f}" if float(value).is_integer() else f"{value:,.2f}"
        value = value.replace(",", " ").replace(".", ",")
    # les polices PDF standard n'ont pas l'espace fine ni certains signes
    return escape(str(value).replace(" ", " ").replace("≤", "<=").replace("→", "->"))


def to_pdf(title: str, columns: list[str], rows: list[list]) -> bytes:
    page = landscape(A4)
    margin = 10 * mm
    width = page[0] - 2 * margin
    size = 8.5 if len(columns) <= 8 else 7 if len(columns) <= 12 else 5.5
    base = getSampleStyleSheet()["Normal"]
    body = ParagraphStyle(
        "cell", parent=base, fontName="Helvetica", fontSize=size, leading=size * 1.25
    )
    head = ParagraphStyle("head", parent=body, fontName="Helvetica-Bold", textColor=colors.white)
    big = ParagraphStyle(
        "big",
        parent=base,
        fontName="Helvetica-Bold",
        fontSize=14,
        textColor=colors.HexColor("#" + BLUE),
    )
    weights = [
        min(max([len(str(name))] + [len(str(_clean(row[i]))) for row in rows[:300]]), 34) + 4
        for i, name in enumerate(columns)
    ]
    widths = [width * w / sum(weights) for w in weights]
    data = [[Paragraph(_pdf_text(c), head) for c in columns]]
    data += [[Paragraph(_pdf_text(v), body) for v in row] for row in rows]
    table = Table(data, colWidths=widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#" + BLUE)),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    when = timezone.localtime().strftime("%d/%m/%Y à %H:%M")
    out = BytesIO()
    SimpleDocTemplate(
        out,
        pagesize=page,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
        title=title,
    ).build(
        [
            Paragraph(escape(title), big),
            Spacer(1, 2 * mm),
            Paragraph(f"GTV Media Sales — {len(rows)} ligne(s) — édité le {when}", body),
            Spacer(1, 4 * mm),
            table,
        ]
    )
    return out.getvalue()


def normalize(header) -> str:
    return re.sub(r"[^a-z0-9]", "", ascii_text(header).lower())


def _cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # un code postal ou un téléphone saisi comme nombre
    return str(value).strip()


def read_xlsx(upload, aliases: dict[str, tuple[str, ...]]) -> list[tuple[int, dict[str, str]]]:
    """Première feuille : ligne 1 = en-têtes. Retourne ``[(numéro de ligne, {champ: texte})]`` ;
    les colonnes inconnues et les cellules vides sont ignorées."""
    if upload is None:
        raise AppError(400, "FILE_MISSING", "Choisissez un fichier Excel (.xlsx).")
    if upload.size > MAX_FILE_BYTES:
        raise AppError(413, "FILE_TOO_LARGE", "Fichier trop volumineux (2 Mo maximum).")
    try:
        data = BytesIO(upload.read())
        with zipfile.ZipFile(data) as archive:  # refuse une archive qui gonfle démesurément
            if sum(info.file_size for info in archive.infolist()) > MAX_UNZIPPED_BYTES:
                raise ValueError("archive trop volumineuse")
        data.seek(0)
        book = load_workbook(data, read_only=True, data_only=True)
        rows = book.worksheets[0].iter_rows(values_only=True)
        header = next(rows, None) or ()
        known = {
            normalize(alias): field for field, names in aliases.items() for alias in (field, *names)
        }
        columns = {i: known[normalize(h)] for i, h in enumerate(header) if normalize(h) in known}
        if not columns:
            expected = ", ".join(names[0] for names in aliases.values())
            raise AppError(
                400, "NO_KNOWN_COLUMN", f"Aucune colonne reconnue. En-têtes attendus : {expected}."
            )
        out = []
        for number, row in enumerate(rows, start=2):
            item = {
                field: _cell_text(row[i])
                for i, field in columns.items()
                if i < len(row) and _cell_text(row[i])
            }
            if not item:
                continue
            out.append((number, item))
            if len(out) > MAX_IMPORT_ROWS:
                raise AppError(
                    400, "TOO_MANY_ROWS", f"Au maximum {MAX_IMPORT_ROWS} lignes par fichier."
                )
    except AppError:
        raise
    except Exception as exc:  # fichier illisible, .xls ancien, archive corrompue…
        raise AppError(
            400, "INVALID_FILE", "Fichier illisible : enregistrez-le au format Excel (.xlsx)."
        ) from exc
    if not out:
        raise AppError(400, "EMPTY_FILE", "Le fichier ne contient aucune ligne de données.")
    return out
