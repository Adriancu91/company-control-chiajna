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
  await expect(gd.getByRole("button", { name: "Încep tura" })).toBeDisabled();
  await gd.getByLabel("Am citit predarea").check();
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

test("visitor enters, the person visited authorizes, the visitor leaves", async ({ browser }, info) => {
  const visitor = `Vizitator ${info.project.name.includes("iphone") ? "Iphone" : "Android"} Test`;
  const gd = await as(browser, info, "demo.paza");
  await gd.goto("/poarta");
  await gd.getByRole("button", { name: /Intrare vizitator/ }).click();
  await gd.locator("#vn").fill(visitor);
  await gd.locator("#vc").fill("Firma Fictivă SRL");
  await gd.locator("#vp").selectOption({ label: "Întâlnire" });
  await expect(gd.getByRole("button", { name: "Înregistrează intrarea" })).toBeDisabled(); // host required
  await gd.locator("#vh").selectOption({ label: "Radu Recepție" });
  await gd.getByRole("button", { name: "Înregistrează intrarea" }).click();
  await expect(gd.getByText(`${visitor} a intrat și așteaptă autorizarea persoanei vizitate.`)).toBeVisible();

  const rc = await as(browser, info, "demo.receptie");
  const card = rc.locator(".visit", { hasText: visitor });
  await card.getByRole("button", { name: "Autorizează" }).click();
  await expect(card).toHaveCount(0);

  await gd.reload();
  const inside = gd.locator(".visit", { hasText: visitor });
  await expect(inside.locator(".badge", { hasText: "Autorizat" })).toBeVisible();
  await inside.getByRole("button", { name: "Ieșire" }).click();
  await expect(gd.getByText(`${visitor} a ieșit.`)).toBeVisible();
});

test("property removal is approved by someone else and checked at the gate", async ({ browser }, info) => {
  const what = `Laptop fictiv ${info.project.name}`;
  const lm = await as(browser, info, "demo.logistica");
  await lm.goto("/iesiri/nou");
  await lm.locator("#rr").fill("Trimis la service (test fictiv).");
  await lm.locator("#ri0").fill(what);
  await lm.locator(".photo-input input[type=file]").setInputFiles(PNG);
  await lm.getByRole("button", { name: "Trimite spre aprobare" }).click();
  await expect(lm.getByText("Cererea a fost trimisă spre aprobare.")).toBeVisible();
  await expect(lm.getByRole("button", { name: "Aprobă" })).toHaveCount(0); // not your own
  const url = lm.url();

  const ap = await as(browser, info, "demo.aprobator");
  await ap.goto(url);
  await ap.getByRole("button", { name: "Aprobă" }).click();
  await expect(ap.getByText("Ieșirea a fost aprobată.")).toBeVisible();

  const gd = await as(browser, info, "demo.paza");
  await gd.goto(url);
  await expect(gd.getByText(what)).toBeVisible();
  await gd.locator(".photo-input input[type=file]").setInputFiles(PNG);
  await gd.getByText("Corespund", { exact: true }).click();
  await gd.getByRole("button", { name: "Confirmă verificarea" }).click();
  await expect(gd.getByText("Bunurile pot ieși. Cererea este finalizată.")).toBeVisible();
  await expect(gd.locator(".badge", { hasText: "Ieșită" })).toBeVisible();
});
