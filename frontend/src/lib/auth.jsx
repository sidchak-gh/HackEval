import { useCallback, useEffect, useState } from "react";
import { Navigate, useLocation } from "react-router-dom";
import api, { TOKEN_KEY } from "@/utils/api";
import { AuthContext, homeFor, useAuth } from "./session";

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  // With no saved token there's nothing to check, so we're ready at once.
  const [ready, setReady] = useState(() => !localStorage.getItem(TOKEN_KEY));

  useEffect(() => {
    if (!localStorage.getItem(TOKEN_KEY)) return;
    api
      .get("/auth/me")
      .then((res) => setUser(res.data))
      .catch(() => localStorage.removeItem(TOKEN_KEY))
      .finally(() => setReady(true));
  }, []);

  const start = useCallback((data) => {
    localStorage.setItem(TOKEN_KEY, data.access_token);
    setUser(data.user);
    return data.user;
  }, []);

  const login = useCallback(
    async (email, password) => start((await api.post("/auth/login", { email, password })).data),
    [start],
  );

  const signup = useCallback(async (form) => start((await api.post("/auth/signup", form)).data), [start]);

  const logout = useCallback(() => {
    localStorage.removeItem(TOKEN_KEY);
    setUser(null);
  }, []);

  return <AuthContext.Provider value={{ user, ready, login, signup, logout }}>{children}</AuthContext.Provider>;
}

/** Only render children for a logged-in user with the given role. */
export function RequireRole({ role, children }) {
  const { user, ready } = useAuth();
  const location = useLocation();
  if (!ready) return null;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (role && user.role !== role) return <Navigate to={homeFor(user)} replace />;
  return children;
}
