import type { ReactNode } from "react";
import { Check, ChevronDown, LogOut, ShieldAlert, ShieldCheck } from "lucide-react";
import { motion } from "motion/react";
import { BRAND } from "@/config/brand";
import { LOGINS, STAGES } from "@/config/site";
import { api, type SqlRun, type User } from "@/lib/api";
import { useStageCycle } from "@/lib/useStageCycle";
import { cn } from "@/lib/utils";

const STRIP_LABELS = ["Data", "Question", "Router", "SQL", "Answer"];
export const riseIn = (delay = 0) => ({
  initial: { opacity: 0, y: 12 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.3, delay, ease: [0.22, 1, 0.36, 1] as const },
});

/** A small animated version of the landing page stack. It speeds up while a question is being answered. */
export function PipelineStrip({ running = false }: { running?: boolean }) {
  const [active] = useStageCycle(false, running ? 450 : 2200);
  return (
    <ol aria-hidden className="grid grid-cols-5 gap-1 sm:gap-2">
      {STAGES.map((stage, i) => {
        const Icon = stage.parts[0].icon;
        const on = i === active;
        return (
          <li key={stage.name} className="relative flex min-w-0 flex-col items-center gap-1 rounded-xl px-1 py-2 sm:flex-row sm:justify-center sm:gap-2">
            {on && <motion.span layoutId="pipeline-pill" className="absolute inset-0 rounded-xl bg-(color:--brand-accent)" transition={{ type: "spring", stiffness: 320, damping: 30 }} />}
            <Icon className={cn("relative size-4 shrink-0 transition-colors", on ? "text-(color:--brand-ink)" : "text-white/60")} />
            <span className={cn("relative truncate text-xs font-semibold transition-colors", on ? "text-(color:--brand-ink)" : "text-white/70")}>{STRIP_LABELS[i]}</span>
          </li>
        );
      })}
    </ol>
  );
}

export function AppBanner({ eyebrow, title, text, running = false, action }: { eyebrow: string; title: string; text: string; running?: boolean; action?: ReactNode }) {
  return (
    <motion.section {...riseIn()} className="rounded-2xl bg-(color:--brand-ink) p-5 text-white sm:p-7">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="mb-3 inline-flex items-center gap-2 rounded-full border border-white/20 px-3 py-1 text-xs font-medium">
            <span aria-hidden className="size-2 rounded-full bg-(color:--brand-accent)" />
            {eyebrow}
          </p>
          <h1 className="break-words text-3xl font-bold leading-tight tracking-tight sm:text-4xl">{title}</h1>
          <p className="mt-2 max-w-2xl leading-relaxed text-white/75">{text}</p>
        </div>
        {action}
      </div>
      <div className="mt-5 border-t border-white/15 pt-3">
        <PipelineStrip running={running} />
      </div>
    </motion.section>
  );
}

export function Logo() {
  return (
    <a href="/" className="flex min-h-11 items-center gap-2 text-lg font-bold tracking-tight">
      <span aria-hidden className="size-3 rotate-45 rounded-[3px] bg-(color:--brand-accent)" />
      {BRAND.name}
    </a>
  );
}

export function AppHeader({ user, label }: { user: User; label: string }) {
  const logOut = async () => {
    await api("/api/auth/logout", { method: "POST" }).catch(() => undefined);
    window.location.assign(user.role === "admin" ? LOGINS.admin.href : LOGINS.owner.href);
  };
  return (
    <header className="sticky top-0 z-40 border-b border-(color:--brand-ink)/10 bg-(color:--brand-bg)">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-3 px-4 sm:px-6">
        <div className="flex min-w-0 items-center gap-3">
          <Logo />
          <span className="hidden rounded-full border border-(color:--brand-ink)/15 bg-white px-2.5 py-0.5 text-xs font-semibold sm:block">{label}</span>
        </div>
        <div className="flex min-w-0 items-center gap-2">
          <span className="truncate text-sm text-(color:--brand-ink)/70">{user.shop_name}</span>
          <button
            type="button"
            onClick={logOut}
            className="inline-flex h-11 shrink-0 items-center gap-2 rounded-full border border-(color:--brand-ink)/20 px-3 text-sm font-semibold transition-colors hover:bg-white"
          >
            <LogOut aria-hidden className="size-4" />
            Log out
          </button>
        </div>
      </div>
    </header>
  );
}

export function Card({ title, children, className, action }: { title?: string; children: ReactNode; className?: string; action?: ReactNode }) {
  return (
    <motion.section {...riseIn()} className={cn("rounded-2xl border border-(color:--brand-ink)/10 bg-white p-5", className)}>
      {(title || action) && (
        <div className="mb-4 flex items-center justify-between gap-3">
          {title && <h2 className="font-bold">{title}</h2>}
          {action}
        </div>
      )}
      {children}
    </motion.section>
  );
}

export function ErrorNote({ text }: { text: string }) {
  if (!text) return null;
  return (
    <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
      {text}
    </p>
  );
}

export function PrimaryButton({ className, ...props }: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      {...props}
      className={cn(
        "inline-flex min-h-11 items-center justify-center gap-2 rounded-full bg-(color:--brand-ink) px-5 py-2 font-semibold text-white transition-colors hover:bg-(color:--brand-accent) hover:text-(color:--brand-ink) disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:bg-(color:--brand-ink) disabled:hover:text-white",
        className,
      )}
    />
  );
}

export function SqlDetails({ queries }: { queries: SqlRun[] }) {
  return (
    <details className="group/sql rounded-lg bg-(color:--brand-bg) px-3 text-sm open:pb-3">
      <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-2 font-semibold [&::-webkit-details-marker]:hidden">
        See the SQL and safety check
        <ChevronDown aria-hidden className="size-4 shrink-0 transition-transform group-open/sql:rotate-180 motion-reduce:transition-none" />
      </summary>
      {queries.map((query) => (
        <div key={query.name} className="mt-3 border-t border-(color:--brand-ink)/10 pt-3">
          <code className="block overflow-x-auto whitespace-pre-wrap break-words font-mono text-xs">{query.sql}</code>
          <p className="mt-1 break-all font-mono text-xs text-(color:--brand-ink)/65">values: {query.params.join(", ")}</p>
          {query.safety && (
            <div className="mt-3">
              <p className="flex items-center gap-1.5 font-semibold">
                {query.safety.passed ? <ShieldCheck aria-hidden className="size-4" /> : <ShieldAlert aria-hidden className="size-4 text-red-700" />}
                {query.safety.passed ? "Safety check passed" : `Safety check failed: ${query.safety.reason}`}
              </p>
              <ul className="mt-1 space-y-1 text-xs text-(color:--brand-ink)/75">
                {query.safety.checks.map((check) => (
                  <li key={check} className="flex gap-1.5">
                    <Check aria-hidden className="mt-0.5 size-3 shrink-0" />
                    {check}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      ))}
    </details>
  );
}

export function DataTable({ columns, rows }: { columns: string[]; rows: (string | number | null)[][] }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-(color:--brand-ink)/10">
      <table className="w-full text-left text-sm">
        <thead className="bg-(color:--brand-bg)">
          <tr>
            {columns.map((column) => (
              <th key={column} scope="col" className="whitespace-nowrap px-3 py-2 font-semibold">
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i} className="border-t border-(color:--brand-ink)/10">
              {row.map((cell, j) => (
                <td key={j} className="whitespace-nowrap px-3 py-2 tabular-nums">
                  {cell === null ? "-" : String(cell)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
