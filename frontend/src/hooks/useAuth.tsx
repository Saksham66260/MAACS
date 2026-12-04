import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, onUnauthorized, session } from "@/services/api";
import type { User } from "@/types";

interface AuthState {
  user: User | null;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, fullName: string, password: string) => Promise<void>;
  logout: () => void;
  hasRole: (...roles: User["role"][]) => boolean;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(() => (session.token ? session.user : null));

  useEffect(() => onUnauthorized(() => setUser(null)), []);

  useEffect(() => {
    if (!session.token) return;
    api
      .me()
      .then((fresh) => {
        session.updateUser(fresh);
        setUser(fresh);
      })
      .catch(() => undefined);
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const response = await api.login(email, password);
    session.save(response.access_token, response.user);
    setUser(response.user);
  }, []);

  const register = useCallback(async (email: string, fullName: string, password: string) => {
    const response = await api.register({ email, full_name: fullName, password });
    session.save(response.access_token, response.user);
    setUser(response.user);
  }, []);

  const logout = useCallback(() => {
    session.clear();
    setUser(null);
  }, []);

  const hasRole = useCallback((...roles: User["role"][]) => !!user && roles.includes(user.role), [user]);

  const value = useMemo(() => ({ user, login, register, logout, hasRole }), [user, login, register, logout, hasRole]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}
