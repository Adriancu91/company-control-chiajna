import { useEffect, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { ApiError } from "../api/client";
import { Icon, type IconName } from "./Icon";

export function useErrorText() {
  const { t, i18n } = useTranslation();
  return (e: unknown): string => {
    if (e instanceof ApiError) {
      if (e.code === "validation_error" && Array.isArray(e.extra.errors) && e.extra.errors.length) {
        // loc is like ["body", "lines", 1, "zone_id"]: name the field (and the line) in the user's language
        const where = (e.extra.errors as { loc?: unknown[] }[]).slice(0, 3).map((x) => {
          const loc = (x.loc ?? []).filter((p) => p !== "body");
          const parts: string[] = [];
          loc.forEach((p, n) => {
            if (typeof p === "number") parts.push(t("fields.line", { n: p + 1 }));
            else if (typeof loc[n + 1] !== "number" || n === loc.length - 1) {
              const k = `fields.${String(p)}`;
              parts.push(i18n.exists(k) ? t(k) : String(p));
            }
          });
          return parts.join(" · ");
        }).filter(Boolean);
        if (where.length) return t("errors.validation_fields", { fields: where.join("; ") });
      }
      const key = e.code === "network" ? "errors.network" : `errors.${e.code}`;
      const base = i18n.exists(key) ? t(key) : t("errors.generic");
      // name exactly what is missing, never a vague "fill in everything"
      if (Array.isArray(e.extra.missing) && e.extra.missing.length) {
        const names = (e.extra.missing as string[]).map((f) => (i18n.exists(`fields.${f}`) ? t(`fields.${f}`) : f));
        return `${base} ${t("errors.missingList", { list: names.join(", ") })}`;
      }
      return base;
    }
    return t("errors.generic");
  };
}

export function Alert({ kind, children }: { kind: "error" | "success" | "info"; children: ReactNode }) {
  if (!children) return null;
  return (
    <div className={`alert ${kind}`} role={kind === "error" ? "alert" : "status"}>
      {children}
    </div>
  );
}

export function useOnline() {
  const [online, setOnline] = useState(typeof navigator === "undefined" ? true : navigator.onLine);
  useEffect(() => {
    const up = () => setOnline(true);
    const down = () => setOnline(false);
    window.addEventListener("online", up);
    window.addEventListener("offline", down);
    return () => {
      window.removeEventListener("online", up);
      window.removeEventListener("offline", down);
    };
  }, []);
  return online;
}

export function formatDateTime(iso: string | null | undefined, lang: string) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(lang === "en" ? "en-GB" : "ro-RO", {
    timeZone: "Europe/Bucharest",
    dateStyle: "short",
    timeStyle: "medium",
  });
}

export function Loading() {
  const { t } = useTranslation();
  return <p className="muted">{t("common.loading")}</p>;
}

/** A friendly empty list: a big icon, what it means, and what to do next. */
export function Empty({ icon, text, hint, action }: { icon: IconName; text: string; hint?: string; action?: ReactNode }) {
  return (
    <div className="empty">
      <span className="empty-ic" aria-hidden><Icon n={icon} /></span>
      <strong>{text}</strong>
      {hint && <span className="muted">{hint}</span>}
      {action}
    </div>
  );
}
