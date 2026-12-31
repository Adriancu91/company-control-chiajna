"""PDF layouts of the delivery documents, drawn from the frozen data of each issue.

Empty details stay as blank lines to be filled in by hand, so a document can still be printed
while a detail (for example a permit number) is being completed in the admin pages.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from app.operations.pdfs import CT, Doc, kg

COUNTRY = {
    "RO": "România",
    "BG": "Bulgaria",
    "HU": "Ungaria",
    "DE": "Germania",
    "AT": "Austria",
    "IT": "Italia",
    "PL": "Polonia",
    "SK": "Slovacia",
    "CZ": "Cehia",
    "SI": "Slovenia",
    "NL": "Țările de Jos",
    "BE": "Belgia",
    "FR": "Franța",
    "ES": "Spania",
    "GR": "Grecia",
    "TR": "Turcia",
    "RS": "Serbia",
    "MD": "Republica Moldova",
}
BLANK = "...................."


def _d(iso: str | None) -> str:
    if not iso:
        return BLANK
    return date.fromisoformat(iso[:10]).strftime("%d.%m.%Y")


def _t(kg_text: str | None) -> str:
    """Kilograms as tonnes, the unit of waste forms."""
    if not kg_text:
        return BLANK
    t = Decimal(kg_text) / 1000
    return f"{t:.3f}".replace(".", ",") + " t"


def _v(x: Any) -> str:
    return BLANK if x in (None, "") else str(x)


def _party_lines(p: dict | None, *, permit: bool = False) -> list[str]:
    if not p:
        return [BLANK]
    out = [_v(p.get("name"))]
    ids = " · ".join(x for x in (p.get("tax_id") and f"CUI {p['tax_id']}", p.get("reg_com")) if x)
    out.append(ids or f"CUI {BLANK}")
    addr = p.get("address")
    country = p.get("country")
    if country and country != "RO":
        addr = f"{addr or BLANK}, {COUNTRY.get(country, country)}"
    out.append(_v(addr))
    if permit:
        out.append(f"Autorizație de mediu: {_v(p.get('env_permit'))}")
    return out


def _company(d: dict) -> dict:
    c = d["company"]
    return {
        "name": c.get("name"),
        "tax_id": c.get("tax_id"),
        "reg_com": c.get("reg_com"),
        "address": c.get("address"),
        "country": c.get("country") or "RO",
        "env_permit": c.get("env_permit"),
    }


class Pack(Doc):
    """Several documents in one file, each starting on a new page with its own header."""

    def __init__(self, title: str, code: str, header_text: str | None = None) -> None:
        super().__init__(title, code, header_text)

    def next_doc(self, title: str, code: str) -> None:
        self.doc_title, self.doc_code = title, code
        self.add_page()

    def box(
        self, x: float, y: float, w: float, h: float, label: str, lines: list[str], size: float = 9
    ) -> None:
        self.set_draw_color(120)
        self.rect(x, y, w, h)
        self.set_xy(x + 1.5, y + 1)
        self.font(6.5)
        self.set_text_color(90)
        self.multi_cell(w - 3, 3, self.t(label), new_x="LEFT", new_y="NEXT")
        self.set_text_color(0)
        self.font(size)
        for ln in lines:
            if self.get_y() > y + h - 4:
                break
            self.set_x(x + 1.5)
            self.multi_cell(w - 3, 4.2, self.t(ln), new_x="LEFT", new_y="NEXT")

    def heading(self, title: str, number: str, version: int, day: str | None) -> None:
        self.font(14, True)
        self.multi_cell(0, 7, self.t(title), new_x="LMARGIN", new_y="NEXT")
        self.font(10)
        extra = f" · reemis (v{version})" if version > 1 else ""
        self.cell(
            0, 6, self.t(f"Nr. {number} · data {_d(day)}{extra}"), new_x="LMARGIN", new_y="NEXT"
        )
        self.ln(2)


# ---------------------------------------------------------------- aviz de însoțire


def aviz(pdf: Pack, n: str, v: int, d: dict) -> None:
    pdf.heading("Aviz de însoțire a mărfii", n, v, d["date"])
    y = pdf.get_y()
    pdf.box(15, y, 88, 30, "Furnizor", _party_lines(_company(d)))
    pdf.box(107, y, 88, 30, "Cumpărător / primitor", _party_lines(d["consignee"]))
    pdf.set_y(y + 32)
    dest = d.get("destination") or {}
    pdf.kv(
        [
            ("Punct de încărcare", _v(d["company"].get("site_address"))),
            ("Destinație", _v(dest.get("address") or dest.get("name"))),
            ("Transport", d["transport"]),
        ]
    )
    rows = [
        [
            ln["no"],
            ln["name"] + (f" – {ln['description']}" if ln.get("description") else ""),
            ln.get("product_code") or ln.get("waste_code") or "",
            "kg",
            kg(ln["net_kg"]).replace(" kg", "") if ln["net_kg"] else BLANK,
        ]
        for ln in d["lines"]
    ]
    rows.append(["", "TOTAL", "", "kg", kg(d["total_net_kg"]).replace(" kg", "")])
    pdf.grid(
        ["Nr.", "Denumirea produselor", "Cod", "U.M.", "Cantitate"],
        rows,
        [10, 100, 30, 12, 28],
        right={4},
    )
    pdf.section("Date privind expediția")
    pdf.kv(
        [
            ("Numele delegatului", _v(d.get("driver"))),
            ("Act de identitate", "seria ....... nr. ............... eliberat de ................"),
            (
                "Mijloc de transport",
                " / ".join(x for x in (d.get("truck"), d.get("trailer")) if x) or BLANK,
            ),
            ("Sigiliu", _v(d.get("seal"))),
            ("Data și ora expedierii", f"{_d(d['date'])}, ora ........"),
        ]
    )
    pdf.signatures(
        [
            ("Expeditor", d["company"].get("contact_person")),
            ("Delegat", d.get("driver")),
            ("Primitor", None),
        ]
    )


# ---------------------------------------------------------------- Anexa 3


def anexa3(pdf: Pack, n: str, v: int, d: dict) -> None:
    pdf.heading("Formular de încărcare-descărcare deșeuri nepericuloase (Anexa 3)", n, v, d["date"])
    co = _company(d)
    car = d.get("carrier") or {}
    y = pdf.get_y()
    pdf.box(
        15,
        y,
        88,
        36,
        "1. Expeditor (deținătorul deșeurilor) – punct de lucru: "
        + _v(d["company"].get("site_address")),
        _party_lines(co, permit=True),
    )
    pdf.box(
        107,
        y,
        88,
        36,
        "2. Transportator",
        _party_lines(car)
        + [
            f"Nr. auto: {_v(d.get('truck'))}" + (f" / {d['trailer']}" if d.get("trailer") else ""),
            f"Șofer: {_v(d.get('driver'))}",
        ],
    )
    pdf.set_y(y + 38)
    y = pdf.get_y()
    dest = d.get("destination") or {}
    cons = dict(d["consignee"] or {})
    pdf.box(
        15,
        y,
        180,
        30,
        "3. Destinatar (operatorul economic care preia deșeurile)",
        _party_lines(cons, permit=True)
        + [
            f"Punct de lucru / descărcare: {_v(dest.get('address') or dest.get('name'))}  ·  Operațiune de valorificare: {_v(d.get('recovery_operation'))}"
        ],
    )
    pdf.set_y(y + 32)
    pdf.section("4. Deșeuri transportate")
    packing = sorted(
        {CT.get(x.get("container_type") or "", "vrac") for x in d.get("lots", [])}
    ) or ["vrac"]
    rows = [
        [ln["name"], _v(ln.get("waste_code")), _t(ln["net_kg"]), "solidă", ", ".join(packing)]
        for ln in d["lines"]
    ]
    rows.append(["TOTAL", "", _t(d["total_net_kg"]), "", ""])
    pdf.grid(
        ["Denumire deșeu", "Cod deșeu", "Cantitate", "Stare fizică", "Ambalare"],
        rows,
        [70, 28, 30, 22, 30],
        right={2},
    )
    pdf.kv(
        [
            ("Data încărcării", _d(d["date"])),
            ("Data descărcării", BLANK),
            ("Cantitate recepționată la destinație", BLANK + " t"),
            ("Sigiliu", _v(d.get("seal"))),
        ]
    )
    pdf.signatures(
        [
            ("Expeditor", d["company"].get("contact_person")),
            ("Transportator", d.get("driver")),
            ("Destinatar", None),
        ]
    )


# ---------------------------------------------------------------- CMR


def cmr(pdf: Pack, n: str, v: int, d: dict) -> None:
    pdf.heading(
        "CMR – Scrisoare de trăsură internațională / Lettre de voiture internationale",
        n,
        v,
        d["date"],
    )
    co = _company(d)
    cons = d["consignee"]
    dest = d.get("destination") or {}
    car = d.get("carrier") or {}
    x1, x2, w = 15.0, 105.0, 90.0
    y = pdf.get_y()
    pdf.box(x1, y, w, 26, "1. Expeditor (nume, adresă, țară) / Sender", _party_lines(co))
    pdf.box(x2, y, w, 26, "16. Transportator (nume, adresă, țară) / Carrier", _party_lines(car))
    y += 26
    pdf.box(x1, y, w, 26, "2. Destinatar (nume, adresă, țară) / Consignee", _party_lines(cons))
    pdf.box(x2, y, w, 26, "17. Transportatori succesivi / Successive carriers", [""])
    y += 26
    dcountry = COUNTRY.get(d["destination_country"], d["destination_country"])
    pdf.box(
        x1,
        y,
        w,
        16,
        "3. Locul de livrare a mărfii / Place of delivery",
        [f"{_v(dest.get('address') or dest.get('name'))}, {dcountry}"],
    )
    pdf.box(
        x2,
        y,
        w,
        32,
        "18. Rezerve și observații ale transportatorului / Carrier's reservations",
        [""],
    )
    y += 16
    pdf.box(
        x1,
        y,
        w,
        16,
        "4. Locul și data încărcării / Place and date of taking over",
        [f"{_v(d['company'].get('site_address'))}, România, {_d(d['date'])}"],
    )
    y += 16
    pdf.box(
        x1,
        y,
        w,
        14,
        "5. Documente anexate / Documents attached",
        [
            "Anexa 3 / Anexa VII, listă de încărcare"
            if (d.get("destination_country") or "RO") != "RO"
            else "Aviz de însoțire / Anexa 3, listă de încărcare"
        ],
    )
    pdf.box(
        x2,
        y,
        w,
        14,
        "19. Convenții speciale / Special agreements",
        [f"Sigiliu: {_v(d.get('seal'))}"],
    )
    y += 16
    pdf.set_y(y)
    pdf.font(6.5)
    pdf.cell(
        0,
        4,
        pdf.t(
            "6. Mărci și numere · 7. Număr de colete · 8. Mod de ambalare · 9. Natura mărfii · 10. Nr. statistic · 11. Greutate brută kg · 12. Volum m³"
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    rows = [
        [
            ln["no"],
            "",
            "vrac",
            ln["name"] + (f" (cod deșeu {ln['waste_code']})" if ln.get("waste_code") else ""),
            ln.get("product_code") or "",
            kg(ln.get("gross_kg") or ln["net_kg"]).replace(" kg", "")
            if (ln.get("gross_kg") or ln["net_kg"])
            else BLANK,
            "",
        ]
        for ln in d["lines"]
    ]
    pdf.grid(
        ["6", "7", "8", "9. Natura mărfii", "10", "11. kg", "12"],
        rows,
        [10, 12, 18, 76, 24, 26, 14],
        right={5},
    )
    y = pdf.get_y() + 1
    pdf.box(
        x1,
        y,
        w,
        16,
        "13. Instrucțiunile expeditorului / Sender's instructions",
        [f"Operațiune: {_v(d.get('recovery_operation'))}"],
    )
    pdf.box(x2, y, w, 16, "20. De plătit de / To be paid by", ["Expeditor / Destinatar (bifați)"])
    y += 16
    pdf.box(x1, y, w, 12, "14. Prescripții de francare / Instructions as to payment", [""])
    pdf.box(x2, y, w, 12, "15. Rambursare / Cash on delivery", [""])
    y += 12
    pdf.box(
        x1,
        y,
        w,
        12,
        "21. Încheiat la / Established in",
        [f"{_v(d['company'].get('site_address'))}, {_d(d['date'])}"],
    )
    pdf.box(
        x2,
        y,
        w,
        12,
        "Vehicul / Vehicle",
        [" / ".join(x for x in (d.get("truck"), d.get("trailer")) if x) or BLANK],
    )
    y += 14
    sw = 60.0
    pdf.box(15, y, sw, 26, "22. Semnătura și ștampila expeditorului", [""])
    pdf.box(
        15 + sw, y, sw, 26, "23. Semnătura și ștampila transportatorului", [_v(d.get("driver"))]
    )
    pdf.box(15 + 2 * sw, y, sw, 26, "24. Marfa primită / Goods received – data, semnătura", [""])
    pdf.set_y(y + 28)


# ---------------------------------------------------------------- Anexa VII


def anexa7(pdf: Pack, n: str, v: int, d: dict) -> None:
    pdf.heading(
        "Anexa VII – Informații care însoțesc transporturile de deșeuri (Reg. CE 1013/2006, art. 3 alin. 2 și 4)",
        n,
        v,
        d["date"],
    )
    co = _company(d)
    cons = d["consignee"]
    dest = d.get("destination") or {}
    car = d.get("carrier") or {}
    w, x1, x2 = 90.0, 15.0, 105.0
    y = pdf.get_y()
    contact = [
        f"Persoană de contact: {_v(d['company'].get('contact_person'))}",
        f"Tel.: {_v(d['company'].get('phone'))} · E-mail: {_v(d['company'].get('email'))}",
    ]
    pdf.box(
        x1,
        y,
        w,
        34,
        "1. Persoana care organizează transportul / Person who arranges the shipment",
        _party_lines(co) + contact,
    )
    pdf.box(
        x2,
        y,
        w,
        34,
        "2. Importator / destinatar – Importer / consignee",
        _party_lines(cons) + [f"Contact: {_v((cons or {}).get('contact'))}"],
    )
    y += 34
    pdf.box(
        x1,
        y,
        w,
        12,
        "3. Cantitatea efectivă / Actual quantity",
        [f"Tone (Mg): {_t(d['total_net_kg'])}   m³: ........"],
    )
    pdf.box(
        x2, y, w, 12, "4. Data efectivă a transportului / Actual date of shipment", [_d(d["date"])]
    )
    y += 12
    pdf.box(
        x1,
        y,
        180,
        22,
        "5.(a) Primul transportator / 1st carrier – nume, adresă, mijloc de transport, data transferului, semnătura",
        _party_lines(car)
        + [
            f"Rutier / road · {' / '.join(x for x in (d.get('truck'), d.get('trailer')) if x) or BLANK} · {_d(d['date'])} · semnătura: ............"
        ],
    )
    y += 22
    pdf.box(
        x1,
        y,
        180,
        10,
        "5.(b) Al 2-lea transportator / 2nd carrier   5.(c) Al 3-lea transportator / 3rd carrier",
        [""],
    )
    y += 10
    pdf.box(
        x1,
        y,
        w,
        24,
        "6. Producătorul deșeului / Waste generator (original producer, new producer or collector)",
        _party_lines(co) + [f"Punct de lucru: {_v(d['company'].get('site_address'))}"],
    )
    pdf.box(
        x2,
        y,
        w,
        24,
        "7. Instalația de valorificare / Recovery facility",
        [
            _v(dest.get("name")),
            _v(dest.get("address")),
            COUNTRY.get(d["destination_country"], d["destination_country"]),
        ],
    )
    y += 24
    names = "; ".join(ln["name"] for ln in d["lines"]) or BLANK
    codes = (
        ", ".join(sorted({ln["waste_code"] for ln in d["lines"] if ln.get("waste_code")})) or BLANK
    )
    pdf.box(
        x1,
        y,
        w,
        14,
        "8. Operațiunea de valorificare / Recovery operation",
        [_v(d.get("recovery_operation"))],
    )
    pdf.box(
        x2, y, w, 14, "9. Descrierea uzuală a deșeului / Usual description of the waste", [names]
    )
    y += 14
    pdf.box(
        x1,
        y,
        180,
        14,
        "10. Identificarea deșeului / Waste identification – (i) Basel Annex IX  (ii) OECD  (iii) Annex IIIA  (iv) Annex IIIB  (v) EC list of wastes  (vi) national code",
        [f"(v) Lista UE a deșeurilor: {codes}"],
    )
    y += 14
    pdf.box(
        x1,
        y,
        180,
        10,
        "11. Țările implicate / Countries concerned – export / tranzit / import",
        [
            f"Export: România   ·   Tranzit: ........................   ·   Import: {COUNTRY.get(d['destination_country'], d['destination_country'])}"
        ],
    )
    y += 10
    pdf.box(
        x1,
        y,
        180,
        18,
        "12. Declarația persoanei care organizează transportul: certific că informațiile de mai sus sunt complete și corecte și că s-au încheiat obligații contractuale scrise cu destinatarul. / Declaration of the person who arranges the shipment",
        [
            f"Nume: {_v(d['company'].get('contact_person'))}   Data: {_d(d['date'])}   Semnătura: ................"
        ],
    )
    y += 18
    pdf.box(
        x1,
        y,
        w,
        18,
        "13. Semnătura la primire de către destinatar / Signature upon receipt by the consignee",
        ["Nume: ............  Data: ........  Semnătura: ........"],
    )
    pdf.box(
        x2,
        y,
        w,
        18,
        "14. Primit la instalația de valorificare / Shipment received at recovery facility",
        ["Cantitate primită: ........ t", "Nume: ........  Data: ......  Semnătura: ......"],
    )
    pdf.set_y(y + 20)


# ---------------------------------------------------------------- loading list


def loading_list(pdf: Pack, n: str, v: int, d: dict) -> None:
    pdf.heading("Listă de încărcare", n, v, d["date"])
    dest = d.get("destination") or {}
    pdf.kv(
        [
            ("Transport", d["transport"]),
            ("Destinatar", _v((d["consignee"] or {}).get("name"))),
            ("Destinație", _v(dest.get("address") or dest.get("name"))),
            ("Vehicul", " / ".join(x for x in (d.get("truck"), d.get("trailer")) if x) or BLANK),
            ("Șofer", _v(d.get("driver"))),
            ("Sigiliu", _v(d.get("seal"))),
        ]
    )
    pdf.section("Marfa încărcată")
    rows = [
        [
            ln["no"],
            ln["name"],
            _v(ln.get("waste_code")),
            kg(ln.get("gross_kg")) if ln.get("gross_kg") else "—",
            kg(ln.get("tare_kg")) if ln.get("tare_kg") else "—",
            kg(ln["net_kg"]) if ln["net_kg"] else BLANK,
        ]
        for ln in d["lines"]
    ]
    rows.append(["", "TOTAL NET", "", "", "", kg(d["total_net_kg"])])
    pdf.grid(
        ["Nr.", "Categorie", "Cod deșeu", "Brut", "Tară", "Net"],
        rows,
        [10, 62, 24, 28, 28, 28],
        right={3, 4, 5},
    )
    if d.get("lots"):
        pdf.section("Loturi scoase din stoc")
        pdf.grid(
            ["Lot", "Categorie", "Recipient", "Cantitate"],
            [
                [x["code"], x["category"], x.get("container") or "vrac", kg(x["kg"])]
                for x in d["lots"]
            ],
            [36, 80, 34, 30],
            right={3},
        )
    else:
        pdf.font(9)
        pdf.set_text_color(90)
        pdf.multi_cell(
            0,
            5,
            pdf.t(
                "Loturile din stoc se trec automat după ieșirea pe poartă; reemiteți lista după plecare pentru evidența completă."
            ),
            new_x="LMARGIN",
            new_y="NEXT",
        )
        pdf.set_text_color(0)
    pdf.signatures(
        [
            ("Încărcat de", d["company"].get("contact_person")),
            ("Verificat la poartă", None),
            ("Șofer", d.get("driver")),
        ]
    )


RENDER = {
    "aviz": aviz,
    "anexa3": anexa3,
    "cmr": cmr,
    "anexa7": anexa7,
    "loading_list": loading_list,
}
CODE_TITLE = {
    "aviz": "Aviz",
    "anexa3": "Anexa 3",
    "cmr": "CMR",
    "anexa7": "Anexa VII",
    "loading_list": "Listă de încărcare",
}


def render(docs: list[tuple[str, str, int, dict]]) -> Pack:
    first = docs[0]
    co = first[3].get("company") or {}
    head = " · ".join(x for x in (co.get("name"), co.get("site_name")) if x) or None
    pdf = Pack(CODE_TITLE[first[0]], first[1], head)
    for i, (kind, number, version, data) in enumerate(docs):
        if i:
            pdf.next_doc(CODE_TITLE[kind], number)
        pdf.doc_title = CODE_TITLE[kind]
        RENDER[kind](pdf, number, version, data)
    return pdf
