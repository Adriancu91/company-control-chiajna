"""The tools Claude sees. Each one calls the app's own API as the connected administrator."""

import json
import re
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

import httpx
from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.assistant.guide import GUIDE
from app.assistant.operations import API, AREAS, catalog
from app.audit.service import CLAUDE_AGENT
from app.core.config import get_settings

MAX_CHARS = 100_000  # Claude accepts about 150,000 characters per result
PRIVATE_KEYS = {"id_document_last4"}  # never leaves the app
_ISO = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:\d\d)$")


class ToolError(Exception):
    """Something the person can be told; not a fault of the server."""


def clean(value: Any, tz: ZoneInfo) -> Any:
    """Shorter and safer: no empty fields, no ID card data, times on the local clock."""
    if isinstance(value, dict):
        return {
            k: clean(v, tz) for k, v in value.items() if v is not None and k not in PRIVATE_KEYS
        }
    if isinstance(value, list):
        return [clean(v, tz) for v in value]
    if isinstance(value, str) and _ISO.match(value):
        return datetime.fromisoformat(value).astimezone(tz).isoformat(timespec="minutes")
    return value


def fold(text: str) -> str:
    """Lower case without diacritics: "Oțel" and "otel" match."""
    plain = unicodedata.normalize("NFKD", text)
    return "".join(c for c in plain if not unicodedata.combining(c)).lower().strip()


class Api:
    """The app called in-process, with the connected person's own short-lived token."""

    def __init__(self, app: FastAPI, access_token: str, ip: str | None, base_url: str) -> None:
        self.app = app
        self.base_url = base_url
        self.tz = ZoneInfo(get_settings().timezone_display)
        self._client = httpx.AsyncClient(
            transport=httpx.ASGITransport(
                app=app, raise_app_exceptions=False, client=(ip or "127.0.0.1", 0)
            ),
            base_url="http://internal" + API,
            headers={"Authorization": f"Bearer {access_token}", "User-Agent": CLAUDE_AGENT},
            timeout=120,
        )

    async def __aenter__(self) -> "Api":
        return self

    async def __aexit__(self, *_: object) -> None:
        await self._client.aclose()

    async def call(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        body: Any = None,
    ) -> Any:
        query = {k: v for k, v in (params or {}).items() if v is not None}
        r = await self._client.request(method, path, params=query, json=body)
        if r.is_success and not r.content:
            return {"ok": True}
        if "json" not in r.headers.get("content-type", ""):
            if r.is_success:
                raise ToolError("Este un fișier. Se descarcă din aplicație.")
            raise ToolError("Eroare în aplicație. Nu știu dacă s-a salvat: verifică înainte.")
        data = clean(r.json(), self.tz)
        if not r.is_success:
            raise ToolError("Aplicația a refuzat: " + json.dumps(data, ensure_ascii=False))
        return data

    async def get(self, path: str, **params: Any) -> Any:
        return await self.call("GET", path, params)

    def today(self) -> date:
        return datetime.now(self.tz).date()


# ---------------------------------------------------------------- arguments


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoArgs(Args):
    pass


class GuideArgs(Args):
    subiect: Literal[
        "general",
        "ecrane",
        "receptie",
        "stoc",
        "tratare",
        "livrare",
        "transport",
        "poarta",
        "incidente",
        "ziua",
    ] = "general"


class StockArgs(Args):
    categorie: str | None = Field(
        default=None, description="Numele, codul sau codul de deșeu al categoriei, de ex. cupru"
    )


class LotArgs(Args):
    cod: str = Field(description="Codul lotului, de ex. LOT-2027-0012")


class SearchArgs(Args):
    text: str = Field(min_length=2, max_length=64, description="Număr de mașină, cod, nume")


class JournalArgs(Args):
    zi: date | None = Field(default=None, description="AAAA-LL-ZZ; implicit azi")
    fel: (
        Literal[
            "gate", "security", "transport", "reception", "stock", "treatment", "incident", "day"
        ]
        | None
    ) = None


class HistoryArgs(Args):
    cod: str | None = Field(default=None, description="Codul documentului sau al lotului")
    persoana: str | None = Field(default=None, description="Numele angajatului")
    de_la: date | None = Field(default=None, description="Prima zi, AAAA-LL-ZZ")
    pana_la: date | None = Field(default=None, description="Ultima zi, inclusiv")
    actiune: str | None = Field(
        default=None, description="Începutul numelui acțiunii, de ex. reception. sau stock.move"
    )
    inainte_de_id: int | None = Field(default=None, description="Pentru pagina următoare")


class OperationsArgs(Args):
    domeniu: str | None = Field(
        default=None, description="Unul din: " + ", ".join(sorted(set(AREAS.values())))
    )
    operatie: str | None = Field(
        default=None, description="Numele unei operații, pentru toate câmpurile ei"
    )


class ReadArgs(Args):
    operatie: str
    parametri: dict[str, Any] = Field(
        default_factory=dict, description="Id-uri și filtre, cum le arată unealta operatii"
    )


class ExecuteArgs(ReadArgs):
    date: dict[str, Any] | None = Field(
        default=None, description="Datele acțiunii, după schema din unealta operatii"
    )
    confirmat: bool = Field(
        description="true doar după ce persoana a auzit exact ce se va face și a spus da"
    )


# ---------------------------------------------------------------- tools


async def guide(api: Api, a: GuideArgs) -> Any:
    return GUIDE[a.subiect]


async def situation(api: Api, a: NoArgs) -> Any:
    live = await api.get("/site/live")
    live["feed"] = live.get("feed", [])[:15]
    live["adresa_aplicatie"] = api.base_url
    return live


async def stock(api: Api, a: StockArgs) -> Any:
    if not a.categorie:
        return await api.get("/stock/summary")
    want = fold(a.categorie)
    cats = await api.get("/cargo-categories")
    names = {
        c["id"]: [fold(str(c.get(k) or "")) for k in ("name_ro", "name_en", "code", "waste_code")]
        for c in cats
    }
    found = [c for c in cats if want in names[c["id"]]]
    found = found or [c for c in cats if any(want in n for n in names[c["id"]])]
    if not found:
        raise ToolError("Nu există categoria. Există: " + ", ".join(c["name_ro"] for c in cats))
    if len(found) > 5:
        raise ToolError("Prea multe potriviri: " + ", ".join(c["name_ro"] for c in found))
    out = []
    for c in found:
        origin = await api.get(f"/stock/categories/{c['id']}/origin")
        held = await api.get("/stock/lots", status="held", category_id=c["id"])
        out.append(
            {
                "stoc_folosibil_pe_provenienta": origin,
                "blocat_sau_in_tratare": [
                    {k: x.get(k) for k in ("code", "kg", "status", "status_note", "zone")}
                    for x in held
                ],
            }
        )
    return out


async def trace(api: Api, a: LotArgs) -> Any:
    return await api.get("/stock/trace", code=a.cod)


async def search(api: Api, a: SearchArgs) -> Any:
    return await api.get("/search", q=a.text)


async def journal(api: Api, a: JournalArgs) -> Any:
    day = a.zi or api.today()
    rows = await api.get("/site/journal", day=day.isoformat(), kind=a.fel)
    lines = [
        " | ".join(
            [
                r["at"][11:16],
                r.get("who") or "sistem",
                r["action"],
                r.get("code") or "-",
                json.dumps(r.get("details") or {}, ensure_ascii=False),
            ]
        )
        for r in rows
    ]
    status = await api.get("/site/day", day=day.isoformat())
    return {"zi": day.isoformat(), "inchidere": status, "evenimente": lines}


async def history(api: Api, a: HistoryArgs) -> Any:
    params: dict[str, Any] = {
        "action": a.actiune,
        "code": a.cod,
        "before_id": a.inainte_de_id,
        "limit": 60,
    }
    if a.persoana:
        want = fold(a.persoana)
        people = [u for u in await api.get("/users") if want in fold(u["full_name"])]
        if len(people) != 1:
            raise ToolError(
                "Nu e clar despre cine e vorba. Găsiți: "
                + (", ".join(u["full_name"] for u in people) or "nimeni")
            )
        params["actor_user_id"] = people[0]["id"]
    if a.de_la:
        params["date_from"] = datetime.combine(a.de_la, datetime.min.time(), api.tz).isoformat()
    if a.pana_la:
        end = a.pana_la + timedelta(days=1)
        params["date_to"] = datetime.combine(end, datetime.min.time(), api.tz).isoformat()
    page = await api.get("/audit", **params)
    keep = ("id", "occurred_at", "actor_name", "via", "action", "operation_code", "before", "after")
    return {
        "evenimente": [{k: e[k] for k in keep if k in e} for e in page["items"]],
        "pagina_urmatoare_inainte_de_id": page.get("next_before_id"),
    }


async def operations(api: Api, a: OperationsArgs) -> Any:
    ops = catalog(api.app)
    if a.operatie:
        if a.operatie not in ops:
            raise ToolError("Nu există operația. Cheamă operatii fără nume pentru listă.")
        return ops[a.operatie].full()
    return [o.short() for o in ops.values() if a.domeniu is None or o.area == a.domeniu]


async def _run(api: Api, a: ReadArgs, *, reads: bool, body: Any = None) -> Any:
    op = catalog(api.app).get(a.operatie)
    if op is None:
        raise ToolError("Nu există operația sau se face doar în aplicație. Vezi operatii.")
    if op.reads != reads:
        raise ToolError(
            "Operația doar citește: folosește citeste."
            if op.reads
            else "Operația schimbă date: folosește executa."
        )
    given = dict(a.parametri)
    path = op.path
    for name in op.path_params:
        value = str(given.pop(name, ""))
        # one path segment only: an id must not be able to lead to another address
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
            raise ToolError(f"Lipsește sau e greșit parametrul {name}.")
        path = path.replace("{" + name + "}", value)
    unknown = set(given) - set(op.query_params)
    if unknown:
        raise ToolError("Parametri necunoscuți: " + ", ".join(sorted(unknown)))
    return await api.call(op.method.upper(), path, given, body)


async def read(api: Api, a: ReadArgs) -> Any:
    return await _run(api, a, reads=True)


async def execute(api: Api, a: ExecuteArgs) -> Any:
    if not a.confirmat:
        raise ToolError("Spune întâi exact ce urmează să faci și cere confirmarea.")
    return await _run(api, a, reads=False, body=a.date)


@dataclass
class Tool:
    name: str
    title: str
    description: str
    args: type[Args]
    run: Callable[[Api, Any], Awaitable[Any]]
    writes: bool = False

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "inputSchema": self.args.model_json_schema(),
            "annotations": {
                "title": self.title,
                "readOnlyHint": not self.writes,
                "destructiveHint": self.writes,
                "idempotentHint": not self.writes,
                "openWorldHint": False,
            },
        }


TOOLS = {
    t.name: t
    for t in (
        Tool(
            "situatie_acum",
            "Ce se întâmplă acum",
            "Situația de acum: cine e pe amplasament, cifrele zilei, atenționări, tratări "
            "deschise, recepții în lucru, stoc pe zone, ultimele evenimente.",
            NoArgs,
            situation,
        ),
        Tool(
            "stoc",
            "Stoc",
            "Fără categorie: tot stocul, pe categorii și zone. Cu o categorie: cât avem și de "
            "unde provine (furnizori, recepții, tratări), plus ce este blocat.",
            StockArgs,
            stock,
        ),
        Tool(
            "trasabilitate",
            "De unde vine un lot",
            "Drumul complet al unui lot: înapoi prin tratări până la recepții (furnizor, mașină, "
            "șofer, zi) și înainte (cu ce camion și la ce client a plecat, tratările, "
            "loturile desprinse).",
            LotArgs,
            trace,
        ),
        Tool(
            "cauta",
            "Caută",
            "Caută în toată aplicația un număr de mașină, un cod, un nume sau o firmă.",
            SearchArgs,
            search,
        ),
        Tool(
            "jurnal",
            "Jurnalul unei zile",
            "Tot ce s-a întâmplat într-o zi, pe ore, și dacă ziua e închisă sau ce o blochează.",
            JournalArgs,
            journal,
        ),
        Tool(
            "istoric",
            "Cine a făcut ce",
            "Jurnalul de audit: cine, când și ce a schimbat, cu valorile dinainte și de după. "
            "Se poate filtra după document sau lot, angajat, perioadă, acțiune.",
            HistoryArgs,
            history,
        ),
        Tool(
            "ghid",
            "Cum funcționează aplicația",
            "Explică regulile, stările și ecranele aplicației, pe subiecte. Folosește-l când "
            "îndrumi pe cineva pas cu pas sau când nu ești sigur de o regulă.",
            GuideArgs,
            guide,
        ),
        Tool(
            "operatii",
            "Ce se poate face",
            "Lista operațiilor aplicației (citire și scriere). Cu numele unei operații: toate "
            "câmpurile ei. Cheam-o înainte de citeste sau executa.",
            OperationsArgs,
            operations,
        ),
        Tool(
            "citeste",
            "Citește orice",
            "Rulează o operație de citire din lista operatii, de ex. detaliile unei recepții, "
            "ale unui transport sau lista partenerilor. Nu schimbă nimic.",
            ReadArgs,
            read,
        ),
        Tool(
            "executa",
            "Fă o acțiune",
            "Rulează o operație de scriere din lista operatii, pe numele administratorului. "
            "Schimbă date reale. Se folosește numai după confirmarea explicită a persoanei.",
            ExecuteArgs,
            execute,
            writes=True,
        ),
    )
}


async def run_tool(api: Api, name: str, arguments: dict[str, Any]) -> tuple[str, bool]:
    """The text for Claude and whether it is an error."""
    tool = TOOLS[name]
    try:
        result = await tool.run(api, tool.args.model_validate(arguments))
    except ValidationError as exc:
        problems = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]
        return "Argumente greșite: " + "; ".join(problems), True
    except ToolError as exc:
        return str(exc), True
    text = (
        result
        if isinstance(result, str)
        else json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    )
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS] + "\n[Tăiat: prea multe date. Cere mai puțin, cu un filtru.]"
    return text, False
