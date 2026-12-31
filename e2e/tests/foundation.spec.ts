import { expect, test, type Page } from "@playwright/test";

// FICTIONAL demo accounts created by `python -m app.seed demo` (password from CCC_DEMO_PASSWORD).
const DEMO_PASSWORD = process.env.CCC_DEMO_PASSWORD ?? "Demo-Parola-2027";

async function login(page: Page, username: string, password = DEMO_PASSWORD) {
  await page.goto("/");
  await page.getByLabel("Utilizator").fill(username);
  await page.getByLabel("Parolă").fill(password);
  await page.getByRole("button", { name: "Intră" }).click();
}

async function loginOk(page: Page, username: string, password = DEMO_PASSWORD) {
  await login(page, username, password);
  await expect(page.getByRole("heading", { name: /^Bună,/ })).toBeVisible();
}

test("admin signs in and sees administration", async ({ page }) => {
  await login(page, "demo.admin");
  await expect(page.getByRole("heading", { name: /Bună, Andrei Demo/ })).toBeVisible();
  await page.getByRole("button", { name: "Meniu" }).click();
  await page.getByRole("banner").getByRole("link", { name: "Admin" }).click();
  await expect(page.getByRole("link", { name: /Utilizatori/ })).toBeVisible();
  await expect(page.getByRole("link", { name: /Audit/ })).toBeVisible();
});

test("wrong password shows a Romanian error", async ({ page }) => {
  await login(page, "demo.sofer", "Gresit-Parola-1");
  await expect(page.getByText("Utilizator sau parolă greșită.")).toBeVisible();
});

test("driver sees no administration", async ({ page }) => {
  await login(page, "demo.sofer");
  await expect(page.getByRole("heading", { name: /Bună, Sorin/ })).toBeVisible();
  await page.getByRole("button", { name: "Meniu" }).click();
  await expect(page.getByRole("link", { name: "Profil" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Admin" })).toHaveCount(0);
  await page.goto("/admin/utilizatori");
  await expect(page).toHaveURL(/\/$/);
});

test("admin creates a user who must change the temporary password", async ({ page, browser }, info) => {
  const username = `test.${info.project.name.replace(/\W/g, "")}.${Date.now()}`;
  await loginOk(page, "demo.admin");
  await page.goto("/admin/utilizatori/nou");
  await page.getByLabel("Utilizator").fill(username);
  await page.getByLabel("Nume complet").fill("Utilizator Fictiv");
  await page.getByLabel("Șofer").check();
  await page.getByLabel("Parolă temporară").fill("Temp-Parola-2027");
  await page.getByRole("button", { name: "Creează" }).click();
  await expect(page.getByRole("heading", { name: "Utilizator Fictiv" })).toBeVisible();
  await expect(page.getByText("Trebuie să schimbe parola")).toBeVisible();

  const ctx = await browser.newContext({ ...info.project.use });
  const p2 = await ctx.newPage();
  await login(p2, username, "Temp-Parola-2027");
  await expect(p2.getByText("Pentru siguranță, schimbă parola temporară")).toBeVisible();
  await p2.getByLabel("Parola actuală").fill("Temp-Parola-2027");
  await p2.getByLabel("Parola nouă", { exact: true }).fill("Noua-Parola-2027");
  await p2.getByLabel("Repetă parola nouă").fill("Noua-Parola-2027");
  await p2.getByRole("button", { name: "Salvează" }).click();
  await expect(p2.getByRole("heading", { name: /Bună, Utilizator Fictiv/ })).toBeVisible();
  await ctx.close();

  await page.goto("/audit");
  await expect(page.getByText("a creat un cont").first()).toBeVisible();
  await page.getByRole("button", { name: "Verifică integritatea" }).click();
  await expect(page.getByText("Lanțul de audit este intact.")).toBeVisible();
});

test("session survives a page reload (refresh cookie)", async ({ page }) => {
  await login(page, "demo.aprobator");
  await expect(page.getByRole("heading", { name: /Bună, Ana/ })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: /Bună, Ana/ })).toBeVisible();
});

test("language switch to English", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "EN" }).click();
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
  await page.getByRole("button", { name: "RO" }).click();
});

test("PWA manifest and service worker are served", async ({ request }) => {
  const m = await request.get("/manifest.webmanifest");
  expect(m.ok()).toBeTruthy();
  const manifest = await m.json();
  expect(manifest.display).toBe("standalone");
  expect((await request.get("/sw.js")).ok()).toBeTruthy();
});
