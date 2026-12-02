import { Fingerprint } from "lucide-react";
import type { Run } from "./api-client";
import { runAnalysisLabel } from "./discovery";

export function RunAnalysisNotice({ run }: { run: Run | null }) {
  const label = runAnalysisLabel(run);
  if (!label) return null;

  const reduced = run?.analysis_quality === "reduced";
  return <p className="source-note" role={reduced ? "status" : undefined}>
    <Fingerprint size={15} aria-hidden="true" />
    <span>Analysis method: <code>{label}</code></span>
    {reduced && <span>Reduced quality: local fallback used. Scores are provisional.</span>}
  </p>;
}
