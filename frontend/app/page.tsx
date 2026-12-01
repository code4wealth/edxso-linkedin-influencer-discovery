"use client";

import { useEffect, useState, type FormEvent } from "react";
import { motion, useReducedMotion } from "framer-motion";
import { ArrowDownToLine, ArrowRight, ChevronDown, FileJson, Files, Fingerprint, Network, Search, ShieldCheck } from "lucide-react";
import { httpsUrl, request, runPath, sourceFor, type Mode, type Person, type Post, type Provider, type Run, type Source } from "./api-client";
import { Downloads, Workbench } from "./workbench";

const phrases = ["K12 B2B Sales", "School ERP Adoption", "K12 Franchise"];
const modes = [
  { id: "curated", label: "Real Curated Data", mode: "supplied", help: "Use the authorised dataset configured on the backend." },
  { id: "inline", label: "Supplied URLs", mode: "supplied", help: "Supply post and comment records with their source URLs." },
  { id: "test", label: "Labeled Test Dataset", mode: "test", help: "Synthetic records for testing. No real LinkedIn data." },
  { id: "api", label: "Compliant API", mode: "api", help: "Search through a configured, licensed data provider." },
] as const;
const sourceLabels: Record<Source, string> = {
  LABELED_TEST_DATASET: "Synthetic test data · not real LinkedIn data",
  SUPPLIED: "Authorised user-supplied data",
  API: "Licensed provider data",
};
const steps = [
  { icon: Search, title: "Input a search phrase", text: "Choose a K–12 topic and an authorised source. Discovery selects the most recent matching posts available there." },
  { icon: Network, title: "Extract and deduplicate", text: "Each person appears once, with a link back to every source post they commented on." },
  { icon: Fingerprint, title: "Rank by context and export", text: "Compare persona fit, school reach, and engagement. Export scores with the evidence behind them." },
];

function Brand() {
  return <a href="#top" className="brand" aria-label="EDXSO School Influencer Discovery home">
    <span className="brand-mark"><svg viewBox="0 0 32 32" fill="none" aria-hidden="true"><path d="M6 10.5 16 5l10 5.5L16 16 6 10.5Z" fill="currentColor" /><path d="m6 16 10 5.5L26 16M6 21.5 16 27l10-5.5" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" /></svg></span>
    <span><b>EDXSO</b><small>School Influencer Discovery</small></span>
  </a>;
}

function ResearchGraphic() {
  return <div className="research-graphic" aria-hidden="true" data-visual>
    <div className="graphic-title"><span>EDXSO / RESEARCH MAP</span><span>01—06</span></div>
    <svg viewBox="0 0 420 345" fill="none" preserveAspectRatio="xMidYMid slice">
      <defs><radialGradient id="map-glow"><stop stopColor="#5ef0cb" stopOpacity=".32" /><stop offset="1" stopColor="#5ef0cb" stopOpacity="0" /></radialGradient></defs>
      <ellipse cx="255" cy="185" rx="150" ry="130" fill="url(#map-glow)" />
      <g stroke="#8cf5d5" strokeOpacity=".24" transform="rotate(-24 223 177)">
        <ellipse cx="223" cy="177" rx="174" ry="112" /><ellipse cx="223" cy="177" rx="147" ry="94" />
        <ellipse cx="223" cy="177" rx="119" ry="75" /><ellipse cx="223" cy="177" rx="91" ry="57" />
        <ellipse cx="223" cy="177" rx="62" ry="40" />
      </g>
      <g stroke="#a9f9e2" strokeWidth="1.4"><path d="M102 112h53l68 65 77-71h37M223 177l46 65h58" /><circle cx="223" cy="177" r="30" strokeOpacity=".6" /></g>
      <g fill="#cefdf0"><circle cx="155" cy="112" r="4" /><circle cx="300" cy="106" r="4" /><circle cx="269" cy="242" r="4" /></g>
      <rect x="207" y="161" width="32" height="32" rx="8" fill="#c3f9dd" /><path d="m215 177 8-5 8 5-8 5-8-5Zm1 5 7 4 7-4" stroke="#12453b" strokeWidth="1.4" strokeLinejoin="round" />
      <g className="graphic-label"><text x="71" y="103">POSTS</text><text x="308" y="96">PEOPLE</text><text x="281" y="232">EVIDENCE</text></g>
    </svg>
    <div className="graphic-footer"><span><i /> SOURCE TRACEABILITY</span><span>EDUCATION INTELLIGENCE</span></div>
  </div>;
}

function suppliedPayload(text: string, urls: string, phrase: string) {
  let data: { posts?: unknown; comments?: unknown } | null;
  try { data = JSON.parse(text); } catch { throw new Error("Choose a JSON file or paste valid JSON with posts and comments arrays."); }
  if (!Array.isArray(data?.posts) || !data.posts.length || !Array.isArray(data.comments) || !data.comments.length) {
    throw new Error("Supplied JSON needs non-empty posts and comments arrays. URLs alone cannot provide comments.");
  }
  const requested = urls.split(/\s+/).filter(Boolean);
  if (!requested.length) return { phrase, posts: data.posts, comments: data.comments };
  const allowed = new Set(requested.map(httpsUrl));
  if (allowed.has(null)) throw new Error("Enter valid HTTPS post URLs, one per line.");
  const posts = data.posts.filter(post => typeof post?.url === "string" && allowed.has(httpsUrl(post.url)));
  const matched = new Set(posts.map(post => httpsUrl(post.url)));
  if (matched.size !== allowed.size) throw new Error("Every pasted URL must match a post in the supplied JSON.");
  const comments = data.comments.filter(comment => typeof comment?.post_url === "string" && matched.has(httpsUrl(comment.post_url)));
  const withComments = new Set(comments.map(comment => httpsUrl(comment.post_url)));
  if (withComments.size !== matched.size) throw new Error("Each selected post needs its comment records in the JSON.");
  return { phrase, posts, comments };
}

export default function Home() {
  const [phrase, setPhrase] = useState(phrases[0]);
  const [modeId, setModeId] = useState<(typeof modes)[number]["id"]>("test");
  const [providerOptions, setProviderOptions] = useState<Provider[]>([]);
  const [history, setHistory] = useState<Run[]>([]);
  const [active, setActive] = useState<{ id: string; source?: Source } | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [results, setResults] = useState<{ posts: Post[]; people: Person[] } | null>(null);
  const [pasted, setPasted] = useState("");
  const [urls, setUrls] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<{ message: string; runId?: string } | null>(null);
  const [connectionError, setConnectionError] = useState("");
  const [runError, setRunError] = useState("");
  const [retry, setRetry] = useState(0);
  const reduced = useReducedMotion();
  const selected = modes.find(item => item.id === modeId)!;
  const source = run?.data_source ?? active?.source ?? sourceFor[selected.mode];
  const waiting = run?.status === "awaiting_data";
  const finished = run?.status === "completed" || run?.status === "failed";
  const loading = busy || (!!active && !runError && !waiting && (!finished || (run?.status === "completed" && !results)));
  const unavailable = modeId !== "inline" && providerOptions.some(provider => provider.mode === selected.mode && !provider.configured);
  const pending = busy || (!!active && (!run ? !runError : run.status === "queued" || run.status === "running"));

  useEffect(() => {
    const controller = new AbortController();
    const options = { signal: controller.signal };
    Promise.allSettled([request<Run[]>("/api/runs", options), request<Provider[]>("/api/providers", options)]).then(([runs, providers]) => {
      if (controller.signal.aborted) return;
      if (runs.status === "fulfilled") {
        setHistory(runs.value);
        const latest = runs.value[0];
        if (latest) setActive(previous => previous ?? { id: latest.id, source: latest.data_source });
      }
      if (providers.status === "fulfilled") setProviderOptions(providers.value);
      setConnectionError(runs.status === "rejected" || providers.status === "rejected" ? "Could not load run history or source availability. Check the API connection." : "");
    });
    return () => controller.abort();
  }, [retry]);

  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    const options = { signal: controller.signal };
    const path = runPath(active.id);
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const current = await request<Run>(path, options);
        if (controller.signal.aborted) return;
        setRun(current);
        setHistory(items => items.some(item => item.id === current.id) ? items.map(item => item.id === current.id ? current : item) : [current, ...items]);
        if (current.status === "completed") {
          const [posts, people] = await Promise.all([request<Post[]>(`${path}/posts`, options), request<Person[]>(`${path}/commenters`, options)]);
          if (!controller.signal.aborted) setResults({ posts, people });
        } else if (current.status === "queued" || current.status === "running") {
          timer = setTimeout(load, 1500);
        }
      } catch {
        if (!controller.signal.aborted) setRunError("Could not load the selected run. Retry to reconnect or select another run.");
      }
    }
    void load();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [active, retry]);

  function selectRun(id: string, dataSource?: Source) {
    setRun(null);
    setResults(null);
    setRunError("");
    setActive(id ? { id, source: dataSource ?? history.find(item => item.id === id)?.data_source } : null);
  }

  async function submit(event: FormEvent<HTMLFormElement>, awaitingId?: string) {
    event.preventDefault();
    setFormError(null);
    setBusy(true);
    try {
      const topic = (awaitingId ? run?.phrase ?? phrase : phrase).trim().replace(/\s+/g, " ");
      if ([...topic].length < 3 || [...topic].length > 120) throw new Error("Enter a search phrase of 3–120 characters.");
      const inline = Boolean(awaitingId) || modeId === "inline";
      const payload = inline ? suppliedPayload(pasted.trim() || (file ? await file.text() : ""), urls, topic) : undefined;
      const mode: Mode = awaitingId ? "supplied" : selected.mode;
      const created = await request<{ run_id: string }>(awaitingId ? `${runPath(awaitingId)}/supplied` : "/api/discover", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(awaitingId ? payload : { phrase: topic, mode, supplied_data: payload, use_configured_supplied_file: modeId === "curated" }),
      });
      selectRun(created.run_id, sourceFor[mode]);
      setFile(null); setPasted(""); setUrls("");
      document.getElementById("workflow")?.scrollIntoView({ behavior: reduced ? "instant" : "smooth" });
    } catch (error) {
      const message = error instanceof TypeError ? "Could not reach the discovery API. Check the backend connection." : error instanceof Error ? error.message : "Could not start discovery.";
      setFormError({ message, runId: awaitingId });
    } finally { setBusy(false); }
  }

  const suppliedFields = <div className="supplied-fields">
    <label>Supplied JSON file<input type="file" accept=".json,application/json" onChange={event => { setFile(event.target.files?.[0] ?? null); setPasted(""); }} /></label>
    <label>Or paste JSON<textarea rows={4} placeholder={'{"posts": […], "comments": […]}'} value={pasted} onChange={event => setPasted(event.target.value)} /></label>
    <label>Post URLs to include (optional)<textarea rows={2} placeholder="One HTTPS URL per line" value={urls} onChange={event => setUrls(event.target.value)} /></label>
    <p>URLs select posts already present in your JSON. Include the matching comment records.</p>
  </div>;
  const exportId = results ? active?.id : undefined;

  return <>
    <a className="skip-link" href="#main">Skip to discovery</a>
    <header className="nav site-header" id="top"><div className="wrap header-inner">
      <Brand />
      <nav aria-label="Main navigation"><a href="#workflow">Workflow</a><a href="#source-posts">Source Posts</a><a href="#ranked">Ranked Influencers</a><a href="#compliance">Compliance</a></nav>
      <div className="header-actions"><div className="governance" role="status" title={sourceLabels[source]}><i /><div><span>DATA_SOURCE</span><code>{source}</code></div></div><a className="button nav-export" href="#compliance"><ArrowDownToLine size={15} /> Export Results</a></div>
    </div></header>
    <main id="main">
      <section className="hero" aria-labelledby="hero-title" data-enter><div className="wrap hero-inner">
        <div className="hero-copy"><span className="eyebrow hero-eyebrow"><i /> K–12 MARKET INTELLIGENCE</span>
          <h1 id="hero-title">Turn K–12 LinkedIn Conversations Into <em>Ranked School Decision-Makers.</em></h1>
          <p className="hero-subtitle">Enter any education topic phrase to discover recent posts, deduplicate commenters with full post traceability, and rank school ecosystem leaders with AI.</p>
          <form onSubmit={event => void submit(event)} className="command-form">
            <div className="command"><label><Search size={20} /><span className="sr-only">Education search phrase</span><input value={phrase} maxLength={120} onChange={event => setPhrase(event.target.value)} required /></label><button className="button primary" disabled={pending || unavailable}>{pending ? "Discovery in progress" : "Run Discovery"}<ArrowRight size={17} /></button></div>
            <div className="quick"><span>TRY A TOPIC</span>{phrases.map(topic => <button type="button" key={topic} onClick={() => setPhrase(topic)}>{topic}</button>)}</div>
            <div className="mode-selector" role="group" aria-label="Data ingestion mode">{modes.map(item => <button key={item.id} type="button" aria-pressed={item.id === modeId} onClick={() => { setModeId(item.id); setFormError(null); }}>
              {item.id === modeId && <motion.span layoutId="mode-pill" className="mode-pill" transition={reduced ? { duration: 0 } : { type: "spring", stiffness: 355, damping: 32 }} />}<span>{item.label}</span>
            </button>)}</div>
            <p className="mode-help"><ShieldCheck size={15} /> {selected.help}</p>
            {modeId === "inline" && <details className="input-drawer" open><summary><FileJson size={17} /> Add supplied URLs or JSON <ChevronDown size={15} /></summary>{suppliedFields}</details>}
            {unavailable && <p className="notice" role="status">{selected.label} is not configured on the backend.</p>}
            {formError && !formError.runId && <p className="notice error" role="alert">{formError.message}</p>}
          </form>
        </div>
        <ResearchGraphic />
      </div></section>

      <section className="showcase" aria-label="Discovery results"><div className="wrap">
        {(runError || connectionError) && <div className="notice error connection" role="alert">{runError || connectionError}<button className="button button-outline" type="button" onClick={() => { setRunError(""); setRetry(value => value + 1); }}>Retry connection</button></div>}
        <Workbench key={active?.id ?? "empty"} history={history} activeId={active?.id ?? ""} selectRun={selectRun} run={run}
          posts={results?.posts ?? []} people={results?.people ?? []} loaded={Boolean(results)} loading={loading} awaitingInput={waiting && run ?
            <form className="input-drawer waiting-form" onSubmit={event => void submit(event, run.id)}><h3>Supply data for this run</h3>{suppliedFields}
              <button className="button primary" disabled={busy}>Submit supplied data <ArrowRight size={16} /></button>{formError?.runId === run.id && <p className="notice error" role="alert">{formError.message}</p>}</form> : null} />
      </div></section>

      <section className="process wrap" aria-labelledby="process-title"><div className="process-heading"><span className="eyebrow">THE RESEARCH METHOD</span><h2 id="process-title">How it works</h2></div>
        <ol>{steps.map(({ icon: Icon, title, text }, index) => <li key={title}><div className="step-symbol"><Icon size={21} /><span>0{index + 1}</span></div><h3>{title}</h3><p>{text}</p></li>)}</ol>
      </section>
      <section className="compliance wrap" id="compliance" aria-labelledby="compliance-title"><div className="compliance-panel">
        <div><span className="eyebrow"><ShieldCheck size={17} /> CLARITY OVER CHAOS</span><h2 id="compliance-title">Ready For Traceable K–12 Outreach?</h2><p>Use authorised supplied records, a licensed API, or the labeled synthetic dataset. Exports carry the data source, score breakdown, and links back to each post.</p></div>
        <div className="compliance-actions"><Downloads id={exportId} label="Download" />{!exportId && <small>Complete or select a finished run to download.</small>}<details><summary><Files size={15} /> Export schema</summary><p>CSV has one row per comment link. JSON groups comments under posts and people. Both carry the run ID, data source, rank, scoring factors, and source references.</p></details></div>
      </div></section>
    </main>
    <footer className="closing wrap site-footer"><Brand /><p>K–12 outreach research</p><a href="#top">Back to top ↑</a></footer>
  </>;
}
