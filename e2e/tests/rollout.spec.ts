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
  await expect(a.locator("input.switch")).toHaveCount(7);
  for (const s of await a.locator("input.switch").all()) await expect(s).toBeChecked();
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
