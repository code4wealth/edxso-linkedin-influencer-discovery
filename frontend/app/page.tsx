"use client";

import { useEffect, useRef, useState, useSyncExternalStore, type FormEvent } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Activity, ArrowDownToLine, ArrowRight, BookOpenCheck, ChartNoAxesCombined, ChevronDown, Database, FileJson, Files, Fingerprint, History, Menu, Moon, Network, PanelLeftClose, PanelLeftOpen, Play, Search, ShieldCheck, Sparkles, Sun, Users, X } from "lucide-react";
import { httpsUrl, request, runPath, sourceLabels, type Mode, type Person, type Post, type Provider, type Run, type Source } from "./api-client";
import { emptyFilters, matchesFilters, useReducedMotion, validatePhrase, type Filters } from "./discovery";
import { RunAnalysisNotice } from "./run-analysis-notice";
import { HeroBannerHeader } from "./HeroBannerHeader";
import { InfluencerTraceabilityDrawer } from "./InfluencerTraceabilityDrawer";
import { Downloads, QuickRefine, Workbench } from "./workbench";
import { PipelineInspector, SideDrawer, StageLog } from "./workflow";

const phrases = ["K12 B2B Sales", "School ERP Adoption", "K12 Franchise"];
const modes = [
  { id: "curated", label: "Configured supplied file", mode: "supplied", source: "SUPPLIED", help: "Use the configured CSV or JSON file. Supply only authorized records." },
  { id: "inline", label: "Supplied URLs / JSON", mode: "supplied", source: "SUPPLIED", help: "Add post and comment records with their source URLs." },
  { id: "test", label: "Labeled test dataset", mode: "test", source: "LABELED_TEST_DATASET", help: "Synthetic records for testing. No real LinkedIn data." },
  { id: "api", label: "Licensed provider API", mode: "api", source: "API", help: "Use the configured provider API. The operator is responsible for data authorization." },
] as const;
const smartViews = [
  { id: "all", label: "All discovered leads", icon: Users, filters: {} },
  { id: "high", label: "High-fit school leaders (80+)", icon: Fingerprint, filters: { min: 80, classified: true } },
  { id: "multi", label: "Multi-post engagers (2+)", icon: Network, filters: { multi: true } },
  { id: "consultants", label: "Consultants & advisors", icon: BookOpenCheck, filters: { persona: "consultants" } },
  { id: "leaders", label: "Principals, directors & trustees", icon: Users, filters: { persona: "school-leaders" } },
];
const dock = [
  { label: "Phrase input", icon: Search, target: "setup-cards" },
  { label: "Source posts", icon: Files, target: "source-posts" },
  { label: "Deduplicated commenters", icon: Users, target: "commenter-kpi" },
  { label: "Persona analysis", icon: Fingerprint, target: "persona-cluster" },
  { label: "Ranked leads", icon: ChartNoAxesCombined, target: "ranked" },
  { label: "CSV/JSON export", icon: ArrowDownToLine, target: "schema" },
];
type Drawer = { kind: "profile"; personId: string; postId?: string; fromPipeline?: boolean } | { kind: "pipeline" | "supplied" };
const emptyDraft = { file: null as File | null, pasted: "", urls: "" };

function subscribeToTheme(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener("edxso-theme", onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener("edxso-theme", onChange);
  };
}

const getDarkMode = () => window.localStorage.getItem("edxso-theme") === "dark";

function Brand() {
  return <a href="#top" className="brand" aria-label="EDXSO School Influencer Discovery home">
    <span className="brand-mark"><svg viewBox="0 0 32 32" fill="none" aria-hidden="true"><path d="M6 10.5 16 5l10 5.5L16 16 6 10.5Z" fill="currentColor" /><path d="m6 16 10 5.5L26 16M6 21.5 16 27l10-5.5" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" /></svg></span>
    <span><b>EDXSO AlignIQ</b><small>School Influencer Discovery</small></span>
  </a>;
}

function suppliedPayload(text: string, urls: string, phrase: string) {
  let data: { posts?: unknown; comments?: unknown; data_source?: unknown } | null;
  try { data = JSON.parse(text); } catch { throw new Error("Choose a JSON file or paste valid JSON with posts and comments arrays."); }
  if (!Array.isArray(data?.posts) || !data.posts.length || !Array.isArray(data.comments) || !data.comments.length) {
    throw new Error("Supplied JSON needs non-empty posts and comments arrays. URLs alone cannot provide comments.");
  }
  if (data.data_source === "LABELED_TEST_DATASET" || [...data.posts, ...data.comments].some(record => record?.data_source === "LABELED_TEST_DATASET")) {
    throw new Error("Labeled synthetic data must use Labeled Test Dataset mode.");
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
  const searchRef = useRef<HTMLInputElement>(null);
  const [phrase, setPhrase] = useState(phrases[0]);
  const [modeId, setModeId] = useState<(typeof modes)[number]["id"]>("test");
  const [providerOptions, setProviderOptions] = useState<Provider[]>([]);
  const [history, setHistory] = useState<Run[]>([]);
  const [active, setActive] = useState<{ id: string; source?: Source } | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [results, setResults] = useState<{ posts: Post[]; people: Person[] } | null>(null);
  const [newDraft, setNewDraft] = useState(emptyDraft);
  const [waitingDraft, setWaitingDraft] = useState(emptyDraft);
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<{ message: string; runId?: string } | null>(null);
  const [connectionError, setConnectionError] = useState("");
  const [runError, setRunError] = useState("");
  const [retry, setRetry] = useState(0);
  const [filters, setFilters] = useState(emptyFilters);
  const [activeNav, setActiveNav] = useState("home");
  const darkMode = useSyncExternalStore(subscribeToTheme, getDarkMode, () => false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [drawer, setDrawer] = useState<Drawer | null>(null);
  const drawerTrigger = useRef<HTMLElement>(null);
  const navButton = useRef<HTMLButtonElement>(null);
  const navCloseButton = useRef<HTMLButtonElement>(null);
  const reduced = useReducedMotion();
  const selected = modes.find(item => item.id === modeId)!;
  const source = run?.data_source ?? active?.source ?? selected.source;
  const waiting = run?.status === "awaiting_data";
  const finished = run?.status === "completed" || run?.status === "failed";
  const loading = busy || (!!active && !runError && !waiting && (!finished || (run?.status === "completed" && !results)));
  const unavailable = modeId !== "inline" && providerOptions.some(provider => provider.mode === selected.mode && !provider.configured);
  const pending = busy || (!!active && (!run ? !runError : run.status === "queued" || run.status === "running"));

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k" && !document.querySelector("dialog[open]")) {
        event.preventDefault();
        setMobileNavOpen(false);
        requestAnimationFrame(() => searchRef.current?.focus());
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    if (!mobileNavOpen) return;
    navCloseButton.current?.focus();
    const mobile = window.matchMedia("(max-width: 850px)");
    function onResize(event: MediaQueryListEvent) {
      if (!event.matches) setMobileNavOpen(false);
    }
    function escape(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      setMobileNavOpen(false);
      requestAnimationFrame(() => navButton.current?.focus());
    }
    mobile.addEventListener("change", onResize);
    window.addEventListener("keydown", escape);
    return () => {
      mobile.removeEventListener("change", onResize);
      window.removeEventListener("keydown", escape);
    };
  }, [mobileNavOpen]);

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
    const saved = history.find(item => item.id === id);
    setRun(null);
    setResults(null);
    setRunError("");
    setFilters(emptyFilters);
    setDrawer(null);
    setWaitingDraft(emptyDraft);
    setActiveNav("home");
    setActive(id ? { id, source: dataSource ?? saved?.data_source } : null);
  }

  function scrollTo(id: string) {
    setMobileNavOpen(false);
    document.getElementById(id)?.scrollIntoView({
      behavior: reduced ? "instant" : "smooth",
      block: "start",
    });
  }

  function navigateToSetup(focus = false) {
    scrollTo("setup-cards");
    if (focus) requestAnimationFrame(() => document.getElementById("phrase-input")?.focus({ preventScroll: true }));
  }

  function openDrawer(view: Drawer, trigger: HTMLElement) {
    if (!drawer) {
      drawerTrigger.current = mobileNavOpen ? navButton.current : trigger;
      if (!mobileNavOpen) trigger.focus({ preventScroll: true });
    }
    setMobileNavOpen(false);
    setDrawer(view);
  }

  function openPerson(person: Person, trigger: HTMLElement, postId?: string) {
    openDrawer({ kind: "profile", personId: person.id, postId, fromPipeline: drawer?.kind === "pipeline" }, trigger);
  }

  function updateFilters(next: Partial<Filters>) {
    setFilters(previous => ({ ...previous, ...next }));
    setActiveNav("ranked");
  }

  function toggleTheme() {
    window.localStorage.setItem("edxso-theme", darkMode ? "light" : "dark");
    window.dispatchEvent(new Event("edxso-theme"));
  }

  async function startDiscovery(awaitingId?: string, nextPhrase?: string) {
    setFormError(null);
    setBusy(true);
    try {
      let topic = awaitingId ? run?.phrase ?? phrase : nextPhrase ?? phrase;
      if (!awaitingId) {
        const validated = validatePhrase(topic);
        if (validated.error) throw new Error(validated.error);
        topic = validated.phrase;
      }
      const inline = Boolean(awaitingId) || modeId === "inline";
      const { pasted, file, urls } = awaitingId ? waitingDraft : newDraft;
      const payload = inline ? suppliedPayload(pasted.trim() || (file ? await file.text() : ""), urls, topic) : undefined;
      const mode: Mode = awaitingId ? "supplied" : selected.mode;
      const created = await request<{ run_id: string }>(awaitingId ? `${runPath(awaitingId)}/supplied` : "/api/discover", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(awaitingId ? payload : { phrase: topic, mode, supplied_data: payload, use_configured_supplied_file: modeId === "curated" }),
      });
      selectRun(created.run_id, awaitingId ? "SUPPLIED" : selected.source);
      if (!awaitingId) setNewDraft(emptyDraft);
    } catch (error) {
      const message = error instanceof TypeError ? "Could not reach the discovery API. Check the backend connection." : error instanceof Error ? error.message : "Could not start discovery.";
      setFormError({ message, runId: awaitingId });
    } finally { setBusy(false); }
  }

  function submit(event: FormEvent<HTMLFormElement>, awaitingId?: string) {
    event.preventDefault();
    void startDiscovery(awaitingId);
  }

  function refinePhrase(value: string) {
    setPhrase(value);
    navigateToSetup(true);
    if (pending || unavailable || modeId === "inline") return false;
    void startDiscovery(undefined, value);
    return true;
  }

  function suppliedFields(draft: typeof emptyDraft, setDraft: (next: typeof emptyDraft) => void) {
    return <div className="supplied-fields">
      <label className="file-drop" onDragOver={event => event.preventDefault()} onDrop={event => {
        event.preventDefault();
        const file = event.dataTransfer.files[0];
        if (file) setDraft({ ...draft, file, pasted: "" });
      }}><span><FileJson size={17} /> Drop or choose a supplied JSON file</span><input type="file" accept=".json,application/json" onChange={event => setDraft({ ...draft, file: event.target.files?.[0] ?? null, pasted: "" })} />{draft.file && <small>Selected: {draft.file.name}</small>}</label>
      <label>Or paste JSON<textarea rows={4} placeholder={'{"posts": […], "comments": […]}'} value={draft.pasted} onChange={event => setDraft({ ...draft, pasted: event.target.value })} /></label>
      <label>Post URLs to include (optional)<textarea rows={2} placeholder="One HTTPS URL per line" value={draft.urls} onChange={event => setDraft({ ...draft, urls: event.target.value })} /></label>
      <p>URLs select posts already present in your JSON. Include the matching comment records.</p>
    </div>;
  }
  const noMatchMessage = run?.no_match_message;
  const warnings = run?.warnings.filter(warning => warning !== noMatchMessage) ?? [];
  const exportId = results && run?.status === "completed" && !noMatchMessage ? active?.id : undefined;
  const csvAvailable = Boolean(results?.posts.length);
  const statusText = run ? run.status.replaceAll("_", " ") : pending ? "Running" : "Ready";
  function closeMobileNav() {
    setMobileNavOpen(false);
    requestAnimationFrame(() => navButton.current?.focus());
  }
  const closeDrawer = () => setDrawer(null);
  const pipeline = { run, phrase, posts: results?.posts ?? [], people: results?.people ?? [], loading, loaded: Boolean(results) };
  const visible = pipeline.people.filter(person => matchesFilters(person, filters, run?.phrase ?? ""));
  const reviewList = drawer?.kind === "profile" && drawer.fromPipeline ? pipeline.people : visible;
  const reviewIndex = drawer?.kind === "profile" ? reviewList.findIndex(person => person.id === drawer.personId) : -1;
  const profile = reviewList[reviewIndex];
  function stepProfile(offset: number) {
    const person = reviewList[reviewIndex + offset];
    if (drawer?.kind === "profile" && person) setDrawer({ ...drawer, personId: person.id, postId: undefined });
  }
  function modeSelect(id: string) {
    return <label className="mode-select" htmlFor={id}><span>Data mode</span><select id={id} value={modeId} onChange={event => {
      const nextMode = modes.find(item => item.id === event.target.value);
      if (!nextMode) return;
      setModeId(nextMode.id);
      setFormError(null);
      if (nextMode.id === "inline") openDrawer({ kind: "supplied" }, event.currentTarget);
    }}>{modes.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}</select></label>;
  }
  const quickTopics = <div className="quick-topics">{phrases.map(topic => <button type="button" key={topic} aria-pressed={phrase === topic} onClick={() => setPhrase(topic)}>{topic}</button>)}</div>;

  return <div id="top" className={`app-shell align-workspace${darkMode ? " theme-dark" : ""}${sidebarCollapsed ? " sidebar-collapsed" : ""}`}>
    <a className="skip-link" href="#main">Skip to discovery</a>
    <header className="topbar" inert={mobileNavOpen || undefined}>
      <div className="topbar-brand">
        <button ref={navButton} className="icon-button mobile-menu" type="button" aria-label="Open discovery copilot" aria-expanded={mobileNavOpen} aria-controls="navigation" onClick={() => setMobileNavOpen(true)}><Menu size={19} /></button><Brand />
      </div>
      <nav className="stage-dock" aria-label="Six discovery stages">{dock.map(({ label, icon: Icon, target }, index) => <a key={target} href={`#${target}`} className={activeNav === target ? "dock-active" : ""} aria-label={`${index + 1}. ${label}`} onClick={() => setActiveNav(target)}><Icon size={17} /><span className="dock-tooltip">{index + 1}. {label}</span></a>)}</nav>
      <div className="topbar-actions">
        <div className="provenance-pill" title={sourceLabels[source]}><span className="live-dot" /><span className="provenance-key">DATA_SOURCE:</span><code>{source}</code></div>
        <Downloads id={exportId} csvAvailable={csvAvailable} />
        <button className="icon-button theme-toggle" type="button" onClick={toggleTheme} aria-label={`Switch to ${darkMode ? "light" : "dark"} mode`} title={`${darkMode ? "Light" : "Dark"} mode`}>{darkMode ? <Sun size={18} /> : <Moon size={18} />}</button>
      </div>
    </header>

    {mobileNavOpen && <div className="mobile-backdrop" onClick={closeMobileNav} />}
    <div className="workspace-frame" data-app-frame>
    <aside id="navigation" className={`sidebar-rail${mobileNavOpen ? " mobile-open" : ""}`} aria-label="Discovery copilot">
      <div className="sidebar-controls">
        <button className="icon-button collapse-button" type="button" aria-label={sidebarCollapsed ? "Expand copilot" : "Collapse copilot"} onClick={() => setSidebarCollapsed(value => !value)}>{sidebarCollapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}</button>
        <button ref={navCloseButton} className="icon-button mobile-menu" type="button" aria-label="Close discovery copilot" onClick={closeMobileNav}><X size={19} /></button>
      </div>
      <div className="copilot-body">
      <div className="copilot-intro">
        <div className="orb-field" aria-hidden="true"><motion.div className="copilot-orb" initial={false} animate={reduced ? { scale: 1 } : { scale: [1, 1.07, 1] }} transition={{ duration: 3.6, repeat: reduced ? 0 : 2, ease: "easeInOut" }}><Sparkles size={24} /></motion.div></div>
        <span className="eyebrow">Research assistant</span><h2>EDXSO Discovery Copilot</h2><p>Enter a search phrase or refine ranked school leads.</p>
      </div>
      <div className="copilot-section"><h3>Start a discovery</h3>{quickTopics}{modeSelect("copilot-mode")}
        {modeId === "inline" && <button type="button" className="text-button" onClick={event => openDrawer({ kind: "supplied" }, event.currentTarget)}><FileJson size={15} /> Edit supplied URLs / JSON</button>}
      </div>
      <section id="pipeline-log" className="copilot-section" aria-labelledby="log-title">
        <div className="copilot-section-heading"><h3 id="log-title">Execution log</h3><span className="active-run-badge" role="status"><span className={`status-indicator${pending ? " is-running" : ""}`} />{statusText}</span></div>
        <StageLog {...pipeline} /><button type="button" className="text-button" onClick={event => openDrawer({ kind: "pipeline" }, event.currentTarget)}><Activity size={15} /> View workflow graph <ArrowRight size={14} /></button>
      </section>
      <nav className="rail-nav">
        <details className="nav-group">
          <summary><span>Smart views</span><ChevronDown size={15} /></summary>
          {smartViews.map(({ id, label, icon: Icon, filters: view }) => <a key={id} href="#ranked" className={activeNav === id ? "rail-active" : ""} aria-current={activeNav === id ? "location" : undefined} onClick={() => { setFilters({ ...emptyFilters, ...view }); setActiveNav(id); setMobileNavOpen(false); }}><Icon size={16} /><span>{label}</span></a>)}
        </details>
      </nav>
      <div className="rail-bottom">
        <label className="history-picker"><span><History size={16} /> All runs &amp; history</span><select value={active?.id ?? ""} onChange={event => selectRun(event.target.value)} aria-label="Choose a saved run">
          <option value="">{history.length ? "Select a saved run" : "No saved runs"}</option>
          {history.map(item => <option value={item.id} key={item.id}>{item.phrase} · {item.data_source} · {item.created_at?.slice(0, 10) ?? item.id.slice(0, 8)} · {item.status}</option>)}
        </select>
        </label>
      </div>
      </div>
      <div className="copilot-prompt"><QuickRefine update={next => { updateFilters(next); scrollTo("ranked"); }} onPhrase={refinePhrase} /></div>
    </aside>

    <main id="main" className="main-canvas" tabIndex={-1} inert={mobileNavOpen || undefined}>
        <HeroBannerHeader source={source} />
        <section id="setup-cards" className="command-card" aria-labelledby="command-title">
          <div className="command-heading"><div><span className="eyebrow"><Database size={14} /> Discovery workspace</span><h2 id="command-title">Discovery Run: {run?.phrase || phrase || "New run"}</h2><p>Search the selected source by phrase. Rankings measure fit for K–12 outreach.</p></div><Downloads id={exportId} csvAvailable={csvAvailable} label="Download" /></div>
          <form id="discovery-form" onSubmit={event => submit(event)} className="command-form">
            <label className="command-phrase" htmlFor="phrase-input"><span>Phrase input</span><span className="phrase-control"><Search size={16} /><input id="phrase-input" value={phrase} onChange={event => setPhrase(event.target.value)} placeholder="K12 B2B Sales" aria-required="true" aria-describedby={formError && !formError.runId ? "discovery-error" : undefined} /></span></label>
            {modeSelect("command-mode")}
            <button className="button primary command-submit" disabled={pending || unavailable}><Play size={15} />{pending ? "Running…" : "Run Discovery"}</button>
          </form>
          <div className="command-options">{quickTopics}{modeId === "inline" && <button type="button" className="text-button" onClick={event => openDrawer({ kind: "supplied" }, event.currentTarget)}><FileJson size={15} />{newDraft.file || newDraft.pasted.trim() ? "Edit supplied data" : "Add supplied data"}</button>}</div>
          {modeId !== "test" && <p className="mode-help">{selected.help}</p>}
          {unavailable && <p className="notice" role="status">{selected.label} is not configured on the backend.</p>}
          {formError && !formError.runId && <p id="discovery-error" className="notice error" role="alert">{formError.message}</p>}
          {active && <p className="source-note"><ShieldCheck size={15} /><code>DATA_SOURCE: {source}</code><span>{sourceLabels[source]}</span></p>}
          <RunAnalysisNotice run={run} />
          <div role="status">{noMatchMessage && <p className="notice">{noMatchMessage}</p>}</div>
          {!!warnings.length && <details className={`notice run-notes${run?.status === "failed" ? " error" : ""}`} open={run?.status === "failed" ? true : undefined}>
            <summary>{run?.status === "failed" ? "Discovery failed" : `Run notes (${warnings.length})`}</summary>
            <ul>{warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>
          </details>}
        </section>
        {(runError || connectionError) && <div className="notice error connection" role="alert">{runError || connectionError}<button className="button button-outline" type="button" onClick={() => { setRunError(""); setRetry(value => value + 1); }}>Retry connection</button></div>}

        {waiting && run && <form className="input-drawer waiting-form" onSubmit={event => submit(event, run.id)}>
          <h3>Supply data for this run</h3>{suppliedFields(waitingDraft, setWaitingDraft)}
          <button className="button primary" disabled={busy}>Submit supplied data <ArrowRight size={16} /></button>
          {formError?.runId === run.id && <p className="notice error" role="alert">{formError.message}</p>}
        </form>}

        <Workbench key={active?.id ?? "empty"} source={source} activeId={exportId} csvAvailable={csvAvailable} posts={pipeline.posts} people={pipeline.people} visible={visible}
          loaded={pipeline.loaded} loading={loading} noMatch={Boolean(noMatchMessage)} extractedCommenters={run?.config?.extracted_commenters}
          filters={filters} update={updateFilters} reset={() => setFilters(emptyFilters)} onPerson={openPerson} searchRef={searchRef} />

        <section id="schema" className="schema-footer">
          <div><span className="eyebrow"><ShieldCheck size={15} /> Data governance</span><h2>Compliance, privacy &amp; exports</h2><p>Every score links to its source records. EDXSO uses authorized providers and never scrapes LinkedIn.</p></div>
          <div className="schema-actions"><details><summary><Files size={15} /> CSV and JSON schema</summary><p>CSV includes a row for each post-comment link and each post with no comments. JSON groups links under posts and commenters. Both include comment coverage, scores, analysis methods, run ID, and data source.</p></details></div>
        </section>
        <footer className="app-footer"><Brand /><span>EDXSO · K–12 outreach research</span><span className="footer-source"><span className="live-dot" />{sourceLabels[source]}</span></footer>
    </main>
    </div>
    <AnimatePresence>
      {drawer && <SideDrawer key="discovery-drawer" close={closeDrawer} returnFocus={drawerTrigger} titleId={drawer.kind === "profile" ? "trace-title" : drawer.kind === "pipeline" ? "pipeline-title" : "supplied-title"}>
        {drawer.kind === "pipeline" && <PipelineInspector {...pipeline} source={source} close={closeDrawer} onPerson={openPerson} />}
        {drawer.kind === "profile" && profile && <InfluencerTraceabilityDrawer person={profile} posts={pipeline.posts} source={source} postId={drawer.postId} close={closeDrawer} previous={reviewIndex > 0 ? () => stepProfile(-1) : undefined} next={reviewIndex < reviewList.length - 1 ? () => stepProfile(1) : undefined} />}
        {drawer.kind === "supplied" && <div className="inspector-inner"><header className="inspector-header"><div><span className="eyebrow"><FileJson size={14} /> Supplied data</span><h2 id="supplied-title">Add post and comment records</h2></div><button className="icon-button" type="button" aria-label="Close supplied data" onClick={closeDrawer}><X size={19} /></button></header>{suppliedFields(newDraft, setNewDraft)}<button className="button primary" type="button" onClick={closeDrawer}>Use these records <ArrowRight size={15} /></button></div>}
      </SideDrawer>}
    </AnimatePresence>
  </div>;
}
