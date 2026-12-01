// SPDX-FileCopyrightText: 2026 INDUSTRIA DE DISEÑO TEXTIL S.A. (INDITEX S.A.)
//
// SPDX-License-Identifier: Apache-2.0

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { ReactNode } from "react";
import type { User } from "oidc-client-ts";
import { useAuth as useOidcAuth } from "react-oidc-context";
import type { UserInfo } from "@/types";
import type { OperationRole, PanelRole } from "@/types/api";
import { AUTH } from "@/constants/auth";
import { getUserManager, isOidcEnabled, toUserInfo } from "@/services/auth";
import type { SigninState } from "@/services/auth";
import { getMe } from "@/services/core/admin";
import { getApiErrorMessage } from "@/services/api";
import { setAccessTokenProvider, UNAUTHORIZED_EVENT } from "@/services/token";

interface AuthContextValue {
  user: UserInfo | null;
  login: () => Promise<void>;
  logout: () => Promise<void>;
  isAuthenticated: boolean;
  isLoading: boolean;
  operationRole: OperationRole | null;
  panelRole: PanelRole | null;
  hasPanelAccess: boolean;
  isPanelAdmin: boolean;
  isAdmin: boolean;
  sessionExpired: boolean;
  authError: string | null;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function buildValue(
  user: UserInfo | null,
  isLoading: boolean,
  login: () => Promise<void>,
  logout: () => Promise<void>,
  sessionExpired: boolean,
  authError: string | null,
): AuthContextValue {
  const isPanelAdmin = user?.panelRole === "admin";
  return {
    user,
    login,
    logout,
    isAuthenticated: user !== null,
    isLoading,
    operationRole: user?.operationRole ?? null,
    panelRole: user?.panelRole ?? null,
    hasPanelAccess: user?.panelRole != null,
    isPanelAdmin,
    isAdmin: isPanelAdmin,
    sessionExpired,
    authError,
  };
}

/** Where the IdP round trip should land the user back. */
function currentSigninState(): SigninState {
  const path = window.location.pathname + window.location.search;
  return { returnTo: path.startsWith("/auth") ? "/home" : path };
}

/** OIDC mode: identity comes from the IdP token, roles from /users/me.
 *
 *  A stale access token is refreshed with the stored refresh token —
 *  on page load and before any request that would carry it — because
 *  oidc-client-ts only schedules its automatic renew for tokens still
 *  valid when loaded. Only when the refresh token cannot save the
 *  session does the user go back through the IdP, automatically. */
function OidcAuthProvider({ children }: Readonly<{ children: ReactNode }>) {
  const oidc = useOidcAuth();
  const { signinRedirect, signoutRedirect, removeUser } = oidc;
  const [user, setUser] = useState<UserInfo | null>(null);
  const [sessionExpired, setSessionExpired] = useState(false);
  const [meError, setMeError] = useState<string | null>(null);
  const [restore, setRestore] = useState<"pending" | "running" | "done">(
    "pending",
  );
  const userRef = useRef<User | null | undefined>(null);
  const renewing = useRef<Promise<User | null> | null>(null);
  const redirecting = useRef(false);

  useEffect(() => {
    userRef.current = oidc.user;
  }, [oidc.user]);

  /** Trade the refresh token for a fresh access token. Single-flight, so
   *  concurrent requests share one token call; null when there is no
   *  refresh token or the IdP refuses it. */
  const renew = useCallback((): Promise<User | null> => {
    renewing.current ??= (async () => {
      const userManager = getUserManager();
      const stored = await userManager.getUser();
      // Another tab may have refreshed the shared store already; reload
      // it raising UserLoaded so the React OIDC context adopts it too.
      if ((stored?.expires_in ?? 0) > AUTH.renewSkewSeconds) {
        const adopted = await userManager.getUser(true);
        userRef.current = adopted;
        return adopted;
      }
      if (!stored?.refresh_token) return null;
      try {
        const fresh = await userManager.signinSilent();
        userRef.current = fresh;
        return fresh;
      } catch (err) {
        console.warn("Access token refresh failed:", err);
        return null;
      }
    })().finally(() => {
      renewing.current = null;
    });
    return renewing.current;
  }, []);

  /** Send a stale session back through the IdP, whose SSO session
   *  normally returns the user without a prompt. False when that already
   *  happened moments ago, so a rejected token cannot loop forever. */
  const reauthenticate = useCallback(async (): Promise<boolean> => {
    if (redirecting.current) return true;
    const last = Number(sessionStorage.getItem(AUTH.reauthStorageKey) ?? 0);
    if (Date.now() - last < AUTH.reauthCooldownMs) return false;
    sessionStorage.setItem(AUTH.reauthStorageKey, String(Date.now()));
    redirecting.current = true;
    try {
      await getUserManager().signinRedirect({ state: currentSigninState() });
      return true;
    } catch (err) {
      console.error("Automatic re-authentication failed:", err);
      redirecting.current = false;
      return false;
    }
  }, []);

  useEffect(() => {
    setAccessTokenProvider(async () => {
      const current = userRef.current;
      if (!current) return null;
      const secondsLeft = current.expires_in;
      if (secondsLeft === undefined || secondsLeft > AUTH.renewSkewSeconds) {
        return current.access_token;
      }
      return (await renew())?.access_token ?? null;
    });
    return () => setAccessTokenProvider(null);
  }, [renew]);

  // Page load with an expired stored user: refresh it before deciding the
  // user is signed out, instead of showing the sign-in view.
  useEffect(() => {
    if (oidc.isLoading || restore !== "pending") return;
    if (!oidc.user?.expired) {
      setRestore("done");
      return;
    }
    setRestore("running");
    void (async () => {
      if (await renew()) {
        setRestore("done");
        return;
      }
      if (await reauthenticate()) return;
      setSessionExpired(true);
      setRestore("done");
    })();
  }, [oidc.isLoading, oidc.user, restore, renew, reauthenticate]);

  useEffect(() => {
    if (!oidc.isAuthenticated) {
      setUser(null);
      return;
    }
    let cancelled = false;
    getMe()
      .then((me) => {
        if (cancelled) return;
        setUser(toUserInfo(me));
        setSessionExpired(false);
        setMeError(null);
      })
      .catch((err) => {
        if (cancelled) return;
        console.error("Failed to resolve the signed-in user:", err);
        setMeError(getApiErrorMessage(err));
        void removeUser();
      });
    return () => {
      cancelled = true;
    };
  }, [oidc.isAuthenticated, removeUser]);

  // The stored user is shared through localStorage, but each tab keeps its
  // own copy in memory: follow sign-in, refresh and sign-out from others.
  useEffect(() => {
    const userManager = getUserManager();
    const { authority, client_id } = userManager.settings;
    // "oidc." is the WebStorageStateStore default prefix.
    const userKey = `oidc.user:${authority}:${client_id}`;
    const onStorage = (event: StorageEvent) => {
      if (event.storageArea !== window.localStorage) return;
      if (event.key !== null && event.key !== userKey) return;
      if (event.key === null || event.newValue === null) {
        userRef.current = null;
        void removeUser();
      } else {
        void userManager.getUser(true);
      }
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, [removeUser]);

  useEffect(() => {
    // Tokens are refreshed before use, so a 401 means the backend rejects
    // the session itself: re-authenticate rather than strand the user.
    const onUnauthorized = () => {
      void (async () => {
        if (await reauthenticate()) return;
        setSessionExpired(true);
        setUser(null);
        await removeUser();
      })();
    };
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, [reauthenticate, removeUser]);

  const login = useCallback(async () => {
    setSessionExpired(false);
    setMeError(null);
    await signinRedirect({ state: currentSigninState() });
  }, [signinRedirect]);

  const logout = useCallback(async () => {
    setUser(null);
    try {
      await signoutRedirect();
    } catch {
      // IdP without an end_session_endpoint: local sign-out only.
      await removeUser();
    }
  }, [signoutRedirect, removeUser]);

  const isLoading =
    oidc.isLoading ||
    restore !== "done" ||
    (oidc.isAuthenticated && user === null);
  const authError = meError ?? oidc.error?.message ?? null;

  const value = useMemo(
    () => buildValue(user, isLoading, login, logout, sessionExpired, authError),
    [user, isLoading, login, logout, sessionExpired, authError],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

/** Dev mode (blank issuer): the backend resolves every call as the dev
 *  admin, so the SPA is authenticated as soon as /users/me answers. */
function DevAuthProvider({ children }: Readonly<{ children: ReactNode }>) {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [authError, setAuthError] = useState<string | null>(null);

  const login = useCallback(async () => {
    setIsLoading(true);
    setAuthError(null);
    try {
      const me = await getMe();
      setUser(toUserInfo(me));
    } catch (err) {
      setUser(null);
      setAuthError(getApiErrorMessage(err));
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void login();
  }, [login]);

  const logout = useCallback(async () => {
    setUser(null);
  }, []);

  const value = useMemo(
    () => buildValue(user, isLoading, login, logout, false, authError),
    [user, isLoading, login, logout, authError],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function AuthProvider({ children }: Readonly<{ children: ReactNode }>) {
  if (isOidcEnabled()) {
    return <OidcAuthProvider>{children}</OidcAuthProvider>;
  }
  return <DevAuthProvider>{children}</DevAuthProvider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}

export function Authenticated({ children }: Readonly<{ children: ReactNode }>) {
  const { user } = useAuth();
  return user ? <>{children}</> : null;
}

export function Unauthenticated({
  children,
}: Readonly<{ children: ReactNode }>) {
  const { user } = useAuth();
  return user ? null : <>{children}</>;
}
