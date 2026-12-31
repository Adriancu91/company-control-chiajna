"""Monthly Excel report of the work point: what came in, what was treated, what left, what is left.

One workbook, one sheet per subject, numbers as real numbers (sortable, summable in Excel).
Everything is computed from the records at the moment of download: no stored statistics.
"""

import io
from collections import defaultdict
from datetime import UTC, date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import USE_DB
from app.core.errors import AppError
from app.models import (
    CargoCategory,
    CargoItem,
    Partner,
    PartnerLocation,
    Reception,
    ReceptionLine,
    StockLot,
    Transport,
    Vehicle,
)
from app.models.site import LOT_ON_SITE, TreatmentInput, TreatmentOp, TreatmentOutput
from app.operations.settings import company
from app.rbac.deps import Principal, require

router = APIRouter(tags=["reports"])
HEAD = PatternFill("solid", fgColor="0B1F3A")
TOTAL = PatternFill("solid", fgColor="E2E8F0")
KIND = {"dismantling": "Dezmembrare", "retreatment": "Retratare", "sorting": "Sortare"}
SIATD_FLOW = {"weee": "DEEE", "batteries": "Baterii", "packaging": "Ambalaje", "tyres": "Anvelope"}
TR_STATUS = {
    "draft": "Ciornă",
    "pending_documentation": "Așteaptă documentația",
    "pending_price_approval": "Așteaptă prețul",
    "pending_seal_verification": "Așteaptă sigiliul",
    "pending_departure_approval": "Așteaptă aprobarea plecării",
    "approved_for_departure": "Aprobat de plecare",
    "in_transit": "În drum",
    "arrived": "Ajuns",
    "reception_verification": "Verificare la destinație",
    "completed": "Încheiat",
    "incident_reported": "Incident",
    "cancelled": "Anulat",
}


def _bounds(month: str) -> tuple[date, date, datetime, datetime]:
    try:
        y, m = (int(x) for x in month.split("-"))
        first = date(y, m, 1)
    except ValueError as e:
        raise AppError(422, "validation_error", "Month must be YYYY-MM", field="month") from e
    nxt = date(y + (m == 12), 1 if m == 12 else m + 1, 1)
    tz = ZoneInfo(get_settings().timezone_display)
    start = datetime.combine(first, time(0), tzinfo=tz).astimezone(UTC)
    end = datetime.combine(nxt, time(0), tzinfo=tz).astimezone(UTC)
    return first, nxt, start, end


def _sheet(wb: Workbook, title: str, header: list[str], widths: list[int]) -> Worksheet:
    ws = wb.create_sheet(title)
    ws.append(header)
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
        c = ws.cell(row=1, column=i)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), HEAD
        c.alignment = Alignment(wrap_text=True, vertical="center")
    ws.freeze_panes = "A2"
    return ws


def _total(ws: Worksheet, label: str, cols: list[int]) -> None:
    last = ws.max_row
    row = [label] + [None] * (ws.max_column - 1)
    ws.append(row)
    r = ws.max_row
    for c in cols:
        col = get_column_letter(c)
        ws.cell(row=r, column=c, value=f"=SUM({col}2:{col}{last})")
    for c in range(1, ws.max_column + 1):
        ws.cell(row=r, column=c).font = Font(bold=True)
        ws.cell(row=r, column=c).fill = TOTAL


def _kgfmt(ws: Worksheet, cols: list[int]) -> None:
    for c in cols:
        for row in ws.iter_rows(min_row=2, min_col=c, max_col=c):
            for cell in row:
                cell.number_format = "#,##0.0"


def _ro(x: Decimal) -> str:
    """1300.5 -> "1.300,5" (as written in Romania)."""
    text = f"{float(x):,.1f}".replace(",", " ").replace(".", ",").replace(" ", ".")
    return text[:-2] if text.endswith(",0") else text


def _f(x: Decimal | None) -> float | None:
    return float(x) if x is not None else None


def build(db: Session, month: str) -> bytes:
    first, nxt, start, end = _bounds(month)
    cats = {c.id: c for c in db.execute(select(CargoCategory)).scalars()}
    partners = {p.id: p for p in db.execute(select(Partner)).unique().scalars()}
    wb = Workbook()
    cover = wb.active
    assert cover is not None
    cover.title = "Rezumat"

    # ---- receptions
    recs = list(
        db.execute(
            select(Reception)
            .where(Reception.day >= first, Reception.day < nxt, Reception.status == "finalized")
            .order_by(Reception.day, Reception.code)
        ).scalars()
    )
    lines = defaultdict(list)
    if recs:
        for ln in db.execute(
            select(ReceptionLine).where(ReceptionLine.reception_id.in_([r.id for r in recs]))
        ).scalars():
            lines[ln.reception_id].append(ln)
    # load sheets (trucks loaded here) go with the deliveries, receptions stay receptions
    loads = [r for r in recs if r.direction == "out"]
    recs = [r for r in recs if r.direction == "in"]
    by_sup: dict[tuple[str, str], list[Decimal]] = defaultdict(lambda: [Decimal(0), Decimal(0)])
    # per category: received, into treatment, out of treatment, delivered
    flow: dict = defaultdict(lambda: [Decimal(0), Decimal(0), Decimal(0), Decimal(0)])
    ws = _sheet(
        wb,
        "Recepții",
        [
            "Fișa",
            "Data",
            "Furnizor",
            "Nr. mașină",
            "Șofer",
            "Categorie",
            "Cod deșeu",
            "kg",
            "Bucăți",
        ],
        [14, 11, 28, 12, 20, 22, 11, 12, 9],
    )
    rec_kg = Decimal(0)
    for r in recs:
        sup = partners[r.partner_id].name if r.partner_id in partners else "?"
        for ln in lines[r.id]:
            c = cats.get(ln.category_id)
            ws.append(
                [
                    r.code,
                    r.day,
                    sup,
                    r.vehicle_plate,
                    r.driver_name,
                    c.name_ro if c else "?",
                    c.waste_code if c else None,
                    _f(ln.kg),
                    ln.pieces,
                ]
            )
            by_sup[(sup, c.name_ro if c else "?")][0] += ln.kg
            flow[ln.category_id][0] += ln.kg
            rec_kg += ln.kg
    for row in ws.iter_rows(min_row=2, min_col=2, max_col=2):
        row[0].number_format = "dd.mm.yyyy"
    _total(ws, "TOTAL", [8, 9])
    _kgfmt(ws, [8])

    ws = _sheet(wb, "Pe furnizor", ["Furnizor", "Categorie", "kg"], [30, 24, 14])
    for (sup, cat), (kg, _) in sorted(by_sup.items()):
        ws.append([sup, cat, _f(kg)])
    _total(ws, "TOTAL", [3])
    _kgfmt(ws, [3])

    # ---- treatment
    ops = list(
        db.execute(
            select(TreatmentOp)
            .where(
                TreatmentOp.status == "closed",
                TreatmentOp.closed_at >= start,
                TreatmentOp.closed_at < end,
            )
            .order_by(TreatmentOp.closed_at)
        ).scalars()
    )
    ws = _sheet(
        wb,
        "Tratare",
        [
            "Operațiunea",
            "Închisă",
            "Tip",
            "Intrat kg",
            "Ieșit kg",
            "Randament %",
            "Fracții rezultate",
        ],
        [14, 17, 12, 12, 12, 12, 60],
    )
    tr_in = tr_out = Decimal(0)
    by_frac: dict[str, Decimal] = defaultdict(Decimal)
    for op in ops:
        ins = list(
            db.execute(select(TreatmentInput).where(TreatmentInput.op_id == op.id)).scalars()
        )
        outs = list(
            db.execute(select(TreatmentOutput).where(TreatmentOutput.op_id == op.id)).scalars()
        )
        kin = sum((i.kg for i in ins), Decimal(0))
        for i in ins:
            lot = db.get(StockLot, i.lot_id)
            if lot is not None:
                flow[lot.category_id][1] += i.kg
        for o in outs:
            flow[o.category_id][2] += o.kg
        kout = sum((o.kg for o in outs), Decimal(0))
        tr_in += kin
        tr_out += kout
        parts: dict[str, Decimal] = defaultdict(Decimal)
        for o in outs:
            name = cats[o.category_id].name_ro if o.category_id in cats else "?"
            parts[name] += o.kg
            by_frac[name] += o.kg
        closed = (
            op.closed_at.astimezone(ZoneInfo(get_settings().timezone_display)).replace(tzinfo=None)
            if op.closed_at
            else None
        )
        ws.append(
            [
                op.code,
                closed,
                KIND.get(op.kind, op.kind),
                _f(kin),
                _f(kout),
                round(float(kout / kin * 100), 1) if kin else None,
                "; ".join(f"{k} {_ro(v)} kg" for k, v in sorted(parts.items())),
            ]
        )
    for row in ws.iter_rows(min_row=2, min_col=2, max_col=2):
        row[0].number_format = "dd.mm.yyyy hh:mm"
    _total(ws, "TOTAL", [4, 5])
    _kgfmt(ws, [4, 5])
    ws = _sheet(wb, "Fracții", ["Fracție", "kg", "% din ieșiri"], [30, 14, 12])
    for name, kg in sorted(by_frac.items(), key=lambda x: -x[1]):
        ws.append([name, _f(kg), round(float(kg / tr_out * 100), 1) if tr_out else None])
    _total(ws, "TOTAL", [2])
    _kgfmt(ws, [2])

    # ---- deliveries
    trs = list(
        db.execute(
            select(Transport)
            .where(
                Transport.scheduled_at >= start,
                Transport.scheduled_at < end,
                Transport.direction == "outgoing",
            )
            .order_by(Transport.scheduled_at)
        )
        .unique()
        .scalars()
    )
    ws = _sheet(
        wb,
        "Livrări",
        ["Transport", "Data", "Client", "Destinație", "Țara", "Camion", "kg net", "Stare"],
        [14, 11, 28, 26, 6, 11, 12, 22],
    )
    del_kg = Decimal(0)
    for t in trs:
        items = list(db.execute(select(CargoItem).where(CargoItem.transport_id == t.id)).scalars())
        net = sum((c.net_weight or Decimal(0) for c in items), Decimal(0))
        if t.status != "cancelled":
            for it in items:
                flow[it.category_id][3] += it.net_weight or Decimal(0)
        loc = (
            db.get(PartnerLocation, t.destination_location_id)
            if t.destination_location_id
            else None
        )
        truck = db.get(Vehicle, t.truck_vehicle_id) if t.truck_vehicle_id else None
        p = partners.get(t.partner_id) if t.partner_id else None
        country = (
            (loc.country if loc and loc.country else None) or (p.country if p else None) or "RO"
        )
        if t.status != "cancelled":
            del_kg += net
        ws.append(
            [
                t.code,
                t.scheduled_at.astimezone(ZoneInfo(get_settings().timezone_display)).date(),
                p.name if p else None,
                loc.name if loc else None,
                country,
                truck.registration if truck else None,
                _f(net),
                TR_STATUS.get(t.status, t.status),
            ]
        )
    for r in loads:
        net = sum((ln.kg for ln in lines[r.id]), Decimal(0))
        for ln in lines[r.id]:
            flow[ln.category_id][3] += ln.kg
        del_kg += net
        ws.append(
            [
                r.code,
                r.day,
                partners[r.partner_id].name if r.partner_id in partners else None,
                None,
                None,
                r.vehicle_plate,
                _f(net),
                "Încărcat (fișă de încărcare)",
            ]
        )
    for row in ws.iter_rows(min_row=2, min_col=2, max_col=2):
        row[0].number_format = "dd.mm.yyyy"
    _total(ws, "TOTAL", [7])
    _kgfmt(ws, [7])

    # ---- stock now
    ws = _sheet(
        wb,
        "Stoc acum",
        ["Categorie", "Cod deșeu", "Cod produs", "kg pe amplasament", "Loturi"],
        [26, 11, 12, 16, 8],
    )
    stock: dict = defaultdict(lambda: [Decimal(0), 0])
    for lot in (
        db.execute(select(StockLot).where(StockLot.status.in_(LOT_ON_SITE))).unique().scalars()
    ):
        stock[lot.category_id][0] += lot.kg
        stock[lot.category_id][1] += 1
    stock_kg = Decimal(0)
    for cid, (kg, n) in sorted(
        stock.items(), key=lambda x: cats[x[0]].name_ro if x[0] in cats else ""
    ):
        c = cats.get(cid)
        ws.append(
            [
                c.name_ro if c else "?",
                c.waste_code if c else None,
                c.product_code if c else None,
                _f(kg),
                n,
            ]
        )
        stock_kg += kg
    _total(ws, "TOTAL", [4, 5])
    _kgfmt(ws, [4])

    # ---- waste register: one row per waste code, the base of the monthly waste records
    ws = _sheet(
        wb,
        "Evidența deșeurilor",
        [
            "Cod deșeu",
            "Categorii",
            "Primit kg",
            "Intrat la tratare kg",
            "Rezultat din tratare kg",
            "Livrat kg",
            "Stoc acum kg",
        ],
        [11, 40, 13, 13, 13, 13, 13],
    )
    by_code: dict = defaultdict(lambda: [set(), *[Decimal(0)] * 5])
    for cid in set(flow) | set(stock):
        c = cats.get(cid)
        row = by_code[(c.waste_code if c else None) or "fără cod"]
        row[0].add(c.name_ro if c else "?")
        for k in range(4):
            row[k + 1] += flow[cid][k] if cid in flow else Decimal(0)
        row[5] += stock[cid][0] if cid in stock else Decimal(0)
    for code, row in sorted(by_code.items()):
        ws.append([code, ", ".join(sorted(row[0])), *[_f(x) for x in row[1:]]])
    _total(ws, "TOTAL", [3, 4, 5, 6, 7])
    _kgfmt(ws, [3, 4, 5, 6, 7])
    # SIATD: receptions of the month still not confirmed
    from app.operations.siatd import siatd_info

    ws = _sheet(
        wb,
        "SIATD",
        ["Fișa", "Data", "Furnizor", "Flux", "Termen", "Cod SIATD", "Confirmat"],
        [14, 11, 28, 10, 11, 18, 17],
    )
    today = datetime.now(ZoneInfo(get_settings().timezone_display)).date()
    for r in recs:
        info = siatd_info(db, r, today)
        if info is None:
            continue
        ws.append(
            [
                r.code,
                r.day,
                partners[r.partner_id].name if r.partner_id in partners else "?",
                SIATD_FLOW.get(info.flow, info.flow),
                info.due,
                info.code,
                info.confirmed_at.astimezone(ZoneInfo(get_settings().timezone_display)).replace(
                    tzinfo=None
                )
                if info.confirmed_at
                else "NECONFIRMAT",
            ]
        )
    for col in (2, 5):
        for row in ws.iter_rows(min_row=2, min_col=col, max_col=col):
            row[0].number_format = "dd.mm.yyyy"

    # ---- cover
    co = company(db)
    cover.column_dimensions["A"].width = 34
    cover.column_dimensions["B"].width = 22
    cover.append([co.name or "Company Control Chiajna"])
    cover["A1"].font = Font(bold=True, size=14)
    cover.append([co.site_name or "Punct de lucru"])
    cover.append([f"Raport lunar {first.strftime('%m.%Y')}"])
    cover["A3"].font = Font(bold=True, size=12)
    now = datetime.now(ZoneInfo(get_settings().timezone_display)).strftime("%d.%m.%Y %H:%M")
    cover.append([f"Generat {now}, din înregistrările aplicației"])
    cover.append([])
    for label, value in [
        ("Recepții finalizate", len(recs)),
        ("kg recepționate", _f(rec_kg)),
        ("Operațiuni de tratare închise", len(ops)),
        ("kg intrate la tratare", _f(tr_in)),
        ("kg fracții rezultate", _f(tr_out)),
        ("Randament tratare %", round(float(tr_out / tr_in * 100), 1) if tr_in else None),
        (
            "Livrări (transporturi fără anulate + TIR-uri încărcate)",
            sum(1 for t in trs if t.status != "cancelled") + len(loads),
        ),
        ("kg livrate", _f(del_kg)),
        ("kg pe amplasament acum", _f(stock_kg)),
    ]:
        cover.append([label, value])
        if isinstance(value, float):
            cover.cell(row=cover.max_row, column=2).number_format = "#,##0.0"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@router.get("/reports/monthly.xlsx")
def monthly_xlsx(
    month: str = Query(pattern=r"^\d{4}-\d{2}$"),
    p: Principal = Depends(require("site.read")),
    db: Session = USE_DB,
):
    data = build(db, month)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="raport-{month}.xlsx"'},
    )
