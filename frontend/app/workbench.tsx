"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { ArrowDownToLine, ArrowUpRight, ChartNoAxesCombined, Check, ChevronDown, ChevronRight, Files, Fingerprint, Layers3, LayoutGrid, ListFilter, Network, Search, ShieldCheck, Users, X } from "lucide-react";
import { dateLabel, exportUrl, httpsUrl, type Person, type Post, type Run } from "./api-client";

const stages = [
  ["phrase_input", "Phrase Input"], ["post_discovery", "Post Discovery"],
  ["commenter_extraction", "Commenter Extraction"], ["analysis", "AI Analysis"],
  ["ranking", "Ranking"], ["results", "Results"],
];
const personas = [
  { label: "All personas", values: [] },
  { label: "School Consultant", values: ["consultant_advisor"] },
  { label: "Former Principal / Director", values: ["former_principal", "school_director_owner"] },
  { label: "Trustee / Owner", values: ["trustee", "school_director_owner"] },
  { label: "Multi-School Network", values: ["network_operator", "multi_school_professional"] },
];
const otherPersonas = ["decision_maker_connector", "edtech_entrepreneur", "other", "unclassified"];
const pageSize = 6;
export const human = (value: string) => value.replaceAll("_", " ");
const fit = (score: number) => score >= 80 ? "high" : score >= 50 ? "moderate" : "low";

export function Downloads({ id, label = "Export" }: { id?: string; label?: string }) {
  return <div className="downloads">{(["csv", "json"] as const).map(format => id
    ? <a className="button button-outline" key={format} href={exportUrl(id, format)}><ArrowDownToLine size={15} /> {label} {format.toUpperCase()}</a>
    : <button className="button button-outline" key={format} type="button" disabled><ArrowDownToLine size={15} /> {label} {format.toUpperCase()}</button>)}</div>;
}

function ScoreRing({ score, provisional }: { score: number; provisional: boolean }) {
  const reduced = useReducedMotion();
  const label = `${score.toFixed(2)} out of 100, ${provisional ? "provisional" : `${fit(score)} fit`}`;
  return <span className={`score-ring ${fit(score)}`} role="img" aria-label={label} title={label}>
    <svg viewBox="0 0 46 46" aria-hidden="true"><circle className="ring-track" cx="23" cy="23" r="19" />
      <motion.circle className="ring-value" cx="23" cy="23" r="19" initial={reduced ? false : { pathLength: 0 }} animate={{ pathLength: Math.max(0, Math.min(1, score / 100)) }} transition={{ duration: 0.65 }} />
    </svg><b aria-hidden="true">{Number(score.toFixed(2))}</b>
  </span>;
}

function RelativeDate({ value }: { value: string | null }) {
  const [now] = useState(Date.now);
  if (!value || !Number.isFinite(Date.parse(value))) return <span>Date unavailable</span>;
  const days = Math.floor((now - Date.parse(value)) / 86_400_000);
  const label = days < 0 ? dateLabel(value) : days === 0 ? "Today" : days === 1 ? "1 day ago" : `${days} days ago`;
  return <time dateTime={value} title={dateLabel(value)}>{label}</time>;
}

function Drawer({ person, close, postLabel }: { person: Person; close: () => void; postLabel: (id: string) => string }) {
  const panel = useRef<HTMLElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const reduced = useReducedMotion();
  useEffect(() => {
    const trigger = document.activeElement;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeButton.current?.focus();
    return () => {
      document.body.style.overflow = overflow;
      if (trigger instanceof HTMLElement) trigger.focus();
    };
  }, []);

  return <motion.div className="drawer-backdrop" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={close}>
    <motion.aside className="drawer" ref={panel} role="dialog" aria-modal="true" aria-labelledby="drawer-name"
      initial={reduced ? false : { x: "100%" }} animate={{ x: 0 }} exit={reduced ? { opacity: 0 } : { x: "100%" }}
      transition={reduced ? { duration: 0 } : { type: "spring", stiffness: 290, damping: 32 }} onClick={event => event.stopPropagation()}
      onKeyDown={event => {
        if (event.key === "Escape") close();
        if (event.key !== "Tab") return;
        const items = panel.current?.querySelectorAll<HTMLElement>("a[href], button:not([disabled])");
        if (!items?.length) return;
        const first = items[0], last = items[items.length - 1];
        if ((event.shiftKey && document.activeElement === first) || (!event.shiftKey && document.activeElement === last)) {
          event.preventDefault(); (event.shiftKey ? last : first).focus();
        }
      }}>
      <div className="drawer-top"><span className="eyebrow">Evidence dossier</span><button ref={closeButton} className="icon-button" type="button" onClick={close} aria-label="Close evidence"><X size={20} /></button></div>
      <div className="drawer-person"><ScoreRing score={person.total_score} provisional={person.needs_review} /><div><h2 id="drawer-name">{person.display_name}</h2><p>{person.headline || person.role || "Headline not supplied"}</p></div></div>
      {person.needs_review && <p className="notice">Needs review · This score is provisional.</p>}
      <section className="drawer-section"><h3>Score breakdown</h3>
        {([["Persona fit", person.persona_fit, 50], ["Multi-school reach", person.multi_school_reach, 30], ["Engagement depth", person.engagement_depth, 20]] as const).map(([label, value, max]) => <div className="factor" key={label}><div><span>{label}</span><code>{value.toFixed(1)} / {max}</code></div><meter aria-label={label} min={0} max={max} value={value} /></div>)}
      </section>
      <section className="drawer-section"><h3>Source comments</h3><p>Verbatim excerpts as stored by the pipeline.</p>
        {person.posts.map(post => <article className="comment-card" key={post.id}><div><span className="post-id">{postLabel(post.id)}</span><strong>{post.author_name}</strong>
          {httpsUrl(post.url) && <a href={httpsUrl(post.url)!} target="_blank" rel="noreferrer" aria-label={`Open ${postLabel(post.id)} source post`}><ArrowUpRight size={16} /></a>}</div>
          {post.comments.map(comment => <div className="excerpt" key={comment.link_id}><blockquote>{comment.comment_excerpt || "Excerpt unavailable"}</blockquote><time dateTime={comment.commented_at ?? undefined}>{dateLabel(comment.commented_at)}</time></div>)}
        </article>)}
      </section>
    </motion.aside>
  </motion.div>;
}

type WorkbenchProps = {
  history: Run[]; activeId: string; selectRun: (id: string) => void; run: Run | null;
  posts: Post[]; people: Person[]; loading: boolean; loaded: boolean; awaitingInput?: ReactNode;
};

export function Workbench({ history, activeId, selectRun, run, posts, people, loading, loaded, awaitingInput }: WorkbenchProps) {
  const [selectedPost, setSelectedPost] = useState("");
  const [search, setSearch] = useState("");
  const [minScore, setMinScore] = useState(0);
  const [persona, setPersona] = useState("");
  const [multi, setMulti] = useState(false);
  const [pageIndex, setPageIndex] = useState(0);
  const [detail, setDetail] = useState<Person | null>(null);
  const reduced = useReducedMotion();
  const postIds = new Map(posts.map((post, index) => [post.id, `P${index + 1}`]));
  const postLabel = (id: string) => postIds.get(id) ?? "Post";
  const candidateGroup = personas.find(group => group.label === persona);
  const query = search.trim().toLowerCase();
  const visible = people.filter(person => person.total_score >= minScore &&
    (!selectedPost || person.posts.some(post => post.id === selectedPost)) && (!multi || person.posts.length >= 2) &&
    (!persona || (candidateGroup ? candidateGroup.values.includes(person.persona_label) : persona === person.persona_label)) &&
    (!query || [person.display_name, person.role, person.organization, person.location, person.headline].some(value => value?.toLowerCase().includes(query))));
  const lastPage = Math.max(0, Math.ceil(visible.length / pageSize) - 1);
  const page = Math.min(pageIndex, lastPage);
  const firstRow = page * pageSize;
  const rows = visible.slice(firstRow, firstRow + pageSize);
  function filterPost(id: string) {
    setSelectedPost(selectedPost === id ? "" : id);
    setPageIndex(0);
  }
  const multiCount = people.filter(person => person.posts.length >= 2).length;
  const highCount = people.filter(person => !person.needs_review && person.total_score >= 75).length;
  const kpis = [
    { icon: Files, label: "Posts discovered", value: posts.length, note: "Source posts in this run" },
    { icon: Users, label: "Unique commenters", value: people.length, note: "Deduplicated profiles" },
    { icon: Fingerprint, label: "High-fit influencers", value: highCount, note: "Classified · score ≥ 75" },
    { icon: Network, label: "Cross-post engagers", value: multiCount, note: "Commented on 2+ posts" },
  ];

  return <div className="workbench app-frame" id="workflow" aria-label="Discovery workbench">
    <div className="chrome"><div className="chrome-brand"><span className="window-dots" aria-hidden="true"><i /><i /><i /></span><strong>EDXSO Intelligence Engine</strong></div>
      <div className="chrome-actions"><label className="run-picker"><span className="sr-only">Active run</span><select value={activeId} onChange={event => selectRun(event.target.value)}>
        <option value="">Select a run</option>{activeId && !history.some(item => item.id === activeId) && <option value={activeId}>Current run · {activeId.slice(0, 8)}</option>}
        {history.map(item => <option value={item.id} key={item.id}>{item.phrase} · {item.created_at?.slice(0, 10) ?? item.id.slice(0, 8)} · {human(item.status)}</option>)}
      </select><ChevronDown size={14} aria-hidden="true" /></label><span className="chrome-safe"><ShieldCheck size={15} /> Zero-scraping compliant</span><Downloads id={loaded ? activeId : undefined} /></div>
    </div>
    <div className="workspace">
      <aside className="sidebar" aria-label="Workbench navigation"><span className="side-label">WORKSPACE</span>
        <a className="side-active" href="#overview"><LayoutGrid size={17} /> Overview</a><a href="#source-posts"><Files size={17} /> {loaded ? `${posts.length} ` : ""}Source Posts</a>
        <a href="#ranked" onClick={() => { setMulti(false); setPageIndex(0); }}><ChartNoAxesCombined size={17} /> Ranked Influencers</a><a href="#ranked" onClick={() => { setMulti(true); setPageIndex(0); }}><Network size={17} /> Multi-Post Engagers</a>
        <a href="#compliance"><ArrowDownToLine size={17} /> Export &amp; Schema</a>
        <div className="side-summary"><span className="side-label">RUN SUMMARY</span><b><i className="status-dot" /> {human(run?.status ?? (loading ? "loading" : "ready"))}</b>
          <p>{run?.phrase || "Start a discovery to populate the workbench."}</p>{run && <code>{run.id.slice(0, 8).toUpperCase()}</code>}{loaded && <p>{posts.length} posts · {people.length} people</p>}</div>
      </aside>
      <div className="workspace-main" id="overview" aria-busy={loading}>
        <div className="workspace-heading"><div><span className="eyebrow"><Layers3 size={14} /> Discovery workbench</span><h2>Run overview</h2></div><span className="tag run-state" role="status">{loaded ? "Results ready" : loading ? "In progress" : run ? human(run.status) : "Awaiting discovery"}</span></div>
        {run?.data_source === "LABELED_TEST_DATASET" && <p className="source-note"><ShieldCheck size={14} /> Synthetic test data · not real LinkedIn data</p>}
        <ol className="pipeline" aria-label="Pipeline progress">{stages.map(([key, label], i) => {
          const state = key === "results" ? loaded ? "completed" : run?.status === "completed" ? "running" : "pending" : run?.stage_statuses[key] ?? (loading && i === 0 ? "running" : "pending");
          return <li key={key} data-state={state} aria-current={state === "running" ? "step" : undefined}><motion.span className="node" animate={!reduced && state === "running" ? { boxShadow: ["0 0 0 0 #0d948866", "0 0 0 6px #0d948800"] } : { boxShadow: "0 0 0 0 transparent" }} transition={{ duration: 1.2, repeat: !reduced && state === "running" ? 3 : 0 }}>{state === "completed" ? <Check size={15} /> : i + 1}</motion.span><b>{label}</b><span className="sr-only"> {state}</span></li>;
        })}</ol>
        {!!run?.warnings.length && <div className="notice" role="status"><strong>Run notes</strong><ul>{run.warnings.map((warning, i) => <li key={i}>{warning}</li>)}</ul></div>}
        {awaitingInput}
        <div className="kpis">{kpis.map(({ icon: Icon, label, value, note }, i) => <motion.article className="kpi" key={`${label}-${loaded}`} initial={loaded && !reduced ? { opacity: 0, y: 10 } : false} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.04 }}><span className="kpi-icon"><Icon size={16} /></span><span>{label}</span><strong className={loading ? "skeleton" : ""}>{loaded ? value : "—"}</strong><small>{note}</small></motion.article>)}</div>

        <section className="workspace-section" id="source-posts"><div className="section-heading"><div><span className="eyebrow">01 / Source intelligence</span><h3>Source posts</h3><p>Select a post to filter the people who commented on it.</p></div>{selectedPost && <button className="text-button" onClick={() => filterPost(selectedPost)}>Clear post filter <X size={14} /></button>}</div>
          {posts.length ? <div className="post-grid">{posts.map((post, i) => <motion.article key={post.id} className={`post-card${selectedPost === post.id ? " post-selected" : ""}`} initial={reduced ? false : { y: 12 }} animate={{ y: 0 }} transition={{ delay: i * 0.04 }}>
            <button type="button" className="post-select" aria-pressed={selectedPost === post.id} onClick={() => filterPost(post.id)}>
              <span className="post-top"><span className="post-id">{postLabel(post.id)}</span><span className="tag">{post.phrase_match === "none" ? "No match" : `${post.phrase_match} match`}</span></span>
              <strong>{post.author_name}</strong><small>{post.author_headline || "Author headline not supplied"}</small><span className="post-snippet">{post.snippet || "Post snippet unavailable"}</span>
              <span className="post-count">{post.comments_retrieved} extracted · {post.comment_count_reported ?? "—"} reported</span>
            </button><div className="post-footer"><RelativeDate value={post.posted_at} />{httpsUrl(post.url) && <a href={httpsUrl(post.url)!} target="_blank" rel="noreferrer" aria-label={`Open source ${postLabel(post.id)}`}><ArrowUpRight size={16} /></a>}</div>
          </motion.article>)}</div> : loading ? <div className="post-grid" aria-label="Loading source posts">{[1, 2, 3, 4, 5].map(value => <div className="post-card placeholder" key={value}><span className="skeleton" /><span className="skeleton" /><span className="skeleton" /></div>)}</div> : <div className="empty"><Files size={22} /><p>{loaded ? "No matching posts were returned." : "Source posts appear here after discovery."}</p></div>}
        </section>

        <section className="workspace-section" id="ranked"><div className="section-heading"><div><span className="eyebrow">02 / Ranked intelligence</span><h3>Ranked influencers</h3><p>Compare fit signals and trace each result to a source post.</p></div><span className="tag" role="status">{loaded ? `${visible.length} of ${people.length} people` : "No results yet"}</span></div>
          <div className="filters"><label className="search-filter"><Search size={17} /><span className="sr-only">Search ranked influencers</span><input type="search" placeholder="Search people, roles, or organisations" value={search} onChange={event => { setSearch(event.target.value); setPageIndex(0); }} /></label><label className="range"><ListFilter size={16} /><span>Min score <b>{minScore}</b></span><input type="range" min={0} max={100} value={minScore} onChange={event => { setMinScore(Number(event.target.value)); setPageIndex(0); }} /></label><label className="toggle"><input type="checkbox" checked={multi} onChange={event => { setMulti(event.target.checked); setPageIndex(0); }} /> Multi-post only</label></div>
          <div className="facets" role="group" aria-label="Persona filters">{personas.map((group, i) => { const value = i === 0 ? "" : group.label; return <button type="button" key={group.label} aria-pressed={persona === value} onClick={() => { setPersona(value); setPageIndex(0); }}>{persona === value && <motion.span layoutId="persona-pill" className="facet-pill" transition={reduced ? { duration: 0 } : { type: "spring", stiffness: 350, damping: 32 }} />}<span>{group.label}</span></button>; })}
            {people.some(person => otherPersonas.includes(person.persona_label)) && <select aria-label="More persona filters" value={otherPersonas.includes(persona) ? persona : ""} onChange={event => { setPersona(event.target.value); setPageIndex(0); }}><option value="">More personas</option>{otherPersonas.filter(value => people.some(person => person.persona_label === value)).map(value => <option key={value} value={value}>{human(value)}</option>)}</select>}
          </div>
          {lastPage > 0 && <nav className="pager" aria-label="Ranked results pages"><p role="status">{firstRow + 1}–{firstRow + rows.length} of {visible.length}</p><button className="button button-outline" type="button" disabled={page === 0} onClick={() => setPageIndex(page - 1)}>Previous</button><button className="button button-outline" type="button" disabled={page === lastPage} onClick={() => setPageIndex(page + 1)}>Next</button></nav>}
          {rows.length > 0 ? <div className="table-wrap"><table role="table" aria-label="Ranked influencers"><thead role="rowgroup"><tr role="row"><th role="columnheader" scope="col">Rank / fit</th><th role="columnheader" scope="col">Influencer</th><th role="columnheader" scope="col">Ecosystem signals</th><th role="columnheader" scope="col">Source trace</th><th role="columnheader" scope="col">Match explanation</th></tr></thead>
            <tbody role="rowgroup">{rows.map((person, i) => <motion.tr role="row" key={person.id} initial={reduced ? false : { opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: i * 0.04 }}>
              <td className="rank-cell" role="cell"><div className="rank-group"><code>#{person.rank}</code><ScoreRing score={person.total_score} provisional={person.needs_review} /></div></td>
              <th scope="row" role="rowheader"><button className="person-link" type="button" onClick={() => setDetail(person)}>{person.display_name} <ChevronRight size={14} /></button>
                {httpsUrl(person.profile_url) ? <a className="profile" href={httpsUrl(person.profile_url)!} target="_blank" rel="noreferrer">{person.is_test_record ? "Synthetic profile" : "Open profile"} <ArrowUpRight size={13} /></a> : <span className="tag">URL not supplied</span>}
                <small>{[person.role, person.organization, person.location].filter(Boolean).join(" · ") || "Role, organisation and location not available"}</small>{person.weak_identity && <span className="tag">Weak identity</span>}</th>
              <td role="cell" data-label="Ecosystem signals"><div className="signal-list"><span className={`tag ${fit(person.total_score)}`}>{person.needs_review ? "Needs review" : human(person.persona_label)}</span>{person.signals?.school_ecosystem_signals?.map((signal, index) => <span className="tag" key={`${signal}-${index}`}>{signal}</span>)}</div></td>
              <td role="cell" data-label="Source posts"><div className="trace-list">{person.posts.map(post => <button className="post-id" type="button" key={post.id} aria-pressed={selectedPost === post.id} aria-label={`Filter by ${postLabel(post.id)}`} onClick={() => filterPost(post.id)}>{postLabel(post.id)}</button>)}</div></td>
              <td role="cell" className="explanation" data-label="Match explanation">{person.explanation || "Explanation unavailable."}</td>
            </motion.tr>)}
            </tbody></table></div> : loading ? <div className="rank-skeleton" role="status"><span className="sr-only">Working on ranked results…</span>{[1, 2, 3].map(row => <div key={row} aria-hidden="true"><span className="skeleton" /><span className="skeleton" /><span className="skeleton" /></div>)}</div> : <div className="empty"><Users size={22} />
            <p>{people.length ? "No people match these filters." : loaded ? "No commenters were ranked in this run." : "Rankings appear when a run completes."}</p>
            {people.length > 0 && <button className="text-button" type="button" onClick={() => { setSearch(""); setMinScore(0); setPersona(""); setSelectedPost(""); setMulti(false); setPageIndex(0); }}>Reset filters</button>}</div>}
        </section>
      </div>
    </div>
    <AnimatePresence>{detail && <Drawer key={detail.id} person={detail} close={() => setDetail(null)} postLabel={postLabel} />}</AnimatePresence>
  </div>;
}
