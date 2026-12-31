import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { del, get, patch, post } from "../api/client";
import type { PermissionOut, RoleOut } from "../api/types";
import { Alert, Loading, useErrorText } from "../components/ui";
import { groupByModule } from "./UserDetailPage";
import { roleLabel } from "./UsersPage";

export default function RolesPage() {
  const { t, i18n } = useTranslation();
  const errText = useErrorText();
  const [roles, setRoles] = useState<RoleOut[] | null>(null);
  const [perms, setPerms] = useState<PermissionOut[]>([]);
  const [openId, setOpenId] = useState<string | null>(null);
  const [draft, setDraft] = useState<string[]>([]);
  const [msg, setMsg] = useState({ error: "", ok: "" });
  const [newRole, setNewRole] = useState({ code: "", name_ro: "", name_en: "" });

  const load = () =>
    Promise.all([get<RoleOut[]>("/roles"), get<PermissionOut[]>("/permissions")])
      .then(([r, p]) => { setRoles(r); setPerms(p); })
      .catch((e) => setMsg({ error: errText(e), ok: "" }));
  useEffect(() => { void load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const groups = useMemo(() => groupByModule(perms), [perms]);

  async function act(fn: () => Promise<unknown>, okText: string) {
    setMsg({ error: "", ok: "" });
    try {
      await fn();
      await load();
      setMsg({ error: "", ok: okText });
    } catch (e) {
      setMsg({ error: errText(e), ok: "" });
    }
  }

  if (!roles) return <Loading />;
  const desc = (p: PermissionOut) => (i18n.language === "en" ? p.description_en : p.description_ro);

  return (
    <>
      <h1>{t("roles.title")}</h1>
      <Alert kind="error">{msg.error}</Alert>
      <Alert kind="success">{msg.ok}</Alert>
      <div className="list">
        {roles.map((r) => (
          <div key={r.id} className="card" style={{ marginBottom: 0 }}>
            <button className="row" style={{ all: "unset", cursor: "pointer", display: "flex", width: "100%", justifyContent: "space-between" }}
              onClick={() => { setOpenId(openId === r.id ? null : r.id); setDraft(r.permissions); }}>
              <span>
                <strong>{roleLabel(r, i18n.language)}</strong>
                <span className="muted small"> · {t("roles.usersCount", { count: r.user_count })} · {r.permissions.length} {t("roles.permissions").toLowerCase()}</span>
              </span>
              {r.is_system && <span className="badge">{t("roles.system")}</span>}
            </button>
            {openId === r.id && (
              <div style={{ marginTop: ".8rem" }}>
                {groups.map(([mod, list]) => (
                  <div key={mod} className="perm-group">
                    <h3>{t(`modules.${mod}`, mod)}</h3>
                    {list.map((p) => (
                      <label key={p.code} className="check">
                        <input type="checkbox" checked={draft.includes(p.code)}
                          onChange={(e) => setDraft(e.target.checked ? [...draft, p.code] : draft.filter((c) => c !== p.code))} />
                        {desc(p)} <span className="muted small">({p.code})</span>
                      </label>
                    ))}
                  </div>
                ))}
                <div className="actions">
                  <button className="btn small" onClick={() => act(() => patch(`/roles/${r.id}`, { permissions: draft, version: r.version }), t("roles.saved"))}>
                    {t("common.save")}
                  </button>
                  {!r.is_system && (
                    <button className="btn danger small" onClick={() => act(() => del(`/roles/${r.id}`), t("roles.saved"))}>
                      {t("common.delete")}
                    </button>
                  )}
                </div>
              </div>
            )}
          </div>
        ))}
      </div>
      <div className="card" style={{ marginTop: "1rem" }}>
        <h2 style={{ marginTop: 0 }}>{t("roles.new")}</h2>
        <label htmlFor="rc">{t("roles.code")}</label>
        <input id="rc" value={newRole.code} placeholder="ex: sef_tura" autoCapitalize="none"
          onChange={(e) => setNewRole({ ...newRole, code: e.target.value.toLowerCase() })} />
        <label htmlFor="rnr">{t("roles.nameRo")}</label>
        <input id="rnr" value={newRole.name_ro} onChange={(e) => setNewRole({ ...newRole, name_ro: e.target.value })} />
        <label htmlFor="rne">{t("roles.nameEn")}</label>
        <input id="rne" value={newRole.name_en} onChange={(e) => setNewRole({ ...newRole, name_en: e.target.value })} />
        <div className="actions">
          <button className="btn small" disabled={!newRole.code || !newRole.name_ro || !newRole.name_en}
            onClick={() => act(() => post("/roles", { ...newRole, permissions: [] }), t("roles.saved")).then(() => setNewRole({ code: "", name_ro: "", name_en: "" }))}>
            {t("common.create")}
          </button>
        </div>
      </div>
    </>
  );
}
