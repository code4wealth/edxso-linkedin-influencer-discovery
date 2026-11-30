"use client";

import { Fragment, useEffect, useState, type FormEvent } from "react";
import { API, dateLabel, httpsUrl, request, runPath, sourceFor, type Mode, type Person, type Post, type Provider, type Run, type Source } from "./api-client";

const banners: Record<Source, string> = {
  LABELED_TEST_DATASET: "Synthetic test data, not real LinkedIn data",
  SUPPLIED: "User-supplied data",
  API: "Licensed provider data",
};
const stages = [
  ["phrase_input", "Phrase input"], ["post_discovery", "Post discovery"],
  ["commenter_extraction", "Commenter extraction"], ["analysis", "AI analysis"],
  ["ranking", "Ranking"], ["results", "Results & export"],
];
const human = (value: string) => value.replaceAll("_", " ");
const unknown = (value: string | null) => value || "Unknown";
const friendlyError = (error: unknown) => error instanceof Error && error.message.startsWith("API request failed")
  ? error.message : "Could not reach the API. Check that the backend is running and its CORS origin matches this page.";

function ExternalLink({ url, label, fallback }: { url: string | null; label: string; fallback: string }) {
  const href = httpsUrl(url);
  return href ? <a href={href} target="_blank" rel="noopener noreferrer">{label}</a> : <span>{fallback}</span>;
}

function Score({ label, value, max }: { label: string; value: number; max: number }) {
  return <div className="score"><span>{label}</span><meter aria-label={label} min={0} max={max} value={value} /><span>{value.toFixed(1)} / {max}</span></div>;
}

export default function Home() {
  const [phrase, setPhrase] = useState("K12 B2B Sales");
  const [mode, setMode] = useState<Mode>("test");
  const [file, setFile] = useState<File | null>(null);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [providerError, setProviderError] = useState("");
  const [active, setActive] = useState<{ id: string; source: Source } | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [posts, setPosts] = useState<Post[]>([]);
  const [people, setPeople] = useState<Person[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [persona, setPersona] = useState("");
  const [minScore, setMinScore] = useState("");
  const [open, setOpen] = useState<string[]>([]);

  useEffect(() => {
    const controller = new AbortController();
    request<Provider[]>("/api/providers", { signal: controller.signal }).then(setProviders).catch((error: unknown) => {
      if (!controller.signal.aborted) setProviderError(friendlyError(error));
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    const options = { signal: controller.signal };
    const path = runPath(active.id);
    let timer: ReturnType<typeof setTimeout>;
    async function tick() {
      try {
        const snapshot = await request<Run>(path, options);
        if (options.signal.aborted) return;
        setRun(snapshot);
        setError("");
        if (snapshot.status === "failed" || snapshot.status === "awaiting_data") return;
        if (snapshot.status === "completed") {
          const [found, ranked] = await Promise.all([
            request<Post[]>(`${path}/posts`, options), request<Person[]>(`${path}/commenters`, options),
          ]);
          if (!options.signal.aborted) {
            setPosts(found); setPeople(ranked); setLoaded(true);
          }
          return;
        }
      } catch (error: unknown) {
        if (!options.signal.aborted) setError(friendlyError(error));
        if (error instanceof Error && error.message.endsWith("(HTTP 404).")) return;
      }
      if (!options.signal.aborted) timer = setTimeout(tick, 1500);
    }
    void tick();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [active]);

  const source = run?.data_source ?? active?.source ?? sourceFor[mode];
  const unavailable = mode !== "supplied" && providers.some((provider) => provider.mode === mode && !provider.configured);
  const running = busy || !!(active && (!run || run.status === "running" || run.status === "queued"));
  const visible = people.filter(person => (!persona || person.persona_label === persona) && person.total_score >= Number(minScore));
  const personas = [...new Set(people.map(person => person.persona_label))].sort();

  async function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = phrase.trim().replace(/\s+/g, " ");
    if ([...trimmed].length < 3 || [...trimmed].length > 120) {
      setError("Enter a search phrase of 3–120 characters."); return;
    }
    let suppliedData: unknown;
    setBusy(true); setError("");
    try {
      if (mode === "supplied") {
        try {
          suppliedData = file ? JSON.parse(await file.text()) : undefined;
          if (!suppliedData || typeof suppliedData !== "object" || Array.isArray(suppliedData) ||
              !("posts" in suppliedData) || !Array.isArray(suppliedData.posts) ||
              !("comments" in suppliedData) || !Array.isArray(suppliedData.comments)) throw new Error();
          suppliedData = { ...suppliedData, phrase: trimmed };
        } catch {
          setError("Choose a supplied JSON file containing posts and comments arrays."); return;
        }
      }
      const created = await request<{ run_id: string }>("/api/runs", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ phrase: trimmed, mode, supplied_data: suppliedData }),
      });
      setRun(null); setPosts([]); setPeople([]); setLoaded(false); setOpen([]);
      setPersona(""); setMinScore("");
      setActive({ id: created.run_id, source: sourceFor[mode] });
    } catch (error: unknown) {
      setError(friendlyError(error));
    } finally {
      setBusy(false);
    }
  }

  return <>
    <aside className={`source ${source === "LABELED_TEST_DATASET" ? "source-test" : ""}`} aria-label="Data source">
      <span>{banners[source]}</span><code>{source}</code>
    </aside>
    <main>
      <header><p className="eyebrow">EDXSO / OUTREACH RESEARCH</p><h1>School influencer discovery</h1>
        <p>Rank K–12 outreach candidates and trace every result back to the posts they commented on.</p></header>
      <section className="panel" aria-labelledby="search-heading">
        <h2 id="search-heading">Start a discovery run</h2>
        <form onSubmit={start} className="controls">
          <label className="phrase">Search phrase<input value={phrase} onChange={e => setPhrase(e.target.value)} required disabled={running} /></label>
          <label>Data mode<select value={mode} onChange={e => setMode(e.target.value as Mode)} disabled={running}>
            <option value="test">Synthetic test dataset</option><option value="supplied">User-supplied JSON</option><option value="api">Licensed provider API</option>
          </select></label>
          {mode === "supplied" && <label>Supplied JSON<input type="file" accept=".json,application/json" required disabled={running} onChange={e => setFile(e.target.files?.[0] ?? null)} /></label>}
          <button disabled={running || unavailable}>{running ? "Run in progress…" : "Run discovery"}</button>
        </form>
        {unavailable && <p role="status">The selected provider is not configured on the backend.</p>}
        {providerError && <p className="error">Provider availability: {providerError}</p>}
        {error && <p role="alert" className="error">{error}</p>}
      </section>

      {active && <section className="panel" aria-labelledby="progress-heading">
        <h2 id="progress-heading">Run progress</h2>
        <p role="status" className="muted"><strong>{human(run?.status ?? "queued")}</strong>{run ? ` · ${run.phrase}` : ""}</p>
        <ol className="stages">{stages.map(([key, label]) => {
          const state = key === "results" ? loaded ? "completed" : run?.status === "completed" ? "running" : "pending" : run?.stage_statuses[key] ?? "pending";
          return <li key={key} data-state={state}><span>{label}</span><small>{state}</small></li>;
        })}</ol>
        {!!run?.warnings.length && <div className="warning"><h3>Run warnings</h3><ul>{run.warnings.map((warning, i) => <li key={i}>{warning}</li>)}</ul></div>}
        {run?.status === "awaiting_data" && <p>Run is waiting for a supplied payload.</p>}
      </section>}

      {loaded && active && <>
        <section className="panel" aria-labelledby="posts-heading">
          <h2 id="posts-heading">Discovered posts <span className="muted">({posts.length})</span></h2>
          {!posts.length ? <p>No posts were returned.</p> : <ul className="post-list">{posts.map(post => <li key={post.id}>
            <strong>{post.author_name || "Author unavailable"}</strong> <span className="muted">· {dateLabel(post.posted_at)}</span>
            <p className="url"><ExternalLink url={post.url} label={post.url} fallback={post.url} /></p>
            <p>{post.snippet || "Snippet unavailable"}</p><span className="tag">Phrase match: {post.phrase_match}</span>
            <p className="muted">Comments retrieved: {post.comments_retrieved} · Reported: {post.comment_count_reported ?? "Unknown"} (expected: {post.expected_comment_count ?? "Unknown"})</p>
          </li>)}</ul>}
        </section>

        <section className="panel" aria-labelledby="results-heading">
          <div className="heading-row"><h2 id="results-heading">Ranked commenters</h2><div className="exports">
            <a href={`${API}${runPath(active.id)}/export.csv`}>Export CSV</a><a href={`${API}${runPath(active.id)}/export.json`}>Export JSON</a>
          </div></div>
          <div className="controls">
            <label>Persona filter<select value={persona} onChange={e => setPersona(e.target.value)}><option value="">All personas</option>
              {personas.map(value => <option key={value} value={value}>{human(value)}</option>)}</select></label>
            <label>Minimum score<input type="number" min="0" max="100" step="any" value={minScore} onChange={e => setMinScore(e.target.value)} placeholder="0" /></label>
          </div>
          <p className="muted" role="status">Showing {visible.length} of {people.length} commenters</p>
          {visible.length === 0 ? <p>No ranked commenters match these filters.</p> : <div className="table-wrap" tabIndex={0} role="region" aria-label="Ranked commenters table"><table>
            <thead><tr><th scope="col">Rank</th><th scope="col">Commenter</th><th scope="col">Persona &amp; evidence</th><th scope="col">Score breakdown</th><th scope="col">Total</th><th scope="col">Posts</th></tr></thead>
            <tbody>{visible.map(person => {
              const expanded = open.includes(person.id);
              return <Fragment key={person.id}>
                <tr><td>{person.rank}</td><th scope="row"><ExternalLink url={person.profile_url} label={person.display_name} fallback={person.display_name} />
                  {!httpsUrl(person.profile_url) && <small>Profile URL unavailable</small>}
                  <small>{unknown(person.role)} · {unknown(person.organization)} · {unknown(person.location)}</small>
                  {person.weak_identity && <span className="tag">Weak identity</span>}</th>
                <td><strong>{human(person.persona_label)}</strong> {person.needs_review && <span className="tag">Needs review</span>}<p>{person.explanation}</p></td>
                <td><Score label="Persona fit" value={person.persona_fit} max={50} /><Score label="Multi-school reach" value={person.multi_school_reach} max={30} /><Score label="Engagement depth" value={person.engagement_depth} max={20} /></td>
                <td><strong>{person.total_score.toFixed(2)}</strong></td>
                <td><button type="button" aria-label={`${expanded ? "Hide" : "Show"} posts for ${person.display_name}`} aria-expanded={expanded}
                  onClick={() => setOpen(previous => expanded ? previous.filter(id => id !== person.id) : [...previous, person.id])}>{expanded ? "Hide" : `Show ${person.posts.length}`}</button></td></tr>
                {expanded && <tr className="expanded"><td colSpan={6}><ul className="post-list">{person.posts.map(post => <li key={post.id}>
                  <strong>{post.author_name || "Author unavailable"}</strong> · {dateLabel(post.posted_at)}
                  <p className="url"><ExternalLink url={post.url} label={post.url} fallback={post.url} /></p>
                  <ul>{post.comments.map(comment => <li key={comment.link_id}><blockquote>{comment.comment_excerpt || "Excerpt unavailable"}</blockquote><small>{dateLabel(comment.commented_at)}</small></li>)}</ul>
                </li>)}</ul></td></tr>}
              </Fragment>;
            })}</tbody>
          </table></div>}
        </section>
      </>}
    </main>
  </>;
}
