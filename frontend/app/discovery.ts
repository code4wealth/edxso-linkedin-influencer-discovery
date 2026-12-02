import { useSyncExternalStore } from "react";
import type { Person, Run } from "./api-client";

export const displayHighFit = 80;
export const fitTier = (person: Pick<Person, "total_score" | "needs_review" | "analysis_method">) => person.needs_review && !person.analysis_method?.startsWith("rules+") ? "review" : person.total_score >= displayHighFit ? "high" : person.total_score >= 50 ? "moderate" : "low";
export const isProvisional = (person: Pick<Person, "needs_review" | "provisional">) => person.provisional ?? person.needs_review;
export function runAnalysisLabel(run: Run | null) {
  const methods = run?.analysis_methods?.join(", ");
  if (run?.analysis_method === "mixed" && methods) return `Mixed: ${methods}`;
  return run?.analysis_method ?? (methods ? `Recorded: ${methods}` : null);
}
export const human = (value: string) => value.replaceAll("_", " ");
export const evidenceLabels = {
  supported: "Supported role evidence",
  partial: "Partial role evidence",
  insufficient_evidence: "Insufficient evidence",
  clear_non_match: "Clear non-match",
};
export const initials = (name: string) => name.trim().split(/\s+/).filter(Boolean).slice(0, 2).map(word => [...word][0]).join("").toUpperCase() || "?";

export function normalizePhrase(value: string) {
  // Match Python's whitespace splitting, including its four extra separator characters.
  return value.split(/[\p{White_Space}\u001c-\u001f]+/u).filter(Boolean).join(" ");
}

export function validatePhrase(value: string) {
  const phrase = normalizePhrase(value);
  if (!phrase) return { phrase, error: "Search phrase must not be empty." };
  const length = [...phrase].length;
  if (length < 3 || length > 120) return { phrase, error: "Search phrase must have 3-120 characters." };
  const text = phrase.replace(/[0-9#*]\uFE0F?\u20E3/gu, "");
  if ((text.match(/[\p{L}\p{Nd}]/gu)?.length ?? 0) < 2) {
    return { phrase, error: "Search phrase must contain at least two letters or digits." };
  }
  return { phrase };
}

const motionQuery = "(prefers-reduced-motion: reduce)";
function subscribeToMotion(callback: () => void) {
  const media = window.matchMedia(motionQuery);
  media.addEventListener("change", callback);
  return () => media.removeEventListener("change", callback);
}
export const useReducedMotion = () => useSyncExternalStore(subscribeToMotion, () => window.matchMedia(motionQuery).matches, () => true);

export const stages = [
  ["phrase_input", "Phrase input"],
  ["post_discovery", "Post discovery"],
  ["commenter_extraction", "Commenter extraction"],
  ["analysis", "AI context analysis"],
  ["ranking", "Relevance gate"],
  ["results", "Ranked output & export"],
] as const;

export function stageState(key: typeof stages[number][0], run: Run | null, loading: boolean, loaded: boolean) {
  if (key === "results") {
    if (run?.no_match_message) return "skipped";
    return loaded ? "completed" : loading && run?.status === "completed" ? "running" : "pending";
  }
  const state = run?.stage_statuses[key];
  return key === "phrase_input" && loading && (!run || run.status === "queued") ? "running" : state ?? "pending";
}

export const personas = [
  { id: "consultants", label: "School consultants", values: ["consultant_advisor"] },
  { id: "principals", label: "Former principals", values: ["former_principal"] },
  { id: "trustees", label: "Trustees & owners", values: ["trustee", "school_director_owner"] },
  { id: "networks", label: "Multi-school leaders", values: ["network_operator", "multi_school_professional"] },
  { id: "edtech", label: "EdTech leaders", values: ["edtech_entrepreneur"] },
  { id: "school-leaders", label: "Principals, directors & trustees", values: ["former_principal", "school_director_owner", "trustee"] },
];

export const inPersona = (person: Person, id: string) =>
  (personas.find(group => group.id === id)?.values ?? [id]).includes(person.persona_label);

export type Filters = { query: string; field: "" | "role" | "organization"; post: string; min: number; multi: boolean; persona: string; signal: string; classified: boolean };
export const emptyFilters: Filters = { query: "", field: "", post: "", min: 0, multi: false, persona: "", signal: "", classified: false };

export function matchesFilters(person: Person, filters: Filters, phrase: string) {
  const query = filters.query.trim().toLowerCase();
  const searchFields = filters.field ? [person[filters.field]] : [phrase, person.display_name, person.role, person.organization, person.location, person.headline,
    ...person.posts.flatMap(post => [post.author_name, post.author_headline, post.snippet])];
  return person.total_score >= filters.min &&
    (!filters.classified || fitTier(person) !== "review") &&
    (!filters.multi || person.posts.length >= 2) &&
    (!filters.post || person.posts.some(post => post.id === filters.post)) &&
    (!filters.persona || inPersona(person, filters.persona)) &&
    (!filters.signal || person.signals?.school_ecosystem_signals?.some(signal => signal.trim().toLowerCase() === filters.signal)) &&
    (!query || searchFields.some(value => value?.toLowerCase().includes(query)));
}
