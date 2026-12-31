import { expect, test, type Browser, type Page, type TestInfo } from "@playwright/test";

// Gradual rollout in a real company: parts switched on one at a time, existing stock brought in
// as an estimate and corrected by counts. FICTIONAL demo data only.
const DEMO_PASSWORD = process.env.CCC_DEMO_PASSWORD ?? "Demo-Parola-2027";

async function as(browser: Browser, info: TestInfo, username: string): Promise<Page> {
  const ctx = await browser.newContext({ ...info.project.use });
  const page = await ctx.newPage();
  await page.goto("/");
  await page.getByLabel("Utilizator").fill(username);
  await page.getByLabel("Parolă").fill(DEMO_PASSWORD);
  await page.getByRole("button", { name: "Intră" }).click();
  await expect(page.getByRole("heading", { name: /^Bună,/ })).toBeVisible();
  return page;
}

test("first login shows a short guide for the job, which can be closed and reopened", async ({ browser }, info) => {
  const g = await as(browser, info, "demo.paza");
  await expect(g.getByRole("heading", { name: "La poartă" })).toBeVisible();
  await g.getByRole("button", { name: /Am înțeles/ }).click();
  await expect(g.getByRole("heading", { name: "La poartă" })).toBeHidden();
  await g.reload();
  await expect(g.getByRole("heading", { name: /^Bună,/ })).toBeVisible();
  await expect(g.getByRole("heading", { name: "La poartă" })).toBeHidden();
  await g.getByRole("button", { name: /Arată-mi din nou ghidul/ }).click();
  await expect(g.getByRole("heading", { name: "La poartă" })).toBeVisible();
});

test("admin sees the step-by-step rollout switches", async ({ browser }, info) => {
  const a = await as(browser, info, "demo.admin");
  await a.goto("/admin");
  await a.getByRole("link", { name: /Pornire pe etape/ }).click();
  await expect(a.getByRole("heading", { name: "Pornire pe etape" })).toBeVisible();
  await expect(a.locator("input.switch")).toHaveCount(8); // 7 areas + approvals
  const sw = await a.locator("input.switch").all();
  for (const s of sw.slice(0, 7)) await expect(s).toBeChecked();
  await expect(sw[7]).not.toBeChecked(); // approvals are off: everything applies at once
});

test("existing stock: an estimate, then a count corrects it and stays in the history", async ({ browser }, info) => {
  const rc = await as(browser, info, "demo.receptie");
  const zone = info.project.name.includes("iphone") ? "Parcare" : "Birou";
  await rc.goto("/stoc");
  await rc.getByRole("button", { name: /Stoc de pornire/ }).click();
  const cat = await rc.locator("#cc option", { hasText: "Aluminiu" }).getAttribute("value");
  await rc.locator("#cc").selectOption(cat!);
  await rc.locator("#cz").selectOption({ label: zone });
  await rc.locator("#ck").fill("5000");
  await rc.getByRole("button", { name: "Adaugă stocul estimat" }).click();
  await expect(rc.getByText("Stoc de pornire adăugat.")).toBeVisible();
  await expect(rc.locator(".tile.estimated")).toBeVisible();

  await rc.getByRole("button", { name: /Numărătoare/ }).click();
  await rc.locator("#cc").selectOption(cat!);
  await rc.locator("#cz").selectOption({ label: zone });
  await expect(rc.getByText(/Aplicația are acum 5\.000 kg/)).toBeVisible();
  await rc.locator("#ck").fill("4800");
  await rc.getByRole("button", { name: "Salvează numărătoarea" }).click();
  await expect(rc.getByText(/Numărătoare salvată/)).toBeVisible();
  await expect(rc.locator("#stoc-existent .listitem", { hasText: zone }).first()).toContainText("-200");
});

test("truck load: the loader finalizes, stock goes out, the office makes the documents", async ({ browser }, info) => {
  const rc = await as(browser, info, "demo.receptie");
  await rc.goto("/receptii/nou?dir=out");
  await expect(rc.getByRole("heading", { name: "Încărcare TIR nouă" })).toBeVisible();
  await rc.locator("#fp").selectOption({ index: 1 });
  await rc.locator("#fv").fill(info.project.name.includes("iphone") ? "B10LIV" : "B11LIV");
  await rc.locator("details:has(#fd)").evaluate((d) => { (d as HTMLDetailsElement).open = true; });
  await rc.locator("#fd").fill("Șofer Client");
  await rc.locator("#fg").fill("15000");
  await rc.locator("#fta").fill("14000");
  await rc.getByRole("button", { name: "Adaugă paleți / ambalaje" }).click();
  await rc.getByRole("combobox", { name: "Scăzământ" }).locator("..").getByLabel("kg", { exact: true }).fill("100");
  const cat = await rc.locator("#lc0 option", { hasText: "Fier vechi" }).getAttribute("value");
  await rc.locator("#lc0").selectOption(cat!);
  await expect(rc.getByText(/În stoc în aplicație/)).toBeVisible();
  await rc.locator("#lk0").fill("900");
  // one tap: saved and the goods leave the stock
  await rc.getByRole("button", { name: "Gata (iese din stoc)" }).click();
  await expect(rc.getByRole("heading", { name: /FL-/ })).toBeVisible();
  await expect(rc.locator(".badge", { hasText: "Finalizată" })).toBeVisible();
  // the photo steps show what is still missing; they never block
  await expect(rc.locator(".slot.todo")).toHaveCount(5);
  await expect(rc.getByText("Documente de transport (birou)")).toBeVisible();
  await expect(rc.getByText(/Se iau de la șofer/)).toBeVisible();

  const of = await as(browser, info, "demo.aprobator");
  await of.goto("/receptii?dir=docs");
  await of.locator(".listitem", { hasText: info.project.name.includes("iphone") ? "B10LIV" : "B11LIV" }).click();
  await of.getByRole("button", { name: "Am făcut documentele" }).click();
  await expect(of.getByText(/Documente făcute de/)).toBeVisible();
});
