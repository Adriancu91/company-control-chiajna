import { expect, test, type Browser, type Page, type TestInfo } from "@playwright/test";

// Phase 5A: a FICTIONAL day on site. Reception sheet -> lots in stock -> WEEE dismantling with an exact
// balance (fractions) -> day journal. Needs `python -m app.seed demo` (zones, WEEE categories, partner).
const DEMO_PASSWORD = process.env.CCC_DEMO_PASSWORD ?? "Demo-Parola-2027";

async function as(browser: Browser, info: TestInfo, username: string): Promise<Page> {
  const ctx = await browser.newContext({ ...info.project.use });
  const page = await ctx.newPage();
  page.on("dialog", (d) => d.accept());
  await page.goto("/");
  await page.getByLabel("Utilizator").fill(username);
  await page.getByLabel("Parolă").fill(DEMO_PASSWORD);
  await page.getByRole("button", { name: "Intră" }).click();
  await expect(page.getByRole("heading", { name: /^Bună,/ })).toBeVisible();
  return page;
}

test("reception sheet, WEEE treatment with exact balance, day journal", async ({ browser }, info) => {
  test.setTimeout(120_000);
  const rc = await as(browser, info, "demo.receptie");

  // The site hub is one tap away from the home screen.
  await rc.locator(".more-links").getByRole("link", { name: "Amplasament" }).click();
  await expect(rc.getByRole("heading", { name: "Acum pe amplasament" })).toBeVisible();

  // Reception sheet: truck net 2.000 kg = one line of small equipment in a big bag.
  await rc.goto("/receptii/nou");
  await rc.locator("#fp").selectOption({ label: "Colector DEEE Fictiv SRL" });
  await rc.locator("#fv").fill("B99TST");
  await rc.locator("details:has(#fd)").evaluate((d) => { (d as HTMLDetailsElement).open = true; });
  await rc.locator("#fd").fill("Șofer Fictiv");
  await rc.locator("#fg").fill("12000");
  await rc.locator("#fta").fill("10000");
  // An incomplete line is named precisely, not with a generic error.
  await rc.getByRole("button", { name: "Salvează" }).click();
  await expect(rc.getByText("Alege categoria pentru linia 1.")).toBeVisible();
  await rc.locator("#lc0").selectOption({ label: "Echipamente mici (20 01 36)" });
  await rc.locator("#lk0").fill("2000");
  await rc.locator("details:has(#lt0)").evaluate((d) => { (d as HTMLDetailsElement).open = true; });
  await rc.locator("#lt0").selectOption({ label: "Big-bag" });
  await rc.getByRole("button", { name: "Salvează" }).click();
  await rc.getByRole("button", { name: "Finalizează fișa" }).click();
  await expect(rc.locator(".badge", { hasText: "Finalizată" })).toBeVisible();
  const lot = (await rc.locator(".tbl a").first().innerText()).trim();
  expect(lot).toMatch(/^LOT-/);
  // WEEE (20 01 36): 15 days to confirm it in SIATD; the code is written on the sheet.
  await expect(rc.locator("#siatd")).toContainText("Mai sunt 15 zile");
  await rc.locator("#siatd-code").fill("ST-E2E-1");
  await rc.getByRole("button", { name: "Am confirmat în SIATD" }).click();
  await expect(rc.locator("#siatd")).toContainText("ST-E2E-1");

  // Dismantling: the whole lot goes in, two fractions come out; the rest must be exactly 0 to close.
  await rc.goto("/tratare");
  await rc.locator("#tk").selectOption("dismantling");
  await rc.getByRole("button", { name: "Începe" }).click();
  await expect(rc.getByRole("heading", { name: /^TRT-/ })).toBeVisible();
  const value = await rc.locator("#il option", { hasText: lot }).getAttribute("value");
  await rc.locator("#il").selectOption(value!);
  await rc.getByRole("button", { name: "Adaugă" }).first().click();
  await expect(rc.getByRole("link", { name: lot })).toBeVisible();
  await rc.locator("#oc").selectOption({ label: "Plastic" });
  await rc.locator("#ok").fill("700");
  await rc.getByRole("button", { name: "Adaugă" }).last().click();
  await expect(rc.locator(".listitem", { hasText: "Plastic" })).toBeVisible();
  // an open balance is only a warning now (the rest would count as losses)
  await expect(rc.getByText(/necântărite: se trec la pierderi/)).toBeVisible();
  await rc.locator("#oc").selectOption({ label: "Pierderi tehnologice" });
  await rc.getByRole("button", { name: /^Pune restul/ }).click();
  await rc.getByRole("button", { name: "Adaugă" }).last().click();
  await expect(rc.getByText("Bilanțul iese: se poate închide.")).toBeVisible();
  const op = (await rc.getByRole("heading", { name: /^TRT-/ }).innerText()).trim();
  await rc.getByRole("button", { name: "Închide operațiunea" }).click();
  await expect(rc.locator(".badge", { hasText: "Închisă" })).toBeVisible();
  // the report downloads as a PDF (an installed iPhone app cannot print a page)
  const [pdf] = await Promise.all([
    rc.waitForEvent("download"),
    rc.getByRole("button", { name: /Descarcă procesul-verbal/ }).click(),
  ]);
  expect(pdf.suggestedFilename()).toBe(`${op}.pdf`);

  // The input lot is consumed; the journal of the day shows both operations.
  await rc.goto("/stoc");
  await expect(rc.getByRole("heading", { name: "Stoc", exact: true })).toBeVisible();
  await rc.getByRole("tab", { name: "Mișcări" }).click();
  await expect(rc.locator(".timeline li", { hasText: op }).first()).toBeVisible();
  await rc.goto("/jurnal");
  await expect(rc.locator(".timeline").getByRole("link", { name: `Tratare închisă · ${op}` })).toBeVisible();

  // The live central board, opened from the home screen, shows today's numbers and the same activity.
  await rc.goto("/");
  await rc.getByRole("link", { name: /Panou central live/ }).click();
  await expect(rc.getByRole("heading", { name: "Panou central live" })).toBeVisible();
  await expect(rc.getByRole("heading", { name: "De făcut azi" })).toBeVisible();
  await expect(rc.locator(".timeline").getByRole("link", { name: `Tratare închisă · ${op}` })).toBeVisible();

  // The month in one Excel file.
  await rc.goto("/amplasament");
  const [xlsx] = await Promise.all([rc.waitForEvent("download"), rc.getByRole("button", { name: /Descarcă Excel/ }).click()]);
  expect(xlsx.suggestedFilename()).toMatch(/^raport-\d{4}-\d{2}\.xlsx$/);
  await rc.context().close();
});

test("admin keeps the company details and the site zones", async ({ browser }, info) => {
  const ad = await as(browser, info, "demo.admin");
  await ad.goto("/admin");
  await ad.getByRole("link", { name: /Datele firmei/ }).click();
  await expect(ad.locator("#co-name")).toHaveValue("Firma Demo Reciclare SRL");
  await ad.locator("#co-phone").fill("0700 111 222");
  await ad.getByRole("button", { name: "Salvează" }).click();
  await expect(ad.locator(".alert.success")).toHaveText("Salvat.");

  const code = `E2E${info.project.name.includes("iphone") ? "I" : "A"}${Date.now() % 100000}`;
  await ad.goto("/admin/nomenclatoare");
  await ad.getByRole("button", { name: /Zonă nouă/ }).click();
  await ad.locator("#z-name").fill(`Zonă test ${code}`);
  await ad.locator("#z-code").fill(code);
  await ad.locator("#z-cap").fill("50000");
  await ad.getByRole("button", { name: "Salvează" }).click();
  await expect(ad.locator(".listitem", { hasText: `Zonă test ${code}` })).toContainText("0%");
  await ad.context().close();
});
