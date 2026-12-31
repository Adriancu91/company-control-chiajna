import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { ApiError, get, post, refreshSession, setAccessToken, setSessionLostHandler } from "../api/client";
import type { Me, TokenOut } from "../api/types";
import { setLanguage } from "../i18n";

type LoginResult = { mfaToken: string } | { ok: true };

interface AuthState {
  user: Me | null;
  ready: boolean;
  login: (username: string, password: string) => Promise<LoginResult>;
  verifyMfa: (mfaToken: string, code: string) => Promise<void>;
  logout: () => Promise<void>;
  reload: () => Promise<void>;
  setUser: (u: Me) => void;
  can: (perm: string) => boolean;
}

const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUserState] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);

  const setUser = useCallback((u: Me | null) => {
    setUserState(u);
    if (u) setLanguage(u.language);
  }, []);

  const accept = useCallback(
    (t: TokenOut) => {
      setAccessToken(t.access_token);
      setUser(t.user);
    },
    [setUser],
  );

  useEffect(() => {
    setSessionLostHandler(() => setUserState(null));
    refreshSession()
      .then((t) => t && accept(t))
      .catch(() => undefined)
      .finally(() => setReady(true));
  }, [accept]);

  const login = useCallback(
    async (username: string, password: string): Promise<LoginResult> => {
      const t = await post<TokenOut>("/auth/login", { username, password });
      if (t.mfa_required && t.mfa_token) return { mfaToken: t.mfa_token };
      accept(t);
      return { ok: true };
    },
    [accept],
  );

  const verifyMfa = useCallback(
    async (mfaToken: string, code: string) => {
      accept(await post<TokenOut>("/auth/mfa/verify", { mfa_token: mfaToken, code }));
    },
    [accept],
  );

  const logout = useCallback(async () => {
    try {
      await post("/auth/logout");
    } catch (e) {
      if (!(e instanceof ApiError)) throw e;
    }
    setAccessToken(null);
    setUserState(null);
  }, []);

  const reload = useCallback(async () => {
    setUser(await get<Me>("/auth/me"));
  }, [setUser]);

  const value = useMemo<AuthState>(
    () => ({
      user,
      ready,
      login,
      verifyMfa,
      logout,
      reload,
      setUser,
      can: (perm: string) => !!user?.permissions.includes(perm),
    }),
    [user, ready, login, verifyMfa, logout, reload, setUser],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth outside AuthProvider");
  return v;
}
