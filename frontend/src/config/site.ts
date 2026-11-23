import {
  BarChart3,
  CalendarDays,
  CircleHelp,
  Code,
  Database,
  FileSpreadsheet,
  GitBranch,
  Languages,
  Layers,
  ListChecks,
  Merge,
  MessageSquare,
  ShieldCheck,
  Store,
  Tag,
  TrendingDown,
  TrendingUp,
  Undo2,
  type LucideIcon,
} from "lucide-react";

/** All landing-page wording lives here. Metrics must stay true: each one notes where it comes from. */
export const COPY = {
  eyebrow: "Smart inventory for small shops",
  headline: ["Ask your inventory", "anything. Get answers", "powered by"],
  accent: "SQL.",
  body: "Type a question in English, Hinglish or Kannada. StockQL routes it to the right SQL query, checks your sales and returns, and tells you when it can't answer.",
  primary: { label: "Try the demo", href: "/login" },
  secondary: { label: "See how it works", href: "#how-it-works" },
};

export const NAV_LINKS = [
  { label: "How it works", href: "#how-it-works" },
  { label: "Features", href: "#features" },
  { label: "Demo", href: "#demo" },
  { label: "Team", href: "#team" },
];

export const LOGINS = {
  owner: { label: "Shop login", href: "/login" },
  admin: { label: "Admin login", href: "/admin/login" },
};

export const METRICS = [
  { value: "1M+", label: "sales records" }, // 1,002,069 rows in db/kirana.db
  { value: "765", label: "labelled questions" }, // data/questions.csv
  { value: "7", label: "query types" }, // docs/query_types.md
  { value: "98/98", label: "SQL safety checks" }, // docs/safety_tests.md
];

export type Stage = {
  name: string;
  main?: boolean;
  parts: { label: string; icon: LucideIcon }[];
};

export const HOW_IT_WORKS = {
  eyebrow: "How it works",
  title: "From question to answer in three steps",
  steps: [
    {
      name: "Ask",
      icon: MessageSquare,
      text: "Type your question the way you would say it, in English, Hinglish or Kannada.",
    },
    {
      name: "Route",
      icon: GitBranch,
      text: "StockQL decides whether to query your data, give a general reply or ask you to clarify. If it is unsure, it asks instead of guessing.",
    },
    {
      name: "Answer",
      icon: BarChart3,
      text: "A fixed, read-only SQL query runs on your sales data. You get a plain answer, with the period and assumptions it used.",
    },
  ],
};

export const FEATURES = {
  eyebrow: "Features",
  title: "Built for how shop owners actually ask",
  cards: [
    {
      name: "Plain-language questions",
      icon: Languages,
      text: "No SQL and no menus. Ask in English, Hinglish or Kannada written in Latin letters.",
    },
    {
      name: "Query routing",
      icon: GitBranch,
      text: "Each question is sorted into one of three routes, then matched to one of seven safe query types.",
    },
    {
      name: "Knows when to ask",
      icon: CircleHelp,
      text: "A second model estimates when the router may be wrong, so StockQL can ask you instead of showing a wrong number.",
    },
    {
      name: "Sales trends",
      icon: TrendingUp,
      text: "See sales by day, week or month, along with top sellers, slow movers, top customers and returns.",
    },
  ],
};

/** Copied from real runs of src/pipeline.py. Re-run the questions before changing any number. */
export const EXAMPLES = {
  eyebrow: "Demo",
  title: "Real questions, real answers",
  note: "These three answers are real outputs from our pipeline on the sample shop's data. That data ends on 9 Dec 2011, so \"last month\" means November 2011. Log in to try it on your own CSV file.",
  cards: [
    {
      question: "What are my top 5 selling products last month?",
      language: "English",
      route: "SQL",
      queryType: "top_products",
      answer: "Your top products by units sold in November 2011:",
      rows: ["RABBIT NIGHT LIGHT: 14,913 units", "SMALL POPCORN HOLDER: 12,252 units", "PAPER CHAIN KIT 50'S CHRISTMAS: 7,898 units"],
      more: "+ 2 more products",
    },
    {
      question: "Pichle mahine kitna maal wapas aaya?",
      language: "Hinglish",
      route: "SQL",
      queryType: "returns_summary",
      answer: "Returns in November 2011: 944 return lines, 8,831 units worth £18,390.76, on 382 invoices.",
      rows: [],
      more: "",
    },
    {
      question: "How much stock is left?",
      language: "English",
      route: "CLARIFY",
      queryType: "no query run",
      answer: "I cannot answer that from this data. The database holds sales and returns only. There are no stock quantities.",
      rows: [],
      more: "",
    },
  ],
};

/**
 * Footer wording. Replace the [square bracket] placeholders with the team's details.
 * Items with href "#" show as plain text.
 */
export const FOOTER = {
  tagline: "Plain answers from your shop's sales data, and an honest question when it isn't sure.",
  crew: [
    { name: "Carton", line: "Low on chips again?", mono: false },
    { name: "Jar", line: "I counted the shelves twice.", mono: false },
    { name: "Chips", line: "SELECT * FROM snacks;", mono: true },
  ],
  columns: [
    {
      title: "Product",
      links: [
        { label: "How it works", href: "#how-it-works" },
        { label: "Features", href: "#features" },
        { label: "Demo", href: "#demo" },
        { label: "Shop login", href: "/login" },
        { label: "Admin login", href: "/admin/login" },
        { label: "Sign up", href: "/signup" },
      ],
    },
    {
      title: "Project",
      links: [
        { label: "Schema-aware routing", href: "#" },
        { label: "Calibrated deferral", href: "#" },
        { label: "Read-only SQL", href: "#" },
      ],
    },
    {
      title: "Team",
      links: [
        { label: "[Team names]", href: "#" },
        { label: "[College name]", href: "#" },
        { label: "AIML course project", href: "#" },
      ],
    },
  ] as { title: string; links: { label: string; href: string }[] }[],
  copyright: "© 2026 [Team names], [College name]. AIML course project",
};

/** Listed bottom to top. */
export const STAGES: Stage[] = [
  {
    name: "Shop Data",
    parts: [
      { label: "Sales", icon: Database },
      { label: "Returns", icon: FileSpreadsheet },
      { label: "Products", icon: Store },
    ],
  },
  {
    name: "Question Understanding",
    parts: [
      { label: "Intent", icon: MessageSquare },
      { label: "Product", icon: Tag },
      { label: "Time range", icon: CalendarDays },
    ],
  },
  {
    name: "Query Router",
    main: true,
    parts: [
      { label: "Classify", icon: GitBranch },
      { label: "Pick query", icon: ListChecks },
      { label: "Validate", icon: ShieldCheck },
    ],
  },
  {
    name: "SQL Engine",
    parts: [
      { label: "SELECT", icon: Code },
      { label: "JOIN", icon: Merge },
      { label: "GROUP BY", icon: Layers },
    ],
  },
  {
    name: "Shop Insights",
    parts: [
      { label: "Top sellers", icon: BarChart3 },
      { label: "Slow movers", icon: TrendingDown },
      { label: "Returns", icon: Undo2 },
    ],
  },
];
