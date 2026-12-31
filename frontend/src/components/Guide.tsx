import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import { Icon } from "./Icon";

/** What each job does in the app, in three pictures-and-words steps. Shown once, can be reopened. */
const GUIDES = [
  { key: "gate", perm: "visitor.register", mod: "gate", icons: ["gate", "camera", "car"] },
  { key: "reception", perm: "reception.manage", mod: "reception", icons: ["scale", "list", "file"] },
  { key: "treatment", perm: "treatment.operate", mod: "treatment", icons: ["wrench", "recycle", "done"] },
  { key: "manager", perm: "site.read", mod: "site", icons: ["live", "bell", "chart"] },
] as const;

const seenKey = (id: string) => `ccc.guide.seen.${id}`;

export function useGuide() {
  const { user } = useAuth();
  const [open, setOpen] = useState(() => !!user && !localStorage.getItem(seenKey(user.id)));
  const close = () => { if (user) localStorage.setItem(seenKey(user.id), "1"); setOpen(false); };
  return { open, show: () => setOpen(true), close };
}

export function Guide({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const { can } = useAuth();
  const mine = GUIDES.filter((g) => can(g.perm)).slice(0, 2);
  if (mine.length === 0) return null;
  return (
    <section className="guide card" aria-label={t("guide.title")}>
      <div className="row-between"><h2 style={{ margin: 0 }}><Icon n="hand" /> {t("guide.title")}</h2></div>
      <p className="muted small">{t("guide.intro")}</p>
      {mine.map((g) => (
        <div key={g.key} data-mod={g.mod} className="guide-part">
          <h3>{t(`guide.${g.key}.title`)}</h3>
          <ol className="guide-steps">
            {g.icons.map((ic, i) => (
              <li key={i}><span className="guide-ic" aria-hidden><Icon n={ic} /></span><span><b>{i + 1}.</b> {t(`guide.${g.key}.s${i + 1}`)}</span></li>
            ))}
          </ol>
        </div>
      ))}
      <button className="btn block bignext" onClick={onClose}><Icon n="thumb" /> {t("guide.ok")}</button>
    </section>
  );
}
