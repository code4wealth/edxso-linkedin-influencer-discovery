export const API = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000").replace(/\/+$/, "");
export const runPath = (id: string) => `/api/runs/${encodeURIComponent(id)}`;
export const exportUrl = (id: string, format: "csv" | "json") => `${API}${runPath(id)}/export?format=${format}`;

export async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(API + path, { ...options, cache: "no-store" });
  if (!response.ok) throw new Error(`API request failed (HTTP ${response.status}).`);
  return response.json() as Promise<T>;
}

export function httpsUrl(value: string | null) {
  if (!value) return null;
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password ? url.href : null;
  } catch {
    return null;
  }
}

export const dateLabel = (value: string | null) => value ? `${value.slice(0, 10)} UTC` : "Date unavailable";

export function relativeDate(value: string | null, now: number) {
  if (!value || !Number.isFinite(Date.parse(value))) return "Date unavailable";
  const days = Math.floor((now - Date.parse(value)) / 86_400_000);
  if (days < 0) return dateLabel(value);
  if (days === 0) return "Today";
  const [amount, unit] = days >= 365 ? [Math.floor(days / 365), "year"] : days >= 30 ? [Math.floor(days / 30), "month"] : [days, "day"];
  return `${amount} ${unit}${amount === 1 ? "" : "s"} ago`;
}

export type Mode = "test" | "supplied" | "api";
export type Source = "LABELED_TEST_DATASET" | "SUPPLIED" | "API";
export type Provider = { mode: Mode; configured: boolean };
export type SourceLabel = "LABELED_TEST_DATASET" | "REAL_CURATED_DATASET" | "SUPPLIED_URLS" | "COMPLIANT_API" | "SUPPLIED";
export type Run = {
  id: string; phrase: string; data_source: Source; warnings: string[];
  status: "queued" | "running" | "awaiting_data" | "completed" | "failed";
  stage_statuses: Record<string, string>;
  created_at: string | null;
  finished_at?: string | null;
  config?: { supplied_input?: "configured_file" | "payload" };
};

export function runSource(run: Run): SourceLabel {
  if (run.data_source === "API") return "COMPLIANT_API";
  if (run.data_source !== "SUPPLIED") return run.data_source;
  if (run.config?.supplied_input === "configured_file") return "REAL_CURATED_DATASET";
  if (run.config?.supplied_input === "payload") return "SUPPLIED_URLS";
  return "SUPPLIED";
}
export type Post = {
  id: string; url: string; author_name: string; posted_at: string | null; snippet: string;
  phrase_match: "exact" | "variant" | "none"; comments_retrieved: number;
  comment_count_reported: number | null; expected_comment_count: number | null;
  author_headline?: string | null;
};
export type Person = {
  id: string; display_name: string; profile_url: string | null; role: string | null;
  organization: string | null; location: string | null; persona_label: string; rank: number;
  persona_fit: number; multi_school_reach: number; engagement_depth: number; total_score: number;
  explanation: string; weak_identity: boolean; needs_review: boolean;
  is_test_record: boolean;
  headline: string | null;
  signals?: { school_ecosystem_signals?: string[] };
  posts: (Post & { comments: { link_id: string; comment_excerpt: string; commented_at: string | null }[] })[];
};
