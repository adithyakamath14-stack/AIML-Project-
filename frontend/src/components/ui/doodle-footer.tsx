import type { ReactNode } from "react";
import { motion } from "motion/react";
import { BRAND } from "@/config/brand";
import { FOOTER } from "@/config/site";
import { cn } from "@/lib/utils";

const INK_LINE = {
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 2.5,
  strokeLinecap: "round",
  strokeLinejoin: "round",
} as const;

const DOODLES = [
  {
    name: "star",
    left: "4%",
    turn: -12,
    fill: "var(--brand-accent)",
    path: "M24 4C26 12 28 16 30 18C34 19 40 19 45 20C40 25 36 28 34 31C35 37 37 42 38 46C32 43 28 40 24 37C20 40 15 43 10 46C12 40 14 36 15 31C11 27 7 24 3 20C9 19 14 19 19 18C21 14 23 9 24 4Z",
  },
  {
    name: "bolt",
    left: "34%",
    turn: 8,
    fill: "#ffffff",
    path: "M28 3L10 27L22 27L17 45L38 19L25 19Z",
  },
  {
    name: "sparkle",
    left: "63%",
    turn: -6,
    fill: "var(--brand-accent)",
    path: "M24 3C25 16 30 22 45 24C30 26 25 32 24 45C23 32 18 26 3 24C18 22 23 16 24 3Z",
  },
  {
    name: "heart",
    left: "90%",
    turn: 10,
    fill: "#ffffff",
    path: "M24 42C12 33 4 26 5 16C6 9 15 6 24 15C33 6 42 9 43 16C44 26 36 33 24 42Z",
  },
];

function Face() {
  return (
    <g>
      <circle cx="32" cy="45" r="2.6" fill="currentColor" />
      <circle cx="48" cy="45" r="2.6" fill="currentColor" />
      <path d="M34 54Q40 60 46 54" {...INK_LINE} />
    </g>
  );
}

const CREW_ART: Record<string, ReactNode> = {
  Carton: (
    <>
      <path d="M16 27Q40 24 64 27L66 69Q40 72 14 69Z" {...INK_LINE} fill="#ffffff" />
      <path d="M16 27L8 17M64 27L72 17M32 25L28 13M48 25L52 13" {...INK_LINE} />
    </>
  ),
  Jar: (
    <>
      <path d="M24 23Q14 31 15 45L16 64Q17 72 26 72H54Q63 72 64 64L65 45Q66 31 56 23Z" {...INK_LINE} fill="#ffe3d2" />
      <path d="M25 11H55V23H25Z" {...INK_LINE} fill="var(--brand-accent)" />
    </>
  ),
  Chips: (
    <>
      <path d="M20 16Q13 43 20 70H60Q67 43 60 16Z" {...INK_LINE} fill="var(--brand-accent)" />
      <path d="M20 16L25 11L30 16L35 11L40 16L45 11L50 16L55 11L60 16" {...INK_LINE} />
      <path d="M20 70L25 75L30 70L35 75L40 70L45 75L50 70L55 75L60 70" {...INK_LINE} />
    </>
  ),
};

function CrewMember({ name, line, mono, index }: { name: string; line: string; mono: boolean; index: number }) {
  return (
    <motion.li
      initial={{ opacity: 0, y: 18 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-40px" }}
      transition={{ duration: 0.5, delay: index * 0.12, ease: [0.22, 1, 0.36, 1] }}
      className="flex items-end gap-3 border-b-2 border-(color:--brand-ink) pt-3 sm:flex-col-reverse sm:items-center sm:gap-2 sm:border-b-0 sm:pt-0"
    >
      <motion.svg
        aria-hidden
        viewBox="0 0 80 80"
        className="size-16 shrink-0 origin-bottom sm:size-20"
        animate={{ rotate: [-2.5, 2.5, -2.5] }}
        transition={{ duration: 3.4 + index * 0.5, repeat: Infinity, ease: "easeInOut" }}
      >
        {CREW_ART[name]}
        <Face />
      </motion.svg>
      <p
        className={cn(
          "mb-3 rounded-2xl rounded-bl-sm border-2 border-(color:--brand-ink) bg-white px-3 py-2 text-sm font-medium sm:mb-0",
          mono && "font-mono text-[13px]",
        )}
      >
        {line}
      </p>
    </motion.li>
  );
}

function FooterItem({ label, href }: { label: string; href: string }) {
  if (href === "#") {
    return <span className="inline-flex min-h-8 items-center text-(color:--brand-ink)/70">{label}</span>;
  }
  return (
    <a href={href} className="inline-flex min-h-11 items-center font-medium underline-offset-4 transition-colors hover:text-(color:--brand-ink) hover:underline">
      {label}
    </a>
  );
}

export function DoodleFooter() {
  return (
    <footer id="team" className="scroll-mt-16 overflow-hidden border-t border-(color:--brand-ink)/10 bg-(color:--brand-bg)">
      <div className="mx-auto max-w-7xl px-4 pt-14 sm:px-6 lg:pt-20">
        <div className="grid gap-10 lg:grid-cols-[1fr_1.4fr] lg:gap-16">
          <div>
            <p className="text-2xl font-bold tracking-tight">{BRAND.handle}</p>
            <p className="mt-3 max-w-sm leading-relaxed text-(color:--brand-ink)/70">{FOOTER.tagline}</p>
          </div>
          <nav aria-label="Footer" className="grid grid-cols-2 gap-8 sm:grid-cols-3">
            {FOOTER.columns.map((column) => (
              <div key={column.title}>
                <h2 className="mb-3 text-sm font-bold">{column.title}</h2>
                <ul className="text-[15px]">
                  {column.links.map((link) => (
                    <li key={link.label}>
                      <FooterItem {...link} />
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </nav>
        </div>

        <ul aria-label="The StockQL crew" className="mt-14 grid gap-2 sm:grid-cols-3 sm:items-end sm:gap-6 sm:border-b-2 sm:border-(color:--brand-ink)">
          {FOOTER.crew.map((member, i) => (
            <CrewMember key={member.name} {...member} index={i} />
          ))}
        </ul>

        <div aria-hidden className="relative pt-12 sm:pt-20">
          {DOODLES.map((doodle, i) => (
            <motion.svg
              key={doodle.name}
              viewBox="0 0 48 48"
              className="absolute top-2 size-7 sm:top-4 sm:size-11"
              style={{ left: doodle.left }}
              animate={{ y: [0, -5, 0], rotate: [doodle.turn - 7, doodle.turn + 7, doodle.turn - 7] }}
              transition={{ duration: 3 + i * 0.6, repeat: Infinity, ease: "easeInOut" }}
            >
              <path d={doodle.path} {...INK_LINE} fill={doodle.fill} />
            </motion.svg>
          ))}
          <svg viewBox="0 0 1000 196" className="block w-full">
            <text x="0" y="166" textLength="1000" lengthAdjust="spacingAndGlyphs" fontSize="224" fontWeight="800" fill="currentColor">
              {BRAND.wordmark}
            </text>
          </svg>
        </div>

        <p className="border-t border-(color:--brand-ink)/15 py-5 text-sm text-(color:--brand-ink)/70">{FOOTER.copyright}</p>
      </div>
    </footer>
  );
}
