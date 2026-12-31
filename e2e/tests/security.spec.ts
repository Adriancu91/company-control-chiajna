import { expect, test, type Browser, type Page, type TestInfo } from "@playwright/test";

// Phase 4: gate, property removals and guard shifts with FICTIONAL people and goods.
// Needs `python -m app.seed demo` (a guard post, a week of shifts, two fictional guards).
const DEMO_PASSWORD = process.env.CCC_DEMO_PASSWORD ?? "Demo-Parola-2027";
const PNG = {
  name: "bunuri-fictive.png",
  mimeType: "image/png",
  buffer: Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
    "base64",
  ),
};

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

test("guard takes over the shift, writes the journal and hands over", async ({ browser }, info) => {
  // one seeded shift for demo.paza: run it on one viewport only
  test.skip(!info.project.name.includes("iphone"), "single seeded shift");
  const gd = await as(browser, info, "demo.paza");
  await expect(gd.getByText(/Tura ta la Poarta principală poate începe/)).toBeVisible();
  await gd.goto("/ture");
  await expect(gd.getByText(/Predare de la Petra Pază/)).toBeVisible();
  await gd.getByRole("button", { name: "Încep tura" }).click();
  await expect(gd.getByText("Tura a început.")).toBeVisible();
  await gd.locator("#lt").fill("Rond perimetru, totul în regulă (test).");
  await gd.getByRole("button", { name: "Adaugă în jurnal" }).click();
  await expect(gd.getByText("Adăugat în jurnal.")).toBeVisible();
  await expect(gd.getByText("Rond perimetru, totul în regulă (test).")).toBeVisible();
  await gd.locator("#ho").fill("Fără evenimente; poarta 2 verificată (test).");
  await gd.getByRole("button", { name: "Predau tura" }).click();
  await expect(gd.getByText("Tura a fost predată.")).toBeVisible();
});

test("visitor entry is only recorded (no approval), shows on the live board, leaves with photos", async ({ browser }, info) => {
  const visitor = `Vizitator ${info.project.name.includes("iphone") ? "Iphone" : "Android"} Test`;
  const gd = await as(browser, info, "demo.paza");
  await gd.goto("/poarta");
  await gd.getByRole("button", { name: /Intrare vizitator/ }).click();
  const next = gd.getByRole("button", { name: /Mai departe/ });
  await expect(next).toBeDisabled(); // the name comes first
  await gd.locator("#gname").fill(visitor);
  await gd.locator("#gcomp").fill("Firma Fictivă SRL");
  await next.click();
  await expect(next).toBeDisabled(); // a new visitor needs the ID card photo
  await gd.locator(".photo-input input[type=file]").setInputFiles(PNG);
  await next.click();
  await gd.getByRole("button", { name: /Cu mașina/ }).click();
  await gd.locator("#gplate").fill("B 55 VIZ");
  await gd.locator(".photo-input input[type=file]").nth(0).setInputFiles(PNG);
  await gd.locator(".photo-input input[type=file]").nth(1).setInputFiles(PNG);
  await next.click();
  await gd.getByRole("button", { name: /Întâlnire/ }).click();
  // no waiting for anyone: the person visited is optional
  await gd.locator("#ghost").selectOption({ label: "Radu Recepție" });
  await gd.getByRole("button", { name: /Înregistrează intrarea/ }).click();
  await expect(gd.getByText(`${visitor} a intrat.`)).toBeVisible();
  await expect(gd.locator(".visit", { hasText: visitor }).locator(".photos")).toHaveText("3");

  // every entry is listed on the live central board
  const ap = await as(browser, info, "demo.aprobator");
  await ap.goto("/panou");
  const row = ap.locator(".entries .listitem", { hasText: visitor });
  await expect(row).toContainText("B55VIZ");
  await expect(row).toContainText("înăuntru");

  const inside = gd.locator(".visit", { hasText: visitor });
  await inside.getByRole("button", { name: "Ieșire", exact: true }).click();
  const confirm = gd.getByRole("button", { name: /Confirmă ieșirea/ });
  await expect(confirm).toBeDisabled(); // a car leaves with plate and cargo space photos
  await gd.locator(".photo-input input[type=file]").nth(0).setInputFiles(PNG);
  await gd.locator(".photo-input input[type=file]").nth(1).setInputFiles(PNG);
  await confirm.click();
  await expect(gd.getByText(`${visitor} a ieșit.`)).toBeVisible();

  // the plate's history is one search away
  await ap.goto("/cautare");
  await ap.getByRole("searchbox").fill("b-55-viz");
  await expect(ap.getByText(/Istoricul mașinii B-55-VIZ/)).toBeVisible();
  await expect(ap.locator(".listitem", { hasText: visitor }).first()).toContainText("A ieșit");

  // management was told about the entry and the exit, without anyone having to call
  await ap.goto("/notificari");
  await expect(ap.getByText(new RegExp(`Intrare: ${visitor}`)).first()).toBeVisible();
  await expect(ap.getByText(new RegExp(`Ieșire: ${visitor}`)).first()).toBeVisible();

  // next time the visitor is found by name and no new ID card photo is needed
  await gd.getByRole("button", { name: /Intrare vizitator/ }).click();
  await gd.locator("#gname").fill(visitor.slice(0, 12));
  await gd.locator(".listitem", { hasText: visitor }).first().click();
  await expect(gd.getByText("A mai fost aici: nu mai trebuie poză la buletin.")).toBeVisible();
  await next.click();
  await expect(gd.getByRole("button", { name: /Cu mașina/ })).toBeVisible();
  await gd.getByRole("button", { name: /Pe jos/ }).click();
  await next.click();
  await gd.getByRole("button", { name: /Înregistrează intrarea/ }).click();
  await expect(gd.getByText(`${visitor} a intrat.`)).toBeVisible();
  await expect(gd.locator(".visit", { hasText: visitor }).locator(".photos")).toHaveText("0");
});

test("goods truck: the guard confirms only plate and seal", async ({ browser }, info) => {
  const plate = info.project.name.includes("iphone") ? "IF 10 IPH" : "IF 10 AND";
  const gd = await as(browser, info, "demo.paza");
  await gd.goto("/poarta");
  await gd.getByRole("button", { name: /Intrare camion marfă/ }).click();
  await gd.locator("#gseal").fill("sg-e2e-1");
  await gd.locator("#gplate").fill(plate);
  await gd.locator(".photo-input input[type=file]").nth(0).setInputFiles(PNG);
  await gd.getByRole("button", { name: /Înregistrează intrarea/ }).click();
  const reg = plate.replace(/\W/g, "");
  const card = gd.locator(".visit", { hasText: reg });
  await expect(card).toContainText("SG-E2E-1");
  await card.getByRole("button", { name: "Ieșire", exact: true }).click();
  await gd.locator("#gsealo").fill("SG-E2E-2");
  await gd.locator(".photo-input input[type=file]").nth(0).setInputFiles(PNG);
  await gd.locator(".photo-input input[type=file]").nth(1).setInputFiles(PNG);
  await gd.getByRole("button", { name: /Confirmă ieșirea/ }).click();
  await expect(gd.getByText(`${reg} a ieșit.`)).toBeVisible();
});

test("property removal goes at once and is checked at the gate", async ({ browser }, info) => {
  const what = `Laptop fictiv ${info.project.name}`;
  const lm = await as(browser, info, "demo.logistica");
  await lm.goto("/iesiri/nou");
  await lm.locator("#rr").fill("Trimis la service (test fictiv).");
  await lm.locator("#ri0").fill(what);
  await lm.locator(".photo-input input[type=file]").setInputFiles(PNG);
  await lm.getByRole("button", { name: "Trimite", exact: true }).click();
  await expect(lm.getByText("Cererea a fost trimisă.")).toBeVisible();
  await expect(lm.getByText(/automat/)).toBeVisible(); // no approver needed; the audit shows it
  const url = lm.url();

  const gd = await as(browser, info, "demo.paza");
  await gd.goto(url);
  await expect(gd.getByText(what)).toBeVisible();
  await gd.locator(".photo-input input[type=file]").setInputFiles(PNG);
  await gd.getByText("Corespund", { exact: true }).click();
  await gd.getByRole("button", { name: "Confirmă verificarea" }).click();
  await expect(gd.getByText("Bunurile pot ieși. Cererea este finalizată.")).toBeVisible();
  await expect(gd.locator(".badge", { hasText: "Ieșită" })).toBeVisible();
});

test("a plate typed at the gate finds who is inside, or starts the entry with it filled in", async ({ browser }, info) => {
  const plate = info.project.name.includes("iphone") ? "CT 77 IPH" : "CT 77 AND";
  const reg = plate.replace(/\W/g, "");
  const gd = await as(browser, info, "demo.paza");
  await gd.goto("/poarta");
  await gd.getByRole("button", { name: /Scanează la intrare/ }).click();
  await gd.locator("#gfind").fill(plate);
  await gd.getByRole("button", { name: /Intrare camion marfă/ }).click();
  await expect(gd.locator("#gplate")).toHaveValue(reg);
  await gd.locator(".photo-input input[type=file]").nth(0).setInputFiles(PNG);
  await gd.getByRole("button", { name: /Înregistrează intrarea/ }).click();
  await expect(gd.locator(".visit", { hasText: reg })).toBeVisible();
  await gd.getByRole("button", { name: /Scanează la intrare/ }).click();
  await gd.locator("#gfind").fill(plate.toLowerCase());
  await gd.getByRole("button", { name: "Ieșire", exact: true }).click();
  await expect(gd.getByRole("heading", { name: `Ieșire: ${reg}` })).toBeVisible();
});
