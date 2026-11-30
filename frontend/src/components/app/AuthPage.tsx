import { useEffect, useId, useState, type FormEvent, type ReactNode } from "react";
import { ArrowLeft, ShieldCheck, Store } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { ExplodedStack } from "@/components/ui/stockql-hero";
import { LOGINS, STAGES } from "@/config/site";
import { api, errorText, type User } from "@/lib/api";
import { useStageCycle } from "@/lib/useStageCycle";
import { cn } from "@/lib/utils";
import { ErrorNote, Logo, PipelineStrip, PrimaryButton, riseIn } from "./shared";

type Portal = "owner" | "admin";

const inputClass = "mt-1 block h-11 w-full rounded-lg border border-(color:--brand-ink)/25 bg-white px-3 text-base transition-shadow focus:border-(color:--brand-accent) focus:ring-2 focus:ring-(color:--brand-accent)/30";
const PORTALS: { key: Portal; label: string; icon: typeof Store }[] = [
  { key: "owner", label: LOGINS.owner.label, icon: Store },
  { key: "admin", label: LOGINS.admin.label, icon: ShieldCheck },
];
const PORTAL_TEXT: Record<Portal, string> = {
  owner: "Upload your sales file and ask questions about your shop.",
  admin: "See every shop, question, answer and activity log.",
};
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const checkEmail = (value: string) => (EMAIL.test(value.trim()) ? "" : "Enter an email like name@shop.com.");
const checkNewPassword = (value: string) => (value.length >= 8 ? "" : "Use at least 8 characters.");
const checkPassword = (value: string) => (value ? "" : "Enter your password.");
const checkShop = (value: string) => (value.trim() ? "" : "Enter your shop name.");

function Field({ label, hint, value, onChange, check, showAll, type = "text", autoComplete, maxLength }: {
  label: string;
  hint?: string;
  value: string;
  onChange: (next: string) => void;
  check: (value: string) => string;
  showAll: number;
  type?: string;
  autoComplete: string;
  maxLength?: number;
}) {
  const id = useId();
  const [touched, setTouched] = useState(false);
  useEffect(() => {
    if (showAll > 0) setTouched(true);
  }, [showAll]);
  const problem = touched ? check(value) : "";
  return (
    <div>
      <label htmlFor={id} className="block text-sm font-medium">{label}</label>
      <input
        id={id}
        className={cn(inputClass, problem && "border-red-600")}
        type={type}
        value={value}
        onChange={(e) => {
          setTouched(false);
          onChange(e.target.value);
        }}
        onBlur={() => setTouched(true)}
        aria-invalid={!!problem}
        aria-describedby={`${id}-note`}
        autoComplete={autoComplete}
        maxLength={maxLength}
      />
      <p id={`${id}-note`} role={problem ? "alert" : undefined} className={cn("mt-1 min-h-4 text-xs", problem ? "text-red-800" : "text-(color:--brand-ink)/65")}>
        {problem || hint}
      </p>
    </div>
  );
}

function AuthShell({ children }: { children: ReactNode }) {
  const [active] = useStageCycle();
  const stage = STAGES[active];
  return (
    <div className="grid min-h-dvh overflow-x-clip lg:grid-cols-2">
      <main className="flex min-w-0 flex-col px-4 py-5 sm:px-8">
        <div className="flex items-center justify-between gap-3">
          <Logo />
          <a href="/" className="inline-flex min-h-11 items-center gap-1.5 text-sm font-semibold text-(color:--brand-ink)/70 transition-colors hover:text-(color:--brand-ink)">
            <ArrowLeft aria-hidden className="size-4" />
            Home
          </a>
        </div>
        <div className="grid flex-1 place-items-center py-6">
          <motion.div {...riseIn()} className="w-full max-w-md">
            <div className="mb-4 rounded-2xl bg-(color:--brand-ink) p-2 lg:hidden">
              <PipelineStrip />
            </div>
            {children}
          </motion.div>
        </div>
      </main>
      <aside aria-hidden className="hidden flex-col items-center justify-center overflow-hidden border-l border-(color:--brand-ink)/10 bg-white/60 px-8 lg:flex">
        <ExplodedStack active={active} />
        <div className="mt-6 h-16 text-center">
          <AnimatePresence mode="wait">
            <motion.div key={stage.name} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }} transition={{ duration: 0.2 }}>
              <p className="text-lg font-bold">{active + 1}. {stage.name}</p>
              <p className="mt-1 text-sm text-(color:--brand-ink)/65">{stage.parts.map((part) => part.label).join(" · ")}</p>
            </motion.div>
          </AnimatePresence>
        </div>
      </aside>
    </div>
  );
}

function PortalSwitch({ portal, onChange }: { portal: Portal; onChange: (next: Portal) => void }) {
  return (
    <div role="group" aria-label="Choose a login" className="grid grid-cols-2 gap-1 rounded-full bg-(color:--brand-bg) p-1">
      {PORTALS.map(({ key, label, icon: Icon }) => (
        <button key={key} type="button" aria-pressed={portal === key} onClick={() => onChange(key)} className="relative flex min-h-11 items-center justify-center gap-1.5 rounded-full px-2 text-sm font-semibold">
          {portal === key && <motion.span layoutId="portal-pill" className="absolute inset-0 rounded-full bg-(color:--brand-ink)" transition={{ type: "spring", stiffness: 420, damping: 40 }} />}
          <Icon aria-hidden className={cn("relative size-4 transition-colors", portal === key && "text-(color:--brand-accent)")} />
          <span className={cn("relative transition-colors", portal === key && "text-white")}>{label}</span>
        </button>
      ))}
    </div>
  );
}

function focusField(form: HTMLFormElement, index: number) {
  form.querySelectorAll("input")[index]?.focus();
}

export function AdminSetupPage({ onSignIn }: { onSignIn: (user: User) => void }) {
  const [allowed, setAllowed] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [showAll, setShowAll] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const checkRepeat = (value: string) => (value === password && value ? "" : "The two passwords are different.");

  useEffect(() => {
    api<{ needs_admin: boolean }>("/api/setup/status")
      .then((status) => (status.needs_admin ? setAllowed(true) : window.location.replace(LOGINS.admin.href)))
      .catch(() => setError("Could not reach the server. Check that the backend is running, then refresh this page."));
  }, []);

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const first = [checkEmail(email), checkNewPassword(password), checkRepeat(repeat)].findIndex(Boolean);
    if (first >= 0) {
      setShowAll((count) => count + 1);
      focusField(event.currentTarget, first);
      return;
    }
    setBusy(true);
    setError("");
    try {
      onSignIn(await api<User>("/api/setup/admin", { json: { email, password } }));
    } catch (failure) {
      setError(errorText(failure));
      setBusy(false);
    }
  };

  if (!allowed) {
    return (
      <main className="grid min-h-dvh place-items-center px-4">
        {error ? <div className="w-full max-w-md"><ErrorNote text={error} /></div> : <p role="status" className="text-sm">Loading...</p>}
      </main>
    );
  }

  const edit = (setter: (next: string) => void) => (next: string) => {
    setError("");
    setter(next);
  };

  return (
    <AuthShell>
      <form noValidate onSubmit={submit} className="space-y-3 rounded-2xl border border-(color:--brand-ink)/10 bg-white p-6">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Create the admin account</h1>
          <p className="mt-1 text-sm text-(color:--brand-ink)/65">You only do this once. After that, this page locks and the admin uses Admin login.</p>
        </div>
        <Field label="Admin email" type="email" value={email} onChange={edit(setEmail)} check={checkEmail} showAll={showAll} autoComplete="email" maxLength={200} />
        <Field label="Password" type="password" hint="At least 8 characters." value={password} onChange={edit(setPassword)} check={checkNewPassword} showAll={showAll} autoComplete="new-password" maxLength={200} />
        <Field label="Type the password again" type="password" value={repeat} onChange={edit(setRepeat)} check={checkRepeat} showAll={showAll} autoComplete="new-password" maxLength={200} />
        <ErrorNote text={error} />
        <PrimaryButton type="submit" disabled={busy} className="w-full">
          {busy ? "Creating account..." : "Create admin account"}
        </PrimaryButton>
      </form>
    </AuthShell>
  );
}

export function AuthPage({ mode, portal: startPortal, onSignIn }: { mode: "login" | "signup"; portal: Portal; onSignIn: (user: User) => void }) {
  const isSignup = mode === "signup";
  const [portal, setPortal] = useState<Portal>(startPortal);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [shopName, setShopName] = useState("");
  const [showAll, setShowAll] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [needsAdmin, setNeedsAdmin] = useState(false);

  useEffect(() => {
    if (isSignup) return;
    api<{ needs_admin: boolean }>("/api/setup/status")
      .then((status) => setNeedsAdmin(status.needs_admin))
      .catch(() => setNeedsAdmin(false));
  }, [isSignup]);

  const changePortal = (next: Portal) => {
    setPortal(next);
    setError("");
    setShowAll(0);
    window.history.replaceState(null, "", LOGINS[next].href);
    document.title = `${LOGINS[next].label} | StockQL`;
  };

  const edit = (setter: (next: string) => void) => (next: string) => {
    setError("");
    setter(next);
  };

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const problems = isSignup ? [checkShop(shopName), checkEmail(email), checkNewPassword(password)] : [checkEmail(email), checkPassword(password)];
    const first = problems.findIndex(Boolean);
    if (first >= 0) {
      setShowAll((count) => count + 1);
      focusField(event.currentTarget, first);
      return;
    }
    setBusy(true);
    setError("");
    try {
      const user = await api<User>(isSignup ? "/api/auth/signup" : "/api/auth/login", {
        json: isSignup ? { email, password, shop_name: shopName } : { email, password, portal },
      });
      onSignIn(user);
    } catch (failure) {
      setError(errorText(failure));
      setBusy(false);
    }
  };

  return (
    <AuthShell>
      <form noValidate onSubmit={submit} className="space-y-3 rounded-2xl border border-(color:--brand-ink)/10 bg-white p-6">
        {!isSignup && <PortalSwitch portal={portal} onChange={changePortal} />}
        <div>
          <h1 className="text-2xl font-bold tracking-tight">{isSignup ? "Create your shop account" : LOGINS[portal].label}</h1>
          <p className="mt-1 text-sm text-(color:--brand-ink)/65">{PORTAL_TEXT[isSignup ? "owner" : portal]}</p>
        </div>
        {!isSignup && portal === "admin" && needsAdmin && (
          <a href="/setup" className="flex min-h-11 items-center rounded-lg border border-(color:--brand-accent)/50 bg-(color:--brand-bg) px-3 py-2 text-sm font-semibold underline-offset-2 hover:underline">
            First time here? Create the admin account
          </a>
        )}
        <div key={portal} className="space-y-3">
          {isSignup && <Field label="Shop name" value={shopName} onChange={edit(setShopName)} check={checkShop} showAll={showAll} autoComplete="organization" maxLength={80} />}
          <Field label="Email" type="email" value={email} onChange={edit(setEmail)} check={checkEmail} showAll={showAll} autoComplete="email" maxLength={200} />
          <Field
            label="Password"
            type="password"
            hint={isSignup ? "At least 8 characters." : undefined}
            value={password}
            onChange={edit(setPassword)}
            check={isSignup ? checkNewPassword : checkPassword}
            showAll={showAll}
            autoComplete={isSignup ? "new-password" : "current-password"}
            maxLength={200}
          />
        </div>
        {isSignup && (
          <p className="rounded-lg bg-(color:--brand-bg) px-3 py-2 text-xs leading-relaxed text-(color:--brand-ink)/75">
            Please note: the administrator of this app can see your questions, answers and uploaded sales data.
          </p>
        )}
        <ErrorNote text={error} />
        <PrimaryButton type="submit" disabled={busy} className="w-full">
          {busy ? "Please wait..." : isSignup ? "Create account" : `Log in as ${portal === "admin" ? "admin" : "shop owner"}`}
        </PrimaryButton>
        {(isSignup || portal === "owner") && (
          <p className="text-center text-sm text-(color:--brand-ink)/70">
            {isSignup ? "Already have an account? " : "New shop owner? "}
            <a href={isSignup ? LOGINS.owner.href : "/signup"} className="inline-flex min-h-11 items-center font-semibold text-(color:--brand-ink) underline underline-offset-2">
              {isSignup ? "Log in" : "Create an account"}
            </a>
          </p>
        )}
      </form>
    </AuthShell>
  );
}
