import type { ReactNode } from "react";
import { ArrowDown, ArrowRight } from "lucide-react";
import { motion } from "motion/react";
import { EXAMPLES, FEATURES, HOW_IT_WORKS } from "@/config/site";
import { cn } from "@/lib/utils";

function Reveal({ children, delay = 0, className }: { children: ReactNode; delay?: number; className?: string }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 24 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-60px" }}
      transition={{ duration: 0.55, delay, ease: [0.22, 1, 0.36, 1] }}
      className={className}
    >
      {children}
    </motion.div>
  );
}

function SectionHeading({ eyebrow, title }: { eyebrow: string; title: string }) {
  return (
    <Reveal className="mb-10 max-w-2xl">
      <p className="mb-3 text-sm font-semibold text-(color:--brand-ink)/65">{eyebrow}</p>
      <h2 className="text-3xl font-bold leading-tight tracking-tight sm:text-4xl">{title}</h2>
    </Reveal>
  );
}

function HowItWorks() {
  return (
    <section id="how-it-works" className="scroll-mt-16 border-t border-(color:--brand-ink)/10">
      <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:py-24">
        <SectionHeading eyebrow={HOW_IT_WORKS.eyebrow} title={HOW_IT_WORKS.title} />
        <ol className="grid gap-4 md:grid-cols-3 md:gap-10">
          {HOW_IT_WORKS.steps.map(({ name, icon: Icon, text }, i) => (
            <li key={name} className="relative flex flex-col">
              <Reveal delay={i * 0.1} className="flex-1 rounded-2xl border border-(color:--brand-ink)/10 bg-white p-6">
                <div className="mb-5 flex items-center justify-between">
                  <span className="grid size-11 place-items-center rounded-xl bg-(color:--brand-ink) text-white">
                    <Icon aria-hidden className="size-5" />
                  </span>
                  <span aria-hidden className="text-sm font-semibold tabular-nums text-(color:--brand-ink)/65">
                    0{i + 1}
                  </span>
                </div>
                <h3 className="text-xl font-bold">{name}</h3>
                <p className="mt-2 leading-relaxed text-(color:--brand-ink)/70">{text}</p>
              </Reveal>
              {i < HOW_IT_WORKS.steps.length - 1 && (
                <>
                  <ArrowRight aria-hidden className="absolute -right-8 top-1/2 hidden size-5 -translate-y-1/2 text-(color:--brand-accent) md:block" />
                  <ArrowDown aria-hidden className="mx-auto mt-4 size-5 text-(color:--brand-accent) md:hidden" />
                </>
              )}
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

function Features() {
  return (
    <section id="features" className="scroll-mt-16 border-y border-(color:--brand-ink)/10 bg-white">
      <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:py-24">
        <SectionHeading eyebrow={FEATURES.eyebrow} title={FEATURES.title} />
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {FEATURES.cards.map(({ name, icon: Icon, text }, i) => (
            <li key={name}>
              <Reveal
                delay={i * 0.08}
                className="h-full rounded-2xl border border-(color:--brand-ink)/10 bg-(color:--brand-bg) p-6 transition-colors hover:border-(color:--brand-accent)"
              >
                <Icon aria-hidden className="mb-4 size-6 text-(color:--brand-accent)" />
                <h3 className="text-lg font-bold">{name}</h3>
                <p className="mt-2 text-[15px] leading-relaxed text-(color:--brand-ink)/70">{text}</p>
              </Reveal>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function Examples() {
  return (
    <section id="demo" className="scroll-mt-16">
      <div className="mx-auto max-w-7xl px-4 py-16 sm:px-6 lg:py-24">
        <SectionHeading eyebrow={EXAMPLES.eyebrow} title={EXAMPLES.title} />
        <ul className="grid gap-4 lg:grid-cols-3">
          {EXAMPLES.cards.map((card, i) => (
            <li key={card.question}>
              <Reveal delay={i * 0.1} className="flex h-full flex-col rounded-2xl border border-(color:--brand-ink)/10 bg-white p-5">
                <p className="text-xs font-medium text-(color:--brand-ink)/65">{card.language}</p>
                <p className="mt-2 rounded-xl rounded-tl-sm bg-(color:--brand-ink) px-4 py-3 font-medium text-white">{card.question}</p>
                <p className="my-4 flex flex-wrap items-center gap-2 text-xs font-semibold">
                  <span className="text-(color:--brand-ink)/65">Routed to</span>
                  <span
                    className={cn(
                      "rounded-full px-2.5 py-1",
                      card.route === "SQL" ? "bg-(color:--brand-accent) text-(color:--brand-ink)" : "border border-(color:--brand-ink)/25",
                    )}
                  >
                    {card.route}
                  </span>
                  <code className="rounded-md bg-(color:--brand-bg) px-2 py-1 font-mono font-medium">{card.queryType}</code>
                </p>
                <div className="flex-1 rounded-xl bg-(color:--brand-bg) p-4 text-sm leading-relaxed">
                  <p className="font-medium">{card.answer}</p>
                  {card.rows.length > 0 && (
                    <ol className="mt-2 list-inside list-decimal space-y-1 text-(color:--brand-ink)/75">
                      {card.rows.map((row) => (
                        <li key={row}>{row}</li>
                      ))}
                    </ol>
                  )}
                  {card.more && <p className="mt-1 text-(color:--brand-ink)/65">{card.more}</p>}
                </div>
              </Reveal>
            </li>
          ))}
        </ul>
        <Reveal className="mt-6">
          <p className="max-w-3xl text-sm leading-relaxed text-(color:--brand-ink)/65">{EXAMPLES.note}</p>
        </Reveal>
      </div>
    </section>
  );
}

export function LandingSections() {
  return (
    <main>
      <HowItWorks />
      <Features />
      <Examples />
    </main>
  );
}
