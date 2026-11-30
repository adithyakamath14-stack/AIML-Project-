import { useEffect, useState } from "react";
import { MotionConfig } from "motion/react";
import { AdminApp } from "@/components/app/AdminApp";
import { AdminSetupPage, AuthPage } from "@/components/app/AuthPage";
import { OwnerApp } from "@/components/app/OwnerApp";
import { LandingSections } from "@/components/ui/landing-sections";
import { StockQLHero } from "@/components/ui/stockql-hero";
import { LOGINS } from "@/config/site";
import { api, type User } from "@/lib/api";

const PROTECTED: Record<string, string> = { "/app": LOGINS.owner.href, "/admin": LOGINS.admin.href };
const AUTH_PAGES = [LOGINS.owner.href, LOGINS.admin.href, "/signup", "/setup"];
const TITLES: Record<string, string> = {
  [LOGINS.owner.href]: LOGINS.owner.label,
  [LOGINS.admin.href]: LOGINS.admin.label,
  "/signup": "Create shop account",
  "/setup": "Admin setup",
  "/app": "Your shop",
  "/admin": "Admin dashboard",
};
const currentPath = () => window.location.pathname.replace(/\/$/, "") || "/";

/**
 * A login lasts only while the dashboard stays open. Loading any login or dashboard page (a reload, a typed address,
 * coming back later) ends the old session first and shows a login page. After logging in, the dashboard is shown
 * without loading the page again.
 */
function Website() {
  const [path, setPath] = useState(currentPath);
  const [loadedAt] = useState(currentPath);
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(() => !(loadedAt in PROTECTED || AUTH_PAGES.includes(loadedAt)));

  useEffect(() => {
    document.title = TITLES[path] ? `${TITLES[path]} | StockQL` : "StockQL | Ask your shop's sales data";
  }, [path]);

  useEffect(() => {
    if (!(loadedAt in PROTECTED || AUTH_PAGES.includes(loadedAt))) return;
    api("/api/auth/logout", { method: "POST" })
      .catch(() => undefined)
      .finally(() => {
        if (loadedAt in PROTECTED) window.location.replace(PROTECTED[loadedAt]);
        else setReady(true);
      });
  }, [loadedAt]);

  // the Back button can bring back a saved copy of a page without loading it; load it properly so the login appears
  useEffect(() => {
    const restored = (event: PageTransitionEvent) => {
      if (event.persisted) window.location.reload();
    };
    window.addEventListener("pageshow", restored);
    return () => window.removeEventListener("pageshow", restored);
  }, []);

  const signIn = (next: User) => {
    const home = next.role === "admin" ? "/admin" : "/app";
    window.history.replaceState(null, "", home);
    setUser(next);
    setPath(home);
    window.scrollTo(0, 0);
  };

  if (user?.role === "owner") return <OwnerApp user={user} />;
  if (user?.role === "admin") return <AdminApp user={user} />;
  if (!ready) return <p role="status" className="grid min-h-dvh place-items-center text-sm">Loading...</p>;
  if (path === LOGINS.owner.href) return <AuthPage mode="login" portal="owner" onSignIn={signIn} />;
  if (path === LOGINS.admin.href) return <AuthPage mode="login" portal="admin" onSignIn={signIn} />;
  if (path === "/signup") return <AuthPage mode="signup" portal="owner" onSignIn={signIn} />;
  if (path === "/setup") return <AdminSetupPage onSignIn={signIn} />;
  return (
    <>
      <StockQLHero />
      <LandingSections />
    </>
  );
}

export default function App() {
  return (
    <MotionConfig reducedMotion="user">
      <Website />
    </MotionConfig>
  );
}
