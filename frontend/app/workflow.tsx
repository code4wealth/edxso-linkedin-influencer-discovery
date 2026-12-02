"use client";

import { useEffect, useId, useLayoutEffect, useRef, type ReactNode } from "react";
import { motion, useIsPresent } from "framer-motion";
import { Activity, Check, CircleAlert, Files, Fingerprint, GitBranch, Search, ShieldCheck, Users, X } from "lucide-react";
import { sourceLabels, type Person, type Post, type Run, type Source } from "./api-client";
import { displayHighFit, fitTier, human, isProvisional, runAnalysisLabel, stageState, stages, useReducedMotion } from "./discovery";

const icons = [Search, Files, Users, Fingerprint, GitBranch, ShieldCheck];

type Progress = { run: Run | null; phrase: string; posts: Post[]; people: Person[]; loading: boolean; loaded: boolean };

function stageSummaries({ run, phrase, posts, people, loaded }: Progress) {
  const formats = people.some(person => person.posts.some(post => post.comments.length > 0)) ? "CSV and JSON available" : "JSON available";
  return [
    run?.phrase || phrase || "Enter a search phrase",
    loaded ? `${posts.length} source posts retrieved` : "Match the phrase against the source",
    loaded ? `${run?.config?.extracted_commenters ?? people.length} unique commenters` : "Merge duplicate profiles",
    run?.stage_statuses.analysis === "skipped" ? "Skipped" : runAnalysisLabel(run) ?? "Profile similarity and persona scoring",
    run?.stage_statuses.ranking === "skipped" ? "Skipped" : "Order leads by relevance",
    run?.no_match_message ? "No ranked exports" : loaded ? formats : "Prepare traceable exports",
  ];
}

export function StageLog(progress: Progress) {
  const summaries = stageSummaries(progress);
  return <ol className="stage-log" aria-label="Six-stage pipeline progress">{stages.map(([key, label], index) => {
    const { run, loading, loaded } = progress;
    const state = stageState(key, run, loading, loaded);
    return <li key={key} data-state={state} aria-current={state === "running" ? "step" : undefined}>
      <span className="stage-dot" aria-hidden="true">{state === "completed" ? <Check size={13} /> : state === "failed" ? <CircleAlert size={13} /> : `0${index + 1}`}</span><div><strong>{label}</strong><p>{summaries[index]}</p><span className="sr-only">{state}</span></div>
    </li>;
  })}</ol>;
}

function Connector({ running }: { running: boolean }) {
  const reduced = useReducedMotion();
  return <svg className="connector" width="10" height="13" viewBox="0 0 10 13" aria-hidden="true"><motion.path d="M5 0v13" fill="none" strokeDasharray="2 2"
    animate={running && !reduced ? { strokeDashoffset: [0, -8] } : { strokeDashoffset: 0 }} transition={{ duration: 0.8, repeat: running && !reduced ? 4 : 0 }} /></svg>;
}

export function PipelineInspector({ close, onPerson, source, ...progress }: Progress & { close: () => void; source: Source; onPerson: (person: Person, trigger: HTMLElement) => void }) {
  const { run, people, loading, loaded } = progress;
  const previewTitle = useId();
  const high = people.filter(person => fitTier(person) === "high").length;
  const review = people.filter(person => fitTier(person) === "review").length;
  const seconds = run?.created_at && run.finished_at ? (Date.parse(run.finished_at) - Date.parse(run.created_at)) / 1000 : null;
  const summaries = stageSummaries(progress);
  return <div className="inspector-inner">
    <header className="inspector-header"><div><span className="eyebrow"><Activity size={14} /> Workflow inspector</span><h2 id="pipeline-title">Discovery pipeline</h2></div><button type="button" className="icon-button" aria-label="Close inspector" onClick={close} autoFocus><X size={19} /></button></header>
    <p className="trace-source"><ShieldCheck size={13} /><code>DATA_SOURCE: {source}</code><span>{sourceLabels[source]}</span></p>
    <div className="graph-grid" data-visual>
      <ol className="graph" aria-label="Live six-stage discovery pipeline">{stages.map(([key, label], index) => {
        const Icon = icons[index];
        const state = stageState(key, run, loading, loaded);
        return <li key={key} data-state={state} aria-current={state === "running" ? "step" : undefined}>
          {index > 0 && <Connector running={state === "running"} />}
          <div className="graph-node">
            <span className="graph-icon"><Icon size={16} /></span>
            <div className="node-copy"><h3>{label}</h3><p>{summaries[index]}</p></div>
            <span className="node-state" title={human(state)} aria-label={human(state)}>{state === "completed" ? <Check size={14} /> : state === "failed" ? <CircleAlert size={14} /> : state === "running" ? <Activity size={13} /> : `0${index + 1}`}</span>
          </div>
          {key === "ranking" && state !== "skipped" && <div className="graph-branches">
            <svg viewBox="0 0 200 15" preserveAspectRatio="none" aria-hidden="true"><path d="M100 0v6H50v9 M100 6h50v9" /></svg>
             <span className="branch-high">High fit ≥{displayHighFit}{loaded && <b>{high}</b>}</span>
            <span>Standard fit{loaded && <b>{people.length - high - review}</b>}</span>
          </div>}
        </li>;
      })}</ol>
      {review > 0 && <p className="graph-review">{review} {review === 1 ? "profile needs" : "profiles need"} review.</p>}
    </div>
    <section className="rank-preview" aria-labelledby={previewTitle}>
      <div className="preview-header"><h3 id={previewTitle}>Top ranked preview</h3>{seconds !== null && Number.isFinite(seconds) && seconds >= 0 && <code title="Total elapsed run time">{seconds.toFixed(1)}s</code>}</div>
      {people.length ? <table><thead><tr><th scope="col">Influencer</th><th scope="col">Organization / role</th><th scope="col">Analysis method</th><th scope="col">Score</th></tr></thead><tbody>
        {people.slice(0, 3).map(person => <tr key={person.id}><th scope="row"><button className="person-link" type="button" onClick={event => onPerson(person, event.currentTarget)}>{person.display_name}</button></th>
          <td>{person.organization || person.role || "Not stated"}</td><td><code>{person.analysis_method ?? "Not recorded"}</code></td><td><code>{Number(person.total_score.toFixed(2))}</code>{isProvisional(person) && <small> Provisional</small>}</td></tr>)}
      </tbody></table> : <p className={loading ? "skeleton" : undefined}>{run?.no_match_message ?? (loading ? "Waiting for rankings…" : "Ranked profiles appear here after discovery.")}</p>}
    </section>
  </div>;
}

export function ScoreRing({ person }: { person: Person }) {
  const reduced = useReducedMotion();
  const score = person.total_score;
  const provisional = isProvisional(person);
  const fit = fitTier(person);
  const label = `${score.toFixed(2)} out of 100, ${provisional ? "provisional" : `${fit} fit`}`;
  return <span className={`score-ring ${fit}`} role="img" aria-label={label} title={label}>
    <svg viewBox="0 0 46 46" aria-hidden="true"><circle className="ring-track" cx="23" cy="23" r="19" />
      <motion.circle className="ring-value" cx="23" cy="23" r="19" initial={reduced ? false : { pathLength: 0 }}
        animate={{ pathLength: Math.max(0, Math.min(1, score / 100)) }} transition={{ duration: reduced ? 0 : 0.65 }} />
    </svg><b aria-hidden="true">{Number(score.toFixed(2))}</b>
  </span>;
}

export function SideDrawer({ children, close, titleId, returnFocus }: { children: ReactNode; close: () => void; titleId: string; returnFocus: React.RefObject<HTMLElement | null> }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const reduced = useReducedMotion();
  const present = useIsPresent();
  useLayoutEffect(() => {
    const node = dialog.current;
    if (present && node && !node.open) node.showModal();
  }, [present]);
  useEffect(() => {
    const node = dialog.current;
    const trigger = returnFocus.current ?? document.activeElement;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      node?.close();
      document.body.style.overflow = overflow;
      requestAnimationFrame(() => {
        if (trigger instanceof HTMLElement && trigger.getClientRects().length && !document.querySelector("dialog[open]")) trigger.focus({ preventScroll: true });
      });
    };
  }, [returnFocus]);
  return <dialog ref={dialog} className="inspector-dialog" aria-labelledby={titleId}
    onKeyDown={event => { if (event.key === "Escape") { event.preventDefault(); if (present) close(); } }}
    onCancel={event => { event.preventDefault(); if (present) close(); }}
    onClick={event => { if (present && event.target === event.currentTarget) close(); }}>
    <motion.div className="drawer-surface" initial={reduced ? false : { x: "100%" }} animate={{ x: 0 }} exit={{ x: "100%" }}
      transition={reduced ? { duration: 0 } : { type: "spring", stiffness: 320, damping: 32 }}>{children}</motion.div>
  </dialog>;
}
