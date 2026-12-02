import assert from "node:assert/strict";
import { test } from "node:test";
import { renderToStaticMarkup } from "react-dom/server";
import type { Run } from "../app/api-client";
import { RunAnalysisNotice } from "../app/run-analysis-notice";

const run: Run = {
  id: "fixture",
  phrase: "K12 B2B Sales",
  data_source: "LABELED_TEST_DATASET",
  status: "completed",
  stage_statuses: { analysis: "completed", ranking: "completed" },
  created_at: null,
  warnings: [],
};

test("a completed local fallback displays a status warning and method", () => {
  const result = renderToStaticMarkup(<RunAnalysisNotice run={{
    ...run, analysis_method: "rules+local", analysis_quality: "reduced",
  }} />);

  assert.match(result, /role="status"/);
  assert.match(result, /<code>rules\+local<\/code>/);
  assert.match(result, /Reduced quality: local fallback used/);
  assert.doesNotMatch(result, /Discovery failed|Set LLM_BASE_URL/);
});

test("full analysis does not show the fallback warning", () => {
  const result = renderToStaticMarkup(<RunAnalysisNotice run={{
    ...run, analysis_method: "llm+embedding", analysis_quality: "full",
  }} />);

  assert.match(result, /<code>llm\+embedding<\/code>/);
  assert.doesNotMatch(result, /Reduced quality/);
});
