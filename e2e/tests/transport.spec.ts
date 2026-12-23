import { expect, test, type Browser, type Page, type TestInfo } from "@playwright/test";

// Phases 2 + 3: a FICTIONAL transport from draft to completion, each step done by the role that owns it:
// cargo lines with scale ticket, automatic approved price, seal, departure, gate, destination weight check.
// Needs `python -m app.seed demo` (users + fictional partners, vehicles, categories and prices).
const DEMO_PASSWORD = process.env.CCC_DEMO_PASSWORD ?? "Demo-Parola-2027";

// Tiny fictional files, generated in memory (no real documents in the repo).
const PDF = { name: "aviz-fictiv.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n% fictional\n%%EOF\n") };
const PNG = {
  name: "sigiliu-fictiv.png",
  mimeType: "image/png",
  buffer: Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
    "base64",
  ),
};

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

test("transport from draft to completion with a destination weight discrepancy", async ({ browser }, info) => {
  test.setTimeout(120_000);
  // Seal numbers are globally unique: one per browser project and run.
  const seal = `E2E-${info.project.name.replace(/\W/g, "").slice(0, 6).toUpperCase()}-${Date.now() % 1_000_000}`;

  // Logistics creates and assigns the transport.
  const lm = await as(browser, info, "demo.logistica");
  await lm.goto("/transporturi/nou");
  await lm.getByLabel("Partener").selectOption({ label: "Reciclare Demo SRL" });
  await lm.getByLabel("Punct de livrare").selectOption({ label: "Depozit Nord – Str. Exemplu 1" });
  await lm.getByLabel("Camion").selectOption({ label: "B01TST" });
  await lm.getByLabel("Remorcă").selectOption({ label: "B02TST" });
  await lm.getByLabel("Șofer").selectOption({ label: "Sorin Șofer" });
  await lm.getByLabel("Responsabil").selectOption({ label: "Larisa Logistică" });
  await lm.getByLabel("Reprezentant livrare").selectOption({ label: "Liviu Livrare" });
  await lm.getByRole("button", { name: "Salvează ciorna" }).click();
  await expect(lm.locator(".steps")).toBeVisible();
  const url = new URL(lm.url()).pathname;
  await lm.getByRole("button", { name: "Atribuie transportul" }).click();
  await expect(lm.locator(".badge", { hasText: "Așteaptă documentația" })).toBeVisible();

  // The receptionist enters the cargo line (net computed), the scale ticket and the documents.
  const rc = await as(browser, info, "demo.receptie");
  await rc.goto(url);
  await rc.locator("#cat").selectOption({ label: "Fier vechi" });
  await rc.locator("#gross").fill("12480");
  await rc.locator("#tare").fill("8210");
  await rc.locator("#tno").fill("BC-E2E");
  await expect(rc.getByText("4.270 kg")).toBeVisible();
  await rc.locator(".cargo-form input[type=file]").setInputFiles(PDF);
  await rc.locator(".cargo-form").getByRole("button", { name: "Salvează" }).click();
  await expect(rc.getByText("Linia de marfă a fost salvată.")).toBeVisible();
  await rc.locator(".action-panel", { hasText: "Documentația transportului" }).locator("input[type=file]").setInputFiles(PDF);
  await rc.getByRole("button", { name: "Încarcă" }).click();
  await expect(rc.getByText(/1 document/)).toBeVisible();
  await rc.getByRole("button", { name: "Trimite documentația spre aprobare" }).click();
  await expect(rc.locator(".badge", { hasText: "Documentație de aprobat" })).toBeVisible();

  // Management approves the documentation; the approved price is applied automatically.
  const ap = await as(browser, info, "demo.aprobator");
  await ap.goto(url);
  await ap.getByRole("button", { name: "Aprobă" }).click();
  await expect(ap.locator(".badge", { hasText: "Așteaptă sigiliul" })).toBeVisible();
  await expect(ap.getByText("Valoare estimată totală")).toBeVisible();
  await expect(ap.getByText("5.124,00 RON").first()).toBeVisible();

  // Delivery papers for a Romanian destination: aviz, Anexa 3, CMR and loading list, as PDFs.
  await lm.goto(url);
  const docs = lm.locator("#documente-livrare");
  await expect(docs.getByText("Livrare în România")).toBeVisible();
  await docs.getByRole("button", { name: "Emite toate documentele" }).click();
  await expect(docs.getByRole("button", { name: "Reemite" })).toHaveCount(4);
  const pack = lm.waitForEvent("download");
  await docs.getByRole("button", { name: /Descarcă toate/ }).click();
  expect((await pack).suggestedFilename()).toMatch(/^documente-.*\.pdf$/);

  // The driver installs the seal: number, photo, send.
  const dr = await as(browser, info, "demo.sofer");
  await dr.goto(url);
  await dr.locator("#sn").fill(seal);
  await dr.getByRole("button", { name: "Continuă" }).click();
  await dr.locator("input[type=file]").setInputFiles(PNG);
  await dr.getByRole("button", { name: "Continuă" }).click();
  await dr.getByRole("button", { name: "Trimite" }).click();
  await expect(dr.getByText("Sigiliu trimis")).toBeVisible();

  // The guard verifies the seal (different person than the installer).
  const gd = await as(browser, info, "demo.paza");
  await gd.goto(url);
  await gd.locator("#ob").fill(seal);
  await gd.getByRole("button", { name: "Confirmă verificarea" }).click();
  await expect(gd.locator(".badge", { hasText: "Așteaptă aprobarea plecării" })).toBeVisible();

  // Management approves departure; the guard lets the truck out.
  await ap.goto(url);
  await ap.getByRole("button", { name: "Aprobă" }).click();
  await expect(ap.locator(".badge", { hasText: "Aprobat pentru plecare" })).toBeVisible();
  await gd.goto(url);
  await gd.locator("#rg").fill("B-01-TST");
  await gd.getByRole("button", { name: "Confirmă ieșirea" }).click();
  await expect(gd.locator(".badge", { hasText: "În drum" })).toBeVisible();

  // Logistics announces the delivery; the delivery rep finds 30 kg less (limit 21.35 kg).
  await lm.goto(url);
  await lm.getByRole("button", { name: "Anunță livrarea" }).click();
  await expect(lm.getByText("Livrare anunțată")).toBeVisible();
  const rp = await as(browser, info, "demo.livrare");
  await rp.goto(url);
  await rp.getByRole("button", { name: "Confirmă sosirea la destinație" }).click();
  await rp.locator("#ds").fill(seal);
  await rp.getByText("Intact").click();
  await rp.locator(".photo-input input").nth(0).setInputFiles(PNG);
  await rp.locator("#rw").fill("4240");
  await rp.locator(".photo-input input").nth(1).setInputFiles(PDF);
  await rp.getByRole("button", { name: "Confirmă recepția" }).click();
  await expect(rp.getByText("Incident creat")).toBeVisible();
  await expect(rp.getByText("Diferență: 30 kg")).toBeVisible();

  // Management closes the incident; the transport becomes completed.
  await ap.goto(url);
  await expect(ap.locator(".badge", { hasText: "Incident raportat" })).toBeVisible();
  await ap.locator('a[href*="/incidente/"]', { hasText: "Diferență de cantitate" }).first().click();
  await ap.locator("#rn").fill("Verificat cu partenerul (test fictiv).");
  await ap.getByRole("button", { name: "Închide incidentul" }).click();
  await expect(ap.locator(".badge", { hasText: "Închis" })).toBeVisible();
  await ap.goto(url);
  await expect(ap.locator(".badge", { hasText: "Finalizat" })).toBeVisible();
});

test("negotiator proposes a price and another person approves it", async ({ browser }, info) => {
  // One price sheet per browser project, so parallel projects do not collide.
  const category = info.project.name.includes("iphone") ? "Cupru" : "Carton";
  const cm = await as(browser, info, "demo.comercial");
  await cm.goto("/preturi");
  await cm.getByRole("button", { name: "Propune preț" }).click();
  await cm.locator("#pp").selectOption({ label: "Metal Test SA" });
  await cm.locator("#pk").selectOption({ label: category });
  await cm.locator("#pv").fill("2.50");
  // the form must fit the phone screen (no sideways scrolling, which also breaks taps)
  expect(await cm.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  await cm.getByRole("button", { name: "Trimite spre aprobare" }).click();
  await expect(cm.getByText("Prețul a fost trimis spre aprobare.")).toBeVisible();
  // the negotiator cannot approve their own price
  await expect(cm.locator(".pending-version").getByRole("button", { name: /Aprobă/ })).toHaveCount(0);

  const ap = await as(browser, info, "demo.aprobator");
  await ap.goto("/preturi");
  const sheet = ap.locator(".price-sheet", { hasText: "Metal Test SA" }).filter({ hasText: category });
  await sheet.locator(".pending-version").getByRole("button", { name: /Aprobă/ }).click();
  await expect(ap.getByText(/Preț aprobat/)).toBeVisible();
  await expect(sheet.locator(".badge", { hasText: "2.5 RON/kg" })).toBeVisible();
});
