import { useEffect, useState } from "react";
import { MotionConfig } from "motion/react";
import { AdminApp } from "@/components/app/AdminApp";
import { AdminSetupPage, AuthPage } from "@/components/app/AuthPage";
import { OwnerApp } from "@/components/app/OwnerApp";
import { DoodleFooter } from "@/components/ui/doodle-footer";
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

function Website() {
  const path = window.location.pathname.replace(/\/$/, "") || "/";
  const needsUser = path in PROTECTED || AUTH_PAGES.includes(path);
  const [user, setUser] = useState<User | null>(null);
  const [checked, setChecked] = useState(!needsUser);

  useEffect(() => {
    document.title = TITLES[path] ? `${TITLES[path]} | StockQL` : "StockQL | Ask your shop's sales data";
  }, [path]);

  useEffect(() => {
    if (!needsUser) return;
    api<User>("/api/auth/me")
      .then(setUser)
      .catch(() => setUser(null))
      .finally(() => setChecked(true));
  }, [needsUser]);

  useEffect(() => {
    if (!checked || !needsUser) return;
    const home = user?.role === "admin" ? "/admin" : "/app";
    if (!user && path in PROTECTED) window.location.replace(PROTECTED[path]);
    else if (user && path !== home) window.location.replace(home);
  }, [checked, needsUser, path, user]);

  if (!checked) return <p role="status" className="grid min-h-dvh place-items-center text-sm">Loading...</p>;
  if (path === LOGINS.owner.href && !user) return <AuthPage mode="login" portal="owner" />;
  if (path === LOGINS.admin.href && !user) return <AuthPage mode="login" portal="admin" />;
  if (path === "/signup" && !user) return <AuthPage mode="signup" portal="owner" />;
  if (path === "/setup" && !user) return <AdminSetupPage />;
  if (path === "/app" && user?.role === "owner") return <OwnerApp user={user} />;
  if (path === "/admin" && user?.role === "admin") return <AdminApp user={user} />;
  if (needsUser) return <p role="status" className="grid min-h-dvh place-items-center text-sm">Loading...</p>;
  return (
    <>
      <StockQLHero />
      <LandingSections />
      <DoodleFooter />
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
