"use client";

import { useState, type FormEvent, type RefObject } from "react";
import { motion } from "framer-motion";
import { ArrowDownToLine, ArrowRight, ArrowUpRight, ChevronLeft, ChevronRight, Files, ListFilter, Search, SlidersHorizontal, Users, X } from "lucide-react";
import { dateLabel, exportUrl, httpsUrl, relativeDate, sourceLabels, type Person, type Post, type Source } from "./api-client";
import { emptyFilters, evidenceLabels, human, initials, normalizePhrase, personas, useReducedMotion, validatePhrase, type Filters } from "./discovery";
import { Insights } from "./insights";
import { ScoreRing } from "./workflow";

const pageSize = 8;
const phraseMatchLabels: Record<Post["phrase_match"], string> = {
  exact: "Exact match",
  variant: "Phrase variant",
  tokens_all: "All search terms",
  tokens_partial: "Some search terms",
  none: "No match",
};

export function Downloads({ id, label = "Export", csvAvailable = true }: { id?: string; label?: string; csvAvailable?: boolean }) {
  return <div className="downloads">{(["csv", "json"] as const).map(format => {
    const className = "button button-outline";
    const content = <><ArrowDownToLine size={14} /> {label} {format.toUpperCase()}</>;
    const emptyCsv = id && format === "csv" && !csvAvailable;
    return id && !emptyCsv ? <a className={className} key={format} href={exportUrl(id, format)}>{content}</a>
      : <button className={className} key={format} type="button" disabled title={emptyCsv ? "CSV requires at least one post-comment link" : undefined}>{content}</button>;
  })}</div>;
}

function RelativeDate({ value }: { value: string | null }) {
  const [now] = useState(Date.now);
  return <time dateTime={value ?? undefined} title={dateLabel(value)}>{relativeDate(value, now)}</time>;
}

export function QuickRefine({ update, onPhrase }: { update: (filters: Partial<Filters>) => void; onPhrase: (phrase: string) => boolean }) {
  const [command, setCommand] = useState("");
  const [message, setMessage] = useState("");

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = command.trim();
    const phrase = /^(?:@discover(?: +|$)|(?:search|discover|run(?: phrase)?) *: *)(.*)$/is.exec(normalizePhrase(command));
    const score = /^(?:(?:show|filter)\s+)?(?:min(?:imum)?\s+)?score\s*(?:>=|≥|at least|:)\s*(\d+(?:\.\d+)?)$/i.exec(value);
    const field = /^(?:(?:show|filter)\s+(?:by\s+)?)?(role|org(?:anization)?):\s*(.+)$/i.exec(value);
    if (score) {
      if (Number(score[1]) > 100) { setMessage("Enter a score between 0 and 100."); return; }
      update({ min: Math.ceil(Number(score[1])), classified: false });
      setMessage(`Minimum score set to ${Math.ceil(Number(score[1]))}.`);
    } else if (field) {
      update({ query: field[2], field: field[1].toLowerCase() === "role" ? "role" : "organization" });
      setMessage("Profile field filter applied.");
    } else if (!phrase && /^(?:(?:show|filter)\s+)?multi[- ]post\b/i.test(value)) {
      update({ multi: true });
      setMessage("Showing multi-post engagers.");
    } else if (!phrase && /\b(?:principal|trustee|director)s?\b/i.test(value) && /^(?:show|filter)\b/i.test(value)) {
      const principal = /\bprincipals?\b/i.test(value);
      const trustee = /\btrustees?\b/i.test(value);
      const director = /\bdirectors?\b/i.test(value);
      update({ persona: director || (principal && trustee) ? "school-leaders" : principal ? "principals" : "trustees" });
      setMessage("School leadership filter applied.");
    } else if (!phrase && /^(?:show|filter|role:|org(?:anization)?:)/i.test(value)) {
      const query = value.replace(/^(?:show|filter)(?:\s+(?:by|me))?\s*:?\s*/i, "").replace(/^(?:role|org(?:anization)?):\s*/i, "");
      update({ query, field: "" });
      setMessage("Text filter applied.");
    } else {
      const { phrase: topic, error } = validatePhrase(phrase?.[1] ?? command);
      if (error) { setMessage(error); return; }
      setMessage(onPhrase(topic) ? "Discovery requested." : "New phrase ready in Discovery Setup.");
    }
    setCommand("");
  }

  return <div className="quick-refine">
    <div className="quick-refine-heading"><SlidersHorizontal size={16} /><label htmlFor="refine-input"><strong>Ask the Copilot</strong></label></div>
    <form onSubmit={apply}>
      <input id="refine-input" value={command} onChange={event => setCommand(event.target.value)} placeholder="Run phrase or ask about ranked leads…" />
      <button type="submit" className="button primary" aria-label="Send Copilot prompt"><ArrowRight size={16} /></button>
    </form>
    <p className="prompt-example">Try “filter score ≥80” or “org: School Network”.</p>
    <p className="refine-feedback" role="status">{message}</p>
  </div>;
}

export function Workbench({ source, activeId, csvAvailable, posts, people, visible, loading, loaded, noMatch, extractedCommenters, filters, update, reset, onPerson, searchRef }: {
  source: Source; activeId?: string; csvAvailable: boolean; posts: Post[]; people: Person[]; visible: Person[]; loading: boolean; loaded: boolean; filters: Filters;
  noMatch: boolean; extractedCommenters?: number;
  update: (filters: Partial<Filters>) => void; reset: () => void;
  onPerson: (person: Person, trigger: HTMLElement, postId?: string) => void; searchRef: RefObject<HTMLInputElement | null>;
}) {
  const [pagination, setPagination] = useState({ key: "", index: 0 });
  const reduced = useReducedMotion();
  const labels = new Map(posts.map((post, index) => [post.id, `P${index + 1}`]));
  const lastPage = Math.max(0, Math.ceil(visible.length / pageSize) - 1);
  const filterKey = JSON.stringify(filters);
  const page = filterKey === pagination.key ? Math.min(pagination.index, lastPage) : 0;
  const firstRow = page * pageSize;
  const rows = visible.slice(firstRow, firstRow + pageSize);
  const otherPersonas = [...new Set(people.map(person => person.persona_label))].filter(label => !personas.some(group => group.values.includes(label)));
  const hasFilters = Object.keys(emptyFilters).some(key => filters[key as keyof Filters] !== emptyFilters[key as keyof Filters]);

  function setPageIndex(index: number) { setPagination({ key: filterKey, index }); }
  function filterPost(id: string) { update({ post: filters.post === id ? "" : id }); }

  return <div className="workbench" aria-busy={loading}>
    <Insights posts={posts} people={people} filters={filters} loading={loading} loaded={loaded} noMatch={noMatch} extractedCommenters={extractedCommenters} update={update} filterPost={filterPost} />
    <section className="workspace-section" id="source-posts" aria-labelledby="posts-title">
      <header className="section-heading"><div><span className="eyebrow"><Files size={14} /> {loaded ? sourceLabels[source] : "Source intelligence"}</span><h2 id="posts-title">Discovered posts {loaded && <span className="count-inline">({posts.length})</span>}</h2><p>{noMatch && posts.length ? "These source posts were retained for reference." : "Select a post to filter the people who commented on it."}</p></div>
        {posts.length > 0 && <button className="post-reset" type="button" aria-pressed={!filters.post} onClick={() => update({ post: "" })}>All posts ({posts.length})</button>}
      </header>
      {posts.length ? <div className="post-grid" tabIndex={0} role="region" aria-label="Discovered post cards">{posts.map((post, index) => {
        const url = httpsUrl(post.url);
        const commenters = people.filter(person => person.posts.some(link => link.id === post.id));
        return <motion.article key={post.id} className={`post-card${filters.post === post.id ? " post-selected" : ""}`} initial={reduced ? false : { y: 8 }} animate={{ y: 0 }} transition={{ delay: reduced ? 0 : Math.min(index, 4) * 0.04 }}>
          <button type="button" className="post-select" aria-pressed={filters.post === post.id} onClick={() => filterPost(post.id)}>
            <span className="post-top"><span className="post-id">{labels.get(post.id)}</span><span className="tag">{phraseMatchLabels[post.phrase_match]}</span><ArrowRight size={15} /></span>
            <strong>{post.author_name}</strong><small>{post.author_headline || "Author headline not supplied"}</small><span className="post-snippet">{post.snippet || "Post snippet unavailable"}</span>
            <span className="post-count">{post.comments_retrieved} retrieved · {post.comment_count_reported == null ? "reported total unknown" : `${post.comment_count_reported} reported`}</span>
            <small>{post.comment_completeness}</small>
          </button>
           <div className="post-footer"><RelativeDate value={post.posted_at} />{url && <a href={url} target="_blank" rel="noreferrer" aria-label={`Open source ${labels.get(post.id)}`}><ArrowUpRight size={16} /></a>}</div>
           {commenters.length > 0 && <div className="avatar-stack" aria-label={`${commenters.length} distinct commenters on ${labels.get(post.id)}`}>
             {commenters.slice(0, 3).map(person => <span key={person.id} aria-hidden="true">{initials(person.display_name)}</span>)}{commenters.length > 3 && <span aria-hidden="true">+{commenters.length - 3}</span>}
           </div>}
        </motion.article>;
      })}</div> : loading ? <div className="post-grid" aria-label="Loading source posts">{[1, 2, 3, 4, 5].map(value => <div className="post-card placeholder" key={value}><i className="skeleton" /><i className="skeleton" /><i className="skeleton" /></div>)}</div> : <div className="empty"><Files size={22} /><p>{loaded ? "No matching posts were returned." : "Source posts appear here after discovery."}</p></div>}
    </section>
    <section className="workspace-section" id="ranked" aria-labelledby="ranked-title">
      <header className="section-heading"><div><span className="eyebrow"><Users size={14} /> {loaded ? sourceLabels[source] : "Ranked intelligence"}</span><h2 id="ranked-title">Ranked school influencers</h2><p>Open a profile to inspect its score and source comments.</p></div><Downloads id={activeId} csvAvailable={csvAvailable} label="Download" /></header>
      {activeId && !csvAvailable && <p className="empty-export">No source posts to export as CSV. JSON includes this run’s metadata.</p>}
      <div className="filters">
        <label className="search-filter"><Search size={16} /><span className="sr-only">Search ranked influencers</span><input ref={searchRef} id="workspace-search" type="search" aria-keyshortcuts="Control+K Meta+K" placeholder="Name, role, organization, or post" value={filters.query} onChange={event => update({ query: event.target.value, field: "" })} /><kbd>Ctrl / ⌘ K</kbd></label>
        <label className="range"><ListFilter size={15} /><span>Min score <b>{filters.min}</b></span><input type="range" min={0} max={100} value={filters.min} onChange={event => update({ min: Number(event.target.value), classified: false })} /></label>
        <label className="toggle"><input type="checkbox" checked={filters.multi} onChange={event => update({ multi: event.target.checked })} /> Multi-post only</label>
      </div>
      <div className="facets" role="group" aria-label="Persona filters">
        {[{ id: "", label: "All personas" }, ...personas.slice(0, 5)].map(group => <button type="button" key={group.id} aria-pressed={filters.persona === group.id} onClick={() => update({ persona: group.id })}>
          {filters.persona === group.id && <motion.span layoutId="persona-pill" className="facet-pill" transition={reduced ? { duration: 0 } : { type: "spring", stiffness: 350, damping: 32 }} />}<span>{group.label}</span></button>)}
        {otherPersonas.length > 0 && <label className="extra-personas"><span>Other</span><select value={otherPersonas.includes(filters.persona) ? filters.persona : ""} onChange={event => update({ persona: event.target.value })}>
          <option value="">More personas</option>{otherPersonas.map(value => <option key={value} value={value}>{human(value)}</option>)}</select></label>}
      </div>
      <div className="filter-summary"><span role="status">{loaded ? `${visible.length} of ${people.length} profiles` : "No results yet"}</span>
        {filters.field && <span className="tag">Filter by {filters.field}</span>}
        {filters.signal && <button className="tag" type="button" aria-label={`Remove signal filter ${filters.signal}`} onClick={() => update({ signal: "" })}>#{filters.signal} <X size={12} /></button>}
        {filters.classified && <span className="tag">Profiles with a persona result</span>}
        {filters.persona === "school-leaders" && <span className="tag">Principals, directors &amp; trustees</span>}
        {hasFilters && <button className="text-button" type="button" onClick={() => { reset(); setPageIndex(0); }}>Clear filters <X size={13} /></button>}</div>
      {rows.length ? <div className="table-wrap"><table className="results-table" role="table" aria-label="Ranked influencers">
        <thead role="rowgroup"><tr role="row"><th scope="col">Rank / fit</th><th scope="col">Influencer</th><th scope="col">Ecosystem &amp; sources</th><th scope="col">Match explanation</th></tr></thead>
        <tbody role="rowgroup">{rows.map((person, index) => {
          const href = httpsUrl(person.profile_url);
          return <motion.tr role="row" key={person.id} initial={reduced ? false : { opacity: 0.55 }} animate={{ opacity: 1 }} transition={{ delay: reduced ? 0 : index * 0.04 }}
            onClick={event => {
              if (event.target instanceof Element && event.target.closest("a, button")) return;
              const trigger = event.currentTarget.querySelector<HTMLButtonElement>(".person-link");
              if (trigger) onPerson(person, trigger);
            }}>
            <td className="rank-cell" role="cell"><div className="rank-group"><code>#{person.rank}</code><ScoreRing person={person} /></div></td>
            <th scope="row" role="rowheader"><button className="person-link" type="button" onClick={event => onPerson(person, event.currentTarget)}>{person.display_name} <ChevronRight size={14} /></button>
              {href ? <a className="profile" href={href} target="_blank" rel="noreferrer">{person.is_test_record ? "Synthetic profile" : "LinkedIn profile"} <ArrowUpRight size={12} /></a> : <span className="tag url-tag">{person.profile_url ? "profile link unavailable" : "profile link missing"}</span>}
               <dl className="profile-facts compact">{[["Role", person.role], ["Org", person.organization], ["Location", person.location]].map(([label, value]) => <div key={label}><dt>{label}</dt><dd className={value ? "" : "muted"}>{value || (label === "Location" ? "Unknown" : "Not stated")}</dd></div>)}</dl></th>
             <td role="cell" data-label="Ecosystem & sources"><div className="signal-list"><span className="tag persona-tag">{human(person.persona_label || "unclassified")}</span>{person.needs_review && <span className="tag">Needs review</span>}{person.analysis_method && <code className="tag">{person.analysis_method}</code>}{person.weak_identity && <span className="tag">Weak identity</span>}
               {person.evidence_level && <span className="tag">{evidenceLabels[person.evidence_level]}</span>}
              {person.signals?.school_ecosystem_signals?.map((signal, signalIndex) => <span className="tag" key={`${signal}-${signalIndex}`}>{signal}</span>)}</div>
               <div className="trace-list">{person.posts.map(post => <button className="post-id" type="button" key={post.id} aria-haspopup="dialog" aria-label={`Inspect ${labels.get(post.id) ?? "source post"} evidence for ${person.display_name}`} onClick={event => onPerson(person, event.currentTarget, post.id)}>{labels.get(post.id) ?? "Post"}</button>)}{person.posts.length > 1 && <span className="tag overlap-tag">Multi-post</span>}</div></td>
            <td role="cell" className="explanation" data-label="Match explanation">{person.explanation || "Explanation unavailable."}</td>
          </motion.tr>;
        })}</tbody></table></div> : loading ? <div className="rank-skeleton" role="status"><span className="sr-only">Loading ranked profiles…</span>{[1, 2, 3].map(row => <div key={row} aria-hidden="true"><span className="skeleton" /><span className="skeleton" /><span className="skeleton" /></div>)}</div> : <div className="empty"><Users size={22} />
          <p>{noMatch ? "No ranked results were generated." : people.length ? "No profiles match these filters." : loaded ? "No commenters were ranked in this run." : "Rankings appear when a run completes."}</p></div>}
      {lastPage > 0 && <nav className="pager" aria-label="Ranked results pages"><span role="status">{firstRow + 1}–{firstRow + rows.length} of {visible.length}</span>
        <button className="icon-button" type="button" aria-label="Previous page" disabled={page === 0} onClick={() => setPageIndex(page - 1)}><ChevronLeft size={17} /></button>
        <button className="icon-button" type="button" aria-label="Next page" disabled={page === lastPage} onClick={() => setPageIndex(page + 1)}><ChevronRight size={17} /></button></nav>}
    </section>
  </div>;
}
