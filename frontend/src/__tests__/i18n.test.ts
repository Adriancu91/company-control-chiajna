import { describe, expect, it } from "vitest";
import en from "../i18n/en.json";
import ro from "../i18n/ro.json";

function keys(obj: Record<string, unknown>, prefix = ""): string[] {
  return Object.entries(obj).flatMap(([k, v]) =>
    v && typeof v === "object" ? keys(v as Record<string, unknown>, `${prefix}${k}.`) : [`${prefix}${k}`],
  );
}

describe("translations", () => {
  it("Romanian and English have exactly the same keys", () => {
    expect(keys(en).sort()).toEqual(keys(ro).sort());
  });
  it("no empty strings", () => {
    for (const k of keys(ro)) expect(k).toBeTruthy();
    const empty = (o: Record<string, unknown>): boolean =>
      Object.values(o).some((v) => (typeof v === "string" ? v.trim() === "" : empty(v as Record<string, unknown>)));
    expect(empty(ro)).toBe(false);
    expect(empty(en)).toBe(false);
  });
});
