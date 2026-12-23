"""Monthly Excel report: computed from the records, only for people who follow the site."""

import io
from datetime import UTC, datetime

from openpyxl import load_workbook

from tests.test_transports import API, World


def test_monthly_report_downloads_as_excel_with_deliveries(client):
    w = World(client)
    t = w.create()
    w.cargo(t["id"])
    month = datetime.now(UTC).strftime("%Y-%m")
    r = client.get(f"{API}/reports/monthly.xlsx", params={"month": month}, headers=w.ap)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == [
        "Rezumat",
        "Recepții",
        "Pe furnizor",
        "Tratare",
        "Fracții",
        "Livrări",
        "Stoc acum",
        "Evidența deșeurilor",
        "SIATD",
    ]
    rows = list(wb["Livrări"].iter_rows(min_row=2, values_only=True))
    assert rows[0][0] == t["code"] and rows[0][6] == 4270.0
    assert rows[-1][0] == "TOTAL"
    reg = list(wb["Evidența deșeurilor"].iter_rows(min_row=2, values_only=True))
    assert reg[-1][0] == "TOTAL" and sum(x[5] or 0 for x in reg[:-1]) == 4270.0  # delivered
    # a driver does not get the site's figures; a bad month is refused
    assert (
        client.get(f"{API}/reports/monthly.xlsx", params={"month": month}, headers=w.dr).status_code
        == 403
    )
    assert (
        client.get(
            f"{API}/reports/monthly.xlsx", params={"month": "2026-13"}, headers=w.ap
        ).status_code
        == 422
    )
