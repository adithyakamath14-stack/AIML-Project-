import { useEffect, useRef, useState } from "react";
import { ArrowRight, Menu, X } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { BRAND } from "@/config/brand";
import { COPY, LOGINS, METRICS, NAV_LINKS, STAGES } from "@/config/site";
import { useStageCycle } from "@/lib/useStageCycle";
import { cn } from "@/lib/utils";

const PLATE = 190; // side of one layer, in px
const GAP = 82; // distance between layers, in px

function Navbar() {
  const [open, setOpen] = useState(false);
  return (
    <header className="sticky top-0 z-50 border-b border-(color:--brand-ink)/10 bg-(color:--brand-bg)/95">
      <nav aria-label="Main" className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6">
        <a href="#top" className="flex min-h-11 items-center gap-2 text-lg font-bold tracking-tight">
          <span aria-hidden className="size-3 rotate-45 rounded-[3px] bg-(color:--brand-accent)" />
          {BRAND.name}
        </a>
        <ul className="hidden items-center gap-8 text-sm font-medium md:flex">
          {NAV_LINKS.map((link) => (
            <li key={link.href}>
              <a href={link.href} className="inline-flex min-h-11 items-center text-(color:--brand-ink)/70 transition-colors hover:text-(color:--brand-ink)">
                {link.label}
              </a>
            </li>
          ))}
        </ul>
        <div className="hidden items-center gap-2 md:flex">
          <a href={LOGINS.admin.href} className="inline-flex min-h-11 items-center rounded-full border border-(color:--brand-ink)/25 px-4 text-sm font-semibold transition-colors hover:bg-white">
            {LOGINS.admin.label}
          </a>
          <a
            href={LOGINS.owner.href}
            className="inline-flex min-h-11 items-center rounded-full bg-(color:--brand-ink) px-4 text-sm font-semibold text-white transition-colors hover:bg-(color:--brand-accent) hover:text-(color:--brand-ink)"
          >
            {LOGINS.owner.label}
          </a>
        </div>
        <button
          type="button"
          aria-label={open ? "Close menu" : "Open menu"}
          aria-expanded={open}
          onClick={() => setOpen(!open)}
          className="grid size-11 place-items-center rounded-lg md:hidden"
        >
          {open ? <X aria-hidden className="size-5" /> : <Menu aria-hidden className="size-5" />}
        </button>
      </nav>
      {open && (
        <ul className="border-t border-(color:--brand-ink)/10 px-4 py-2 md:hidden">
          {NAV_LINKS.map((link) => (
            <li key={link.href}>
              <a href={link.href} onClick={() => setOpen(false)} className="block py-3 font-medium">
                {link.label}
              </a>
            </li>
          ))}
          {[LOGINS.owner, LOGINS.admin].map((link) => (
            <li key={link.href}>
              <a href={link.href} className="block py-3 font-semibold text-(color:--brand-ink)">
                {link.label}
              </a>
            </li>
          ))}
        </ul>
      )}
    </header>
  );
}

export function ExplodedStack({ active }: { active: number }) {
  const reduceMotion = useReducedMotion();
  const entered = useRef(false);
  useEffect(() => {
    const timer = setTimeout(() => (entered.current = true), 1200);
    return () => clearTimeout(timer);
  }, []);

  return (
    <div aria-hidden className="relative mx-auto h-[450px] w-full max-w-[340px] [perspective:1400px] max-[350px]:scale-90">
      <div className="absolute inset-0 [transform-style:preserve-3d] [transform:rotateX(58deg)_rotateZ(-42deg)]">
        {STAGES.map((stage, i) => {
          const isActive = i === active;
          return (
            <motion.div
              key={stage.name}
              initial={{ z: -GAP * 2, opacity: 0 }}
              animate={{ z: (i - 2) * GAP + (isActive ? 12 : 0), opacity: 1 }}
              transition={{ type: "spring", stiffness: 130, damping: 18, delay: entered.current ? 0 : i * 0.13 }}
              style={{ width: PLATE, height: PLATE, marginLeft: -PLATE / 2, marginTop: -PLATE / 2 }}
              className={cn(
                "absolute left-1/2 top-1/2 flex items-end justify-center gap-3 rounded-2xl border pb-3 transition-colors duration-300",
                "shadow-[7px_7px_0_rgba(23,23,23,0.13)]",
                stage.main ? "border-(color:--brand-accent) bg-(color:--brand-accent)/90" : "border-(color:--brand-ink)/20 bg-white/90",
                isActive && !stage.main && "border-(color:--brand-ink) bg-(color:--brand-ink) text-white",
                isActive && stage.main && "bg-(color:--brand-accent)",
              )}
            >
              {stage.parts.map(({ label, icon: Icon }) => (
                <span
                  key={label}
                  className={cn(
                    "grid size-12 place-items-center rounded-xl border",
                    isActive && !stage.main ? "border-white/25 bg-white/10" : "border-(color:--brand-ink)/15 bg-(color:--brand-bg)",
                  )}
                >
                  <Icon className={cn("size-6", isActive && !stage.main ? "text-(color:--brand-accent)" : "text-(color:--brand-ink)")} />
                </span>
              ))}
            </motion.div>
          );
        })}
        {!reduceMotion && (
          <motion.span
            initial={{ z: -GAP * 2.4, opacity: 0 }}
            animate={{ z: GAP * 2.5, opacity: [0, 1, 1, 0] }}
            transition={{ duration: 2.8, repeat: Infinity, ease: "easeInOut", delay: 1.2 }}
            className="absolute left-1/2 top-1/2 -ml-1.5 -mt-1.5 size-3 rounded-full bg-(color:--brand-accent) shadow-[0_0_0_5px_rgba(255,122,47,0.25)]"
          />
        )}
      </div>
    </div>
  );
}

function StageList({ active, onPick, onLeave }: { active: number; onPick: (index: number) => void; onLeave: () => void }) {
  const topFirst = STAGES.map((stage, index) => ({ stage, index })).reverse();
  return (
    <ol className="w-full space-y-1" onMouseLeave={onLeave} onBlur={onLeave} aria-label="How a question moves through StockQL, from the data up to the answer">
      {topFirst.map(({ stage, index }) => {
        const isActive = index === active;
        return (
          <li key={stage.name}>
            <button
              type="button"
              onMouseEnter={() => onPick(index)}
              onFocus={() => onPick(index)}
              aria-current={isActive ? "step" : undefined}
              className={cn(
                "w-full rounded-lg border-l-2 px-3 py-2 text-left transition-colors",
                isActive ? "border-(color:--brand-accent) bg-white" : "border-transparent hover:bg-white/60",
              )}
            >
              <span className="block text-sm font-semibold">
                {index + 1}. {stage.name}
              </span>
              <span className="block text-xs text-(color:--brand-ink)/65">{stage.parts.map((part) => part.label).join(" · ")}</span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}

const rise = (delay: number) => ({
  initial: { opacity: 0, y: 22 },
  animate: { opacity: 1, y: 0 },
  transition: { duration: 0.6, delay, ease: [0.22, 1, 0.36, 1] as const },
});

export function StockQLHero() {
  const [paused, setPaused] = useState(false);
  const [active, setActive] = useStageCycle(paused);

  return (
    <div id="top" className="overflow-x-clip">
      <Navbar />
      <section className="mx-auto grid max-w-7xl items-center gap-10 px-4 py-12 sm:px-6 lg:grid-cols-2 lg:py-16">
        <div>
          <motion.p {...rise(0)} className="mb-5 inline-flex items-center gap-2 rounded-full border border-(color:--brand-ink)/15 bg-white px-3 py-1 text-sm font-medium">
            <span aria-hidden className="size-2 rounded-full bg-(color:--brand-accent)" />
            {COPY.eyebrow}
          </motion.p>
          <h1 className="text-[clamp(1.6rem,8.7vw,2.25rem)] font-bold leading-[1.05] tracking-tight sm:text-6xl lg:text-5xl xl:text-6xl">
            {COPY.headline.map((line, i) => (
              <motion.span key={line} {...rise(0.08 + i * 0.09)} className="block">
                {line}
                {i === COPY.headline.length - 1 && <span className="text-(color:--brand-accent)"> {COPY.accent}</span>}
              </motion.span>
            ))}
          </h1>
          <motion.p {...rise(0.4)} className="mt-6 max-w-xl text-lg leading-relaxed text-(color:--brand-ink)/70">
            {COPY.body}
          </motion.p>
          <motion.div {...rise(0.5)} className="mt-8 flex flex-col gap-3 sm:flex-row">
            <a
              href={COPY.primary.href}
              className="group inline-flex items-center justify-center gap-2 rounded-full bg-(color:--brand-ink) px-6 py-3 font-semibold text-white transition-colors hover:bg-(color:--brand-accent) hover:text-(color:--brand-ink)"
            >
              {COPY.primary.label}
              <ArrowRight aria-hidden className="size-4 transition-transform group-hover:translate-x-1" />
            </a>
            <a
              href={COPY.secondary.href}
              className="inline-flex items-center justify-center rounded-full border border-(color:--brand-ink)/25 px-6 py-3 font-semibold transition-colors hover:bg-white"
            >
              {COPY.secondary.label}
            </a>
          </motion.div>
          <motion.dl {...rise(0.6)} className="mt-10 grid grid-cols-2 gap-x-6 gap-y-5 border-t border-(color:--brand-ink)/10 pt-6 sm:grid-cols-4">
            {METRICS.map((metric) => (
              <div key={metric.label}>
                <dd className="text-2xl font-bold tabular-nums">{metric.value}</dd>
                <dt className="mt-0.5 text-sm text-(color:--brand-ink)/65">{metric.label}</dt>
              </div>
            ))}
          </motion.dl>
        </div>

        <motion.div {...rise(0.25)} className="grid items-center gap-4 sm:grid-cols-[minmax(0,1fr)_230px] lg:grid-cols-1 xl:grid-cols-[minmax(0,1fr)_230px]">
          <ExplodedStack active={active} />
          <StageList
            active={active}
            onPick={(index) => {
              setPaused(true);
              setActive(index);
            }}
            onLeave={() => setPaused(false)}
          />
        </motion.div>
      </section>
    </div>
  );
}
