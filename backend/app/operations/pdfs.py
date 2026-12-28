"""Downloadable PDF documents for the site: reception sheet, treatment report (proces-verbal),
day close report and the QR label of a lot.

Generated on the server so that they work the same on every phone (an installed iPhone app
cannot print a page). Each endpoint reuses the JSON endpoint of the same document, so it has
exactly the same access rules. The documents are in Romanian, like the paper forms on site.
"""

from __future__ import annotations

import io
import os
import unicodedata
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import segno
from fastapi import APIRouter, Depends
from fastapi.responses import Response
from fpdf import FPDF
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import USE_DB
from app.operations import receptions, site, stock, treatment
from app.operations.site_schemas import CategoryRef
from app.rbac.deps import Principal, require

router = APIRouter(tags=["documents"])

KIND = {"dismantling": "Dezmembrare", "retreatment": "Retratare", "sorting": "Sortare"}
DED = {
    "wood": "Lemn",
    "pallets": "Paleți",
    "packaging": "Ambalaje",
    "foil": "Folie",
    "cardboard": "Carton",
    "plastic": "Plastic ambalaj",
    "water": "Apă / umiditate",
    "other": "Altele",
}
CT = {
    "bigbag": "Big-bag",
    "pallet": "Palet",
    "skip": "Skip",
    "box": "Cutie",
    "container": "Container",
    "ibc": "IBC",
}
TZ = ZoneInfo("Europe/Bucharest")


def kg(v: Decimal | str | int | None) -> str:
    if v is None or v == "":
        return "—"
    s = f"{Decimal(v):,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    if s.endswith(",00"):
        s = s[:-3]
    return f"{s} kg"


def when(dt: datetime | None) -> str:
    return dt.astimezone(TZ).strftime("%d.%m.%Y %H:%M") if dt else "—"


def day_text(d: date) -> str:
    return d.strftime("%d.%m.%Y")


def cat_text(c: CategoryRef) -> str:
    extra = " · ".join(x for x in (c.waste_code, c.product_code) if x)
    return f"{c.name} ({extra})" if extra else c.name


class Doc(FPDF):
    """A4 page with the company header and page numbers. Uses DejaVu (all Romanian letters);
    without the font files it falls back to the built-in font with letters simplified."""

    def __init__(self, title: str, code: str, header_text: str | None = None) -> None:
        super().__init__(format="A4")
        self.doc_title, self.doc_code = title, code
        self.header_text = header_text or "COMPANY CONTROL CHIAJNA · punct de lucru Chiajna"
        self.set_margins(15, 15, 15)
        self.set_auto_page_break(True, 18)
        font_dir = get_settings().pdf_font_dir
        regular = os.path.join(font_dir, "DejaVuSans.ttf")
        bold = os.path.join(font_dir, "DejaVuSans-Bold.ttf")
        if os.path.exists(regular) and os.path.exists(bold):
            self.add_font("doc", "", regular)
            self.add_font("doc", "B", bold)
            self._fam, self._uni = "doc", True
        else:
            self._fam, self._uni = "helvetica", False
        self.set_title(f"{title} {code}")
        self.set_creator("Company Control Chiajna")
        self.add_page()

    def t(self, s: Any) -> str:
        s = "" if s is None else str(s)
        if self._uni:
            return s
        s = s.replace("—", "-").replace("→", "->").replace("·", "-")
        return unicodedata.normalize("NFKD", s).encode("latin-1", "ignore").decode("latin-1")

    def font(self, size: float, bold: bool = False) -> None:
        self.set_font(self._fam, "B" if bold else "", size)

    def header(self) -> None:
        self.font(8)
        self.set_text_color(90)
        self.cell(0, 4, self.t(self.header_text), new_x="LMARGIN")
        self.cell(0, 4, self.t(self.doc_code), align="R", new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(180)
        self.line(15, self.get_y() + 1, 195, self.get_y() + 1)
        self.ln(4)
        self.set_text_color(0)

    def footer(self) -> None:
        self.set_y(-12)
        self.font(7)
        self.set_text_color(120)
        self.cell(
            0,
            5,
            self.t(f"Generat {when(datetime.now(TZ))} · pagina {self.page_no()}/{{nb}}"),
            align="C",
        )
        self.set_text_color(0)

    def title_block(self, subtitle: str | None = None) -> None:
        self.font(15, True)
        self.cell(0, 8, self.t(self.doc_title), new_x="LMARGIN", new_y="NEXT")
        self.font(11)
        self.cell(
            0,
            6,
            self.t(f"Nr. {self.doc_code}" + (f" · {subtitle}" if subtitle else "")),
            new_x="LMARGIN",
            new_y="NEXT",
        )
        self.ln(3)

    def kv(self, rows: list[tuple[str, Any]]) -> None:
        for k, v in rows:
            self.font(9)
            self.set_text_color(90)
            self.cell(48, 6, self.t(k))
            self.set_text_color(0)
            self.font(10, True)
            self.multi_cell(
                0, 6, self.t(v if v not in (None, "") else "—"), new_x="LMARGIN", new_y="NEXT"
            )
        self.ln(2)

    def section(self, text: str) -> None:
        self.ln(2)
        self.font(11, True)
        self.cell(0, 7, self.t(text), new_x="LMARGIN", new_y="NEXT")

    def grid(
        self,
        head: list[str],
        rows: list[list[Any]],
        widths: list[int],
        right: set[int] | None = None,
    ) -> None:
        right = right or set()
        aligns = tuple("RIGHT" if i in right else "LEFT" for i in range(len(widths)))
        self.font(9)
        with super().table(
            col_widths=tuple(widths),
            text_align=aligns,
            line_height=6,
            borders_layout="HORIZONTAL_LINES",
            width=sum(widths),
            align="LEFT",
        ) as tbl:
            r = tbl.row()
            for h in head:
                r.cell(self.t(h))
            for row in rows:
                r = tbl.row()
                for c in row:
                    r.cell(self.t(c))
        self.ln(2)

    def note(self, text: str | None, label: str) -> None:
        if text:
            self.font(9, True)
            self.cell(0, 6, self.t(label), new_x="LMARGIN", new_y="NEXT")
            self.font(9)
            self.multi_cell(0, 5, self.t(text), new_x="LMARGIN", new_y="NEXT")
            self.ln(1)

    def signatures(self, names: list[tuple[str, str | None]]) -> None:
        self.ln(8)
        if self.get_y() > 250:
            self.add_page()
        w = 180 / len(names)
        y = self.get_y()
        for i, (role, who) in enumerate(names):
            self.set_xy(15 + i * w, y)
            self.font(9, True)
            self.cell(w - 6, 5, self.t(role), new_x="LEFT", new_y="NEXT")
            self.font(9)
            self.cell(w - 6, 5, self.t(who or ""), new_x="LEFT", new_y="NEXT")
            self.ln(10)
            self.set_x(15 + i * w)
            self.cell(w - 6, 5, self.t("Semnătura: ____________"))

    def output_response(self, filename: str) -> Response:
        self.alias_nb_pages()
        data = bytes(self.output())
        return Response(
            content=data,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )


def _draft_mark(pdf: Doc, status: str, final: str) -> None:
    if status != final:
        pdf.font(10, True)
        pdf.set_text_color(180, 30, 30)
        pdf.cell(
            0,
            6,
            pdf.t("DOCUMENT NEFINALIZAT – nu are valoare de document final"),
            new_x="LMARGIN",
            new_y="NEXT",
        )
        pdf.set_text_color(0)
        pdf.ln(1)


# ---------------------------------------------------------------- reception sheet


@router.get("/receptions/{reception_id}/pdf")
def reception_pdf(
    reception_id: uuid.UUID, p: Principal = Depends(receptions._reader), db: Session = USE_DB
) -> Response:
    r = receptions.get_reception(reception_id, p, db)
    out = r.direction == "out"
    pdf = Doc("Fișă de încărcare (livrare)" if out else "Fișă de recepție", r.code)
    pdf.title_block(day_text(r.day))
    _draft_mark(pdf, r.status, "finalized")
    pdf.kv(
        [
            ("Client" if out else "Furnizor", r.partner.name),
            ("Transportator", r.carrier.name if r.carrier else None),
            ("Vehicul", r.vehicle_plate),
            ("Șofer", r.driver_name),
            ("Bon de cântar", r.ticket_number),
            ("Transport", r.transport.name if r.transport else None),
        ]
    )
    pdf.section("Cântărire")
    rows = [
        ["Brut", kg(r.gross_kg)],
        ["Tară", kg(r.tare_kg)],
        ["Net camion", kg(r.check.truck_net_kg)],
    ]
    rows += [[f"Deducere: {DED.get(d.kind, d.kind)}", "− " + kg(d.kg)] for d in r.deductions]
    rows += [["Total pe linii", kg(r.check.lines_kg)]]
    if r.check.diff_kg is not None:
        rows += [["Diferență (limită " + kg(r.check.limit_kg) + ")", kg(r.check.diff_kg)]]
    pdf.grid(["", "kg"], rows, [120, 60], right={1})
    pdf.section("Lista încărcată" if out else "Linii recepționate")
    pdf.grid(
        ["Nr.", "Categorie", "Recipient", "Zonă", "Lot", "Cantitate"],
        [
            [
                ln.line_no,
                cat_text(ln.category),
                CT.get(ln.container_type or "", "vrac"),
                ln.zone.name if ln.zone else "—",
                ln.lot.name if ln.lot else "—",
                kg(ln.kg)
                + (f" / {ln.pieces} buc" if ln.pieces else "")
                + (f" (din care {kg(ln.short_kg)} peste stoc)" if ln.short_kg else ""),
            ]
            for ln in r.lines
        ],
        [10, 62, 22, 28, 30, 28],
        right={5},
    )
    pdf.note(r.diff_explanation, "Explicația diferenței")
    pdf.note(r.notes, "Observații")
    pdf.kv(
        [
            ("Întocmit", f"{r.created_by.name}, {when(r.created_at)}"),
            (
                "Finalizat",
                f"{r.finalized_by.name}, {when(r.finalized_at)}" if r.finalized_by else None,
            ),
        ]
    )
    pdf.signatures(
        [
            (
                "Încărcat de" if out else "Recepționer",
                r.finalized_by.name if r.finalized_by else r.created_by.name,
            ),
            ("Șofer / preluat" if out else "Șofer / predător", r.driver_name),
        ]
    )
    return pdf.output_response(f"{r.code}.pdf")


# ---------------------------------------------------------------- treatment report


@router.get("/treatment-ops/{op_id}/pdf")
def treatment_pdf(
    op_id: uuid.UUID, p: Principal = Depends(treatment._reader), db: Session = USE_DB
) -> Response:
    op = treatment.get_op(op_id, p, db)
    pdf = Doc("Proces-verbal de tratare", op.code)
    pdf.title_block(f"{KIND.get(op.kind, op.kind)} · {day_text(op.day)}")
    _draft_mark(pdf, op.status, "closed")
    pdf.kv([("Zonă", op.zone.name), ("Pornită", f"{op.created_by.name}, {when(op.created_at)}")])
    pdf.section("Intrări (ce s-a tratat)")
    pdf.grid(
        ["Lot", "Din lotul", "Categorie", "Cantitate"],
        [
            [
                i.lot.name,
                i.source_lot.name,
                cat_text(i.category),
                kg(i.kg) + (f" / {i.pieces} buc" if i.pieces else ""),
            ]
            for i in op.inputs
        ],
        [34, 34, 80, 32],
        right={3},
    )
    pdf.section("Ieșiri (fracții rezultate)")
    pdf.grid(
        ["Fracție", "Zonă", "Lot", "Cantitate", "%"],
        [
            [
                cat_text(o.category),
                o.zone.name,
                o.lot.name if o.lot else "—",
                kg(o.kg),
                f"{o.pct}%".replace(".", ","),
            ]
            for o in op.outputs
        ],
        [72, 34, 30, 28, 16],
        right={3, 4},
    )
    b = op.balance
    pdf.grid(
        ["Bilanț", "kg"],
        [["Intrat", kg(b.in_kg)], ["Ieșit", kg(b.out_kg)], ["Rest", kg(b.rest_kg)]],
        [120, 60],
        right={1},
    )
    pdf.note(op.notes, "Observații")
    pdf.note(op.cancel_reason, "Motivul anulării")
    pdf.kv([("Închisă", f"{op.closed_by.name}, {when(op.closed_at)}" if op.closed_by else None)])
    pdf.signatures(
        [
            ("Operator", op.created_by.name),
            ("Responsabil", op.closed_by.name if op.closed_by else None),
        ]
    )
    return pdf.output_response(f"{op.code}.pdf")


# ---------------------------------------------------------------- day close


@router.get("/site/day/{day}/pdf")
def day_pdf(
    day: date, p: Principal = Depends(require("site.read")), db: Session = USE_DB
) -> Response:
    s = site.day_status(db, day)
    sm = s.summary
    pdf = Doc("Raportul zilei", day.isoformat())
    pdf.title_block(day_text(day))
    if not s.closed:
        pdf.font(10, True)
        pdf.set_text_color(180, 30, 30)
        pdf.cell(
            0,
            6,
            pdf.t("ZIUA NU ESTE ÎNCHISĂ – cifrele se pot încă schimba"),
            new_x="LMARGIN",
            new_y="NEXT",
        )
        pdf.set_text_color(0)
    pdf.grid(
        ["", ""],
        [
            ["Recepții finalizate", sm.get("receptions", 0)],
            ["Cantitate recepționată", kg(sm.get("received_kg"))],
            ["Operații de tratare închise", sm.get("treatment_ops", 0)],
            ["Cantitate tratată", kg(sm.get("treated_kg"))],
            ["Stoc pe amplasament", kg(sm.get("stock_kg"))],
            ["Intrări pe poartă", sm.get("visits", 0)],
            ["Incidente", sm.get("incidents", 0)],
        ],
        [120, 60],
        right={1},
    )
    fr = sm.get("fractions") or {}
    if fr:
        pdf.section("Fracții rezultate din tratare")
        pdf.grid(["Fracție", "kg"], [[k, kg(v)] for k, v in fr.items()], [120, 60], right={1})
    zones = sm.get("stock_by_zone") or {}
    if zones:
        pdf.section("Stoc pe zone")
        pdf.grid(["Zonă", "kg"], [[k, kg(v)] for k, v in zones.items()], [120, 60], right={1})
    pdf.note(s.notes, "Observații")
    if s.closed:
        pdf.kv([("Închisă", f"{s.closed_by.name if s.closed_by else ''}, {when(s.closed_at)}")])
    pdf.signatures([("Șef punct de lucru", s.closed_by.name if s.closed_by else None)])
    return pdf.output_response(f"ziua-{day.isoformat()}.pdf")


# ---------------------------------------------------------------- lot label


@router.get("/stock/lots/{lot_id}/label.pdf")
def lot_label_pdf(
    lot_id: uuid.UUID, p: Principal = Depends(stock._reader), db: Session = USE_DB
) -> Response:
    lot = stock.get_lot(lot_id, p, db)
    code = lot.container.name if lot.container else lot.code
    pdf = Doc("Etichetă", code)
    qr = io.BytesIO()
    segno.make(code, error="m").save(qr, kind="png", scale=10, border=2)
    qr.seek(0)
    pdf.image(qr, x=15, y=pdf.get_y(), w=70, h=70)
    pdf.set_xy(92, pdf.get_y() + 4)
    pdf.font(22, True)
    pdf.multi_cell(103, 10, pdf.t(code), new_x="LEFT", new_y="NEXT")
    pdf.font(14, True)
    pdf.multi_cell(103, 8, pdf.t(lot.category.name), new_x="LEFT", new_y="NEXT")
    pdf.font(11)
    extra = " · ".join(x for x in (lot.category.waste_code, lot.category.product_code) if x)
    if extra:
        pdf.multi_cell(103, 6, pdf.t(extra), new_x="LEFT", new_y="NEXT")
    pdf.multi_cell(103, 6, pdf.t(f"{kg(lot.kg)} · {lot.zone.name}"), new_x="LEFT", new_y="NEXT")
    if lot.container:
        pdf.multi_cell(103, 6, pdf.t(f"Lot {lot.code}"), new_x="LEFT", new_y="NEXT")
    pdf.multi_cell(103, 6, pdf.t(f"Creat {when(lot.created_at)}"), new_x="LEFT", new_y="NEXT")
    return pdf.output_response(f"eticheta-{code}.pdf")
