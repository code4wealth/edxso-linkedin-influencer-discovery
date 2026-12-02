export const API = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000").replace(/\/+$/, "");
export const runPath = (id: string) => `/api/runs/${encodeURIComponent(id)}`;
export const exportUrl = (id: string, format: "csv" | "json") => `${API}${runPath(id)}/export?format=${format}`;

export async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(API + path, { ...options, cache: "no-store" });
  if (response.status === 422) {
    const body: { detail?: unknown } | null = await response.json().catch(() => null);
    if (typeof body?.detail === "string") throw new Error(body.detail);
  }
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
export const sourceLabels: Record<Source, string> = {
  LABELED_TEST_DATASET: "Labeled test dataset (synthetic, not real LinkedIn data)",
  SUPPLIED: "User-supplied export",
  API: "Licensed provider data",
};
export type AnalysisMethod = "llm+embedding" | "llm+local" | "rules+embedding" | "rules+local";
export type Run = {
  id: string; phrase: string; data_source: Source; warnings: string[];
  status: "queued" | "running" | "awaiting_data" | "completed" | "failed";
  stage_statuses: Record<string, string>;
  created_at: string | null;
  finished_at?: string | null;
  no_match_message?: string | null;
  analysis_method?: AnalysisMethod | "mixed" | null;
  analysis_methods?: AnalysisMethod[];
  analysis_quality?: "full" | "reduced" | "partial" | "degraded" | "unknown";
  config?: { extracted_commenters?: number };
};

export type Post = {
  id: string; url: string; author_name: string; posted_at: string | null; snippet: string;
  phrase_match: "exact" | "variant" | "tokens_all" | "tokens_partial" | "none";
  comments_retrieved: number;
  comment_count_reported: number | null; expected_comment_count: number | null;
  comment_completeness: "completeness unverified" | "fewer than reported" | "more than reported" | "matches reported count";
  author_headline?: string | null;
};
export type Person = {
  id: string; display_name: string; profile_url: string | null; role: string | null;
  profile_link_missing: boolean;
  organization: string | null; location: string | null; persona_label: string; rank: number;
  evidence_level?: "supported" | "partial" | "insufficient_evidence" | "clear_non_match" | null;
  persona_fit: number; multi_school_reach: number; engagement_depth: number; total_score: number;
  explanation: string; weak_identity: boolean; needs_review: boolean;
  analysis_method?: AnalysisMethod | null;
  provisional?: boolean;
  is_test_record: boolean;
  headline: string | null;
  signals?: { school_ecosystem_signals?: string[] };
  posts: (Post & { comments: { link_id: string; comment_excerpt: string; commented_at: string | null }[] })[];
};
