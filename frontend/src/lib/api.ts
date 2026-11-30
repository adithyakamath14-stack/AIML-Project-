export type User = { id: number; email: string; shop_name: string; role: "owner" | "admin"; created_at: string; last_login: string | null };

export type DatasetStats = {
  rows_read: number;
  rows_sales: number;
  rows_returns: number;
  rows_products: number; // distinct products in the file
  rows_skipped: number;
  skipped: Record<string, number>;
  date_min: string;
  date_max: string;
  currency: string;
};
export type Dataset = { file_name: string; uploaded_at: string; stats: DatasetStats };

export type UploadPreview = {
  token: string;
  file_name: string;
  columns: string[];
  mapping: Record<string, string | null>;
  day_first: boolean;
  date_format_certain: boolean;
  sample: string[][];
  required: string[];
  optional: string[];
  currency: string;
  currencies: string[];
};

export type Suggestion = { id: string; title: string; query_type: string; sql: string };
export type SqlRun = {
  name: string;
  sql: string;
  params: (string | number)[];
  safety?: { passed: boolean; reason: string; checks: string[] };
};
export type QueryAnswer = {
  title: string;
  headline: string;
  columns: string[];
  rows: (string | number)[][];
  used: string[];
  notes: string[];
  sql: SqlRun[];
};
export type CompareMethod = {
  key: "baseline" | "D";
  name: string;
  risk: number;
  threshold: number;
  decision: "answers" | "asks";
  outcome: string;
  query_type: string | null;
  headline: string;
  columns: string[];
  rows: (string | number)[][];
  more_rows: number;
  used: string[];
  notes: string[];
  suggestions: string[];
  sql: SqlRun[];
};
export type CompareResult = {
  question: string;
  route: string;
  router_probabilities: Record<string, number>;
  same_decision: boolean;
  methods: CompareMethod[];
};
export type AskResult = {
  question: string;
  kind: "answer" | "choose" | "refuse" | "general" | "ask_period";
  message: string;
  suggestions: Suggestion[];
  active: string | null;
  answer: QueryAnswer | null;
  trace: { route: string; risk: number; threshold: number };
};

export type AdminEvent = {
  id: number;
  user_id: number | null;
  email: string | null;
  shop_name: string | null;
  kind: string;
  summary: string;
  created_at: string;
  detail: Record<string, unknown>;
};
export type AdminOwner = {
  id: number;
  email: string;
  shop_name: string;
  created_at: string;
  last_login: string | null;
  file_name: string | null;
  uploaded_at: string | null;
  stats: DatasetStats | null;
  questions: number;
};

export type DataTableName = "sales" | "returns" | "products";
export type OwnerData = {
  owner: User;
  file_name: string;
  stats: DatasetStats;
  table: DataTableName;
  total: number;
  offset: number;
  page_size: number;
  columns: string[];
  rows: (string | number | null)[][];
};

export type DatabaseTable = "activity" | "owners";
export type DatabasePage = { table: DatabaseTable; columns: string[]; rows: (string | number | null)[][]; total: number; offset: number; page_size: number };

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export async function api<T>(path: string, options: { method?: string; json?: unknown; form?: FormData } = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method: options.method ?? (options.json !== undefined || options.form ? "POST" : "GET"),
      credentials: "same-origin",
      headers: options.json !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: options.form ?? (options.json !== undefined ? JSON.stringify(options.json) : undefined),
    });
  } catch {
    throw new ApiError("Cannot reach the server. Check that the backend is running.", 0);
  }
  const text = await response.text();
  let data: { detail?: unknown } | null = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    throw new ApiError("Cannot reach the server. Check that the backend is running.", response.status);
  }
  if (!response.ok) {
    const detail = typeof data?.detail === "string" ? data.detail : "Please check what you entered and try again.";
    throw new ApiError(detail, response.status);
  }
  return data as T;
}

export const errorText = (error: unknown) => (error instanceof Error ? error.message : "Something went wrong. Please try again.");

export const shortDate = (value: string | null) =>
  value ? new Date(value).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "Never";
