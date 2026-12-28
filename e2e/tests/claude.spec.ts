import { createHash, randomBytes } from "node:crypto";
import { expect, test } from "@playwright/test";

// The administrator links their own Claude app. Claude itself is played by the test: it reads the
// discovery documents, sends the person to the consent page and then asks questions.
// FICTIONAL demo data only.
const DEMO_PASSWORD = process.env.CCC_DEMO_PASSWORD ?? "Demo-Parola-2027";
const CALLBACK = "https://claude.ai/api/mcp/auth_callback";

test("admin allows Claude, Claude reads the stock, admin disconnects it", async ({ page, request }) => {
  const refused = await request.post("/api/mcp", { data: { jsonrpc: "2.0", id: 1, method: "initialize" } });
  expect(refused.status()).toBe(401);
  expect(refused.headers()["www-authenticate"]).toContain("/.well-known/oauth-protected-resource/api/mcp");
  const resource = await (await request.get("/.well-known/oauth-protected-resource/api/mcp")).json();
  const meta = await (await request.get("/.well-known/oauth-authorization-server")).json();
  expect(meta.issuer).toBe(resource.authorization_servers[0]);
  const reg = await request.post(new URL(meta.registration_endpoint).pathname, { data: { redirect_uris: [CALLBACK] } });
  const { client_id } = await reg.json();

  const verifier = randomBytes(48).toString("base64url");
  const query = new URLSearchParams({
    response_type: "code", client_id, redirect_uri: CALLBACK, state: "abc", resource: resource.resource,
    code_challenge: createHash("sha256").update(verifier).digest("base64url"), code_challenge_method: "S256",
  });
  await page.route("https://claude.ai/**", (r) => r.fulfill({ contentType: "text/html", body: "<h1>Claude</h1>" }));
  await page.goto(`${new URL(meta.authorization_endpoint).pathname}?${query}`);
  await page.getByLabel("Utilizator").fill("demo.admin");
  await page.getByLabel("Parolă").fill(DEMO_PASSWORD);
  await page.getByRole("button", { name: "Intră" }).click();
  await expect(page.getByRole("heading", { name: "Claude cere acces" })).toBeVisible();
  await page.getByRole("button", { name: "Permite" }).click();
  await expect(page.getByRole("heading", { name: "Claude", exact: true })).toBeVisible();
  const back = new URL(page.url());
  expect(back.searchParams.get("state")).toBe("abc");

  const tok = await request.post(new URL(meta.token_endpoint).pathname, {
    form: { grant_type: "authorization_code", client_id, code: back.searchParams.get("code")!, redirect_uri: CALLBACK, code_verifier: verifier },
  });
  const { access_token } = await tok.json();
  const ask = (name: string) => request.post("/api/mcp", {
    headers: { Authorization: `Bearer ${access_token}` },
    data: { jsonrpc: "2.0", id: 2, method: "tools/call", params: { name, arguments: {} } },
  });
  const answer = (await (await ask("stoc")).json()).result;
  expect(answer.isError).toBe(false);
  expect(JSON.parse(answer.content[0].text)).toHaveProperty("total_kg");

  await page.goto("/profil");
  const card = page.locator("#claude");
  await expect(card.getByText("Conectat", { exact: true })).toBeVisible();
  // only this test's own connection: the other phone's test runs at the same time
  const { sid } = JSON.parse(Buffer.from(access_token.split(".")[1], "base64url").toString());
  const mine = card.locator(`[data-connection="${sid}"]`);
  await mine.getByRole("button", { name: "Deconectează" }).click();
  await expect(mine).toHaveCount(0);
  expect((await ask("stoc")).status()).toBe(401);
});

test("a request that would send the code elsewhere is refused, and staff cannot connect Claude", async ({ page }) => {
  const q = (uri: string) => `/conector-claude?client_id=claude&redirect_uri=${encodeURIComponent(uri)}&code_challenge=x&code_challenge_method=S256`;
  await page.goto(q("https://evil.example/cb"));
  await page.getByLabel("Utilizator").fill("demo.receptie");
  await page.getByLabel("Parolă").fill(DEMO_PASSWORD);
  await page.getByRole("button", { name: "Intră" }).click();
  await expect(page.getByText(/nu este una validă de la Claude/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Permite" })).toHaveCount(0);
  await page.goto(q(CALLBACK));
  await expect(page.getByText("Doar un administrator poate conecta Claude.")).toBeVisible();
});
