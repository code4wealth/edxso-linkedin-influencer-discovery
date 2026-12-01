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

export type Mode = "test" | "supplied" | "api";
export type Source = "LABELED_TEST_DATASET" | "SUPPLIED" | "API";
export const sourceFor: Record<Mode, Source> = { test: "LABELED_TEST_DATASET", supplied: "SUPPLIED", api: "API" };
export type Provider = { mode: Mode; configured: boolean };
export type Run = {
  id: string; phrase: string; data_source: Source; warnings: string[];
  status: "queued" | "running" | "awaiting_data" | "completed" | "failed";
  stage_statuses: Record<string, string>;
  created_at: string | null;
};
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
