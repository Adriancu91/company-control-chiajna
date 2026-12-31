import { describe, expect, it } from "vitest";
import { pathFromCode } from "../pages/GateFind";

describe("QR codes read at the gate", () => {
  it("opens our own labels, whatever address they were printed under", () => {
    expect(pathFromCode("https://old.example/stoc/cod/LOT-2026-0001")).toBe("/stoc/cod/LOT-2026-0001");
  });
  it("never follows other links", () => {
    expect(pathFromCode("https://evil.example/admin/utilizatori")).toBeNull();
    expect(pathFromCode("https://evil.example/stoc/../admin")).toBeNull();
    expect(pathFromCode("B 123 ABC")).toBeNull();
  });
});
