"use client";

import { useId, type ReactNode } from "react";
import { motion } from "framer-motion";
import { Activity, ArrowRight, ArrowUpRight, ChartNoAxesCombined, CircleGauge, Files, Fingerprint, GitBranch, Network, Users } from "lucide-react";
import { httpsUrl, type Person, type Post } from "./api-client";
import { displayHighFit, fitTier, inPersona, personas, useReducedMotion, type Filters } from "./discovery";

function Card({ title, icon, className, order, children, id }: { title: string; icon: ReactNode; className: string; order: number; children: ReactNode; id?: string }) {
  const reduced = useReducedMotion();
  return <motion.article id={id} className={`insight-card ${className}`} initial={false} animate={reduced ? { y: 0 } : { y: [6, 0] }} transition={{ duration: reduced ? 0 : 0.35, delay: reduced ? 0 : order * 0.04 }}>
    <h3>{icon}{title}</h3>{children}
  </motion.article>;
}

function FitGauge({ counts }: { counts: { high: number; moderate: number; low: number; review: number } }) {
  const reduced = useReducedMotion();
  const total = counts.high + counts.moderate + counts.low;
  const segments = [
    { key: "high", label: `High ${displayHighFit}+`, count: counts.high, before: 0 },
    { key: "moderate", label: `Moderate 50–${displayHighFit - 1}`, count: counts.moderate, before: counts.high },
    { key: "low", label: "Low <50", count: counts.low, before: counts.high + counts.moderate },
  ];
  const arc = "M 14 93 A 86 86 0 0 1 186 93";
  return <>
    <div className="fit-visual"><svg viewBox="0 0 200 100" aria-hidden="true"><path className="gauge-track" d={arc} />
      {segments.filter(segment => segment.count > 0).map(segment => <motion.path key={segment.key} className={`gauge-${segment.key}`} d={arc} pathLength={1}
        strokeDashoffset={-segment.before / total} initial={reduced ? false : { strokeDasharray: "0 1" }} animate={{ strokeDasharray: `${segment.count / total} 1` }} transition={{ duration: reduced ? 0 : 0.7 }} />)}
    </svg><div><strong>{total ? `${Math.round(counts.high * 100 / total)}%` : "—"}</strong><span>High-fit leads</span></div></div>
    <ul className="gauge-legend">{segments.map(({ key, label, count }) => <li key={key}><i className={key} />{label}<b>{count}</b></li>)}</ul>
    <p className="chart-note">{total ? `${total} with persona results` : "No persona results"}{counts.review ? ` · ${counts.review} unclassified` : ""}</p>
  </>;
}

function PostSparkline({ posts }: { posts: Post[] }) {
  const reduced = useReducedMotion();
  const pattern = useId();
  if (!posts.length) return null;
  const max = Math.max(1, ...posts.map(post => post.comments_retrieved));
  const points = posts.map((post, index) => [posts.length > 1 ? index * 240 / (posts.length - 1) : 0, 36 - 31 * post.comments_retrieved / max]);
  if (points.length === 1) points.push([240, points[0][1]]);
  const line = points.map(([x, y], index) => `${index ? "L" : "M"}${x},${y}`).join(" ");
  return <svg className="hatched-sparkline" viewBox="0 0 240 39" preserveAspectRatio="none" aria-hidden="true">
    <defs><pattern id={pattern} width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(35)"><path d="M0 0v5" stroke="currentColor" strokeOpacity=".35" strokeWidth="1.6" /></pattern></defs>
    <motion.path d={`${line} L240,39 H0 Z`} fill={`url(#${pattern})`} initial={reduced ? false : { opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: reduced ? 0 : 0.55 }} />
    <motion.path d={line} fill="none" stroke="currentColor" strokeWidth="1.6" vectorEffect="non-scaling-stroke" initial={reduced ? false : { pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: reduced ? 0 : 0.7 }} />
  </svg>;
}

function Engagement({ posts, selected, onPost, top }: { posts: Post[]; selected: string; onPost: (id: string) => void; top: Post | undefined }) {
  const reduced = useReducedMotion();
  if (!posts.length) return <div className="widget-empty">No source posts in this run.</div>;
  const max = Math.max(1, ...posts.flatMap(post => [post.comments_retrieved, post.comment_count_reported ?? 0]));
  return <>
    <div className="engagement-legend"><span><i /> Extracted comments</span><span><i /> Reported visible</span></div>
    <div className="bar-scroll"><div className="engagement-bars" style={{ gridTemplateColumns: `repeat(${posts.length}, minmax(42px, 1fr))` }}>
      {posts.map((post, index) => <button type="button" key={post.id} className={post.id === top?.id ? "top-bar" : undefined} aria-pressed={selected === post.id}
        onClick={() => onPost(post.id)} aria-label={`P${index + 1}: ${post.comments_retrieved} extracted, ${post.comment_count_reported ?? "unknown"} reported visible, ${post.comment_completeness}`}>
        <span className="bar-track" aria-hidden="true">
          {post.comment_count_reported != null && <span className="bar-reported" style={{ height: `${Math.max(2, 100 * post.comment_count_reported / max)}%` }} />}
          <motion.span className="bar-extracted" initial={reduced ? false : { scaleY: 0 }} animate={{ scaleY: 1 }} transition={{ duration: reduced ? 0 : 0.4, delay: reduced ? 0 : Math.min(index, 8) * 0.04 }} style={{ height: `${Math.max(2, 100 * post.comments_retrieved / max)}%` }} />
          <span className="bar-tooltip">{post.comments_retrieved} extracted · {post.comment_completeness}</span>
        </span><code>P{index + 1}</code>
      </button>)}
    </div></div>
  </>;
}

const fitLabels = { high: "High fit", moderate: "Moderate", low: "Low fit", review: "In review" };

function Funnel({ people, posts, raw, high, multi, counts }: { people: Person[]; posts: Post[]; raw: number; high: number; multi: number; counts: Record<keyof typeof fitLabels, number> }) {
  const reduced = useReducedMotion();
  const pattern = useId();
  let offset = 0;
  const tiers = (["high", "moderate", "low", "review"] as const).map(key => {
    const missing = people.filter(person => fitTier(person) === key && !httpsUrl(person.profile_url)).length;
    const start = offset;
    offset += counts[key];
    return { key, start, missing, count: counts[key] };
  });
  const circumference = 2 * Math.PI * 63;
  const dash = (count: number) => `${circumference * count / people.length} ${circumference}`;
  const missing = tiers.reduce((sum, tier) => sum + tier.missing, 0);
  return <>
    <div className="funnel-chart"><svg viewBox="0 0 168 168" aria-hidden="true">
      <defs><pattern id={pattern} width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(37)"><path d="M0 0v5" stroke="#F8FAFC" strokeWidth="2.5" /></pattern></defs>
      <circle className="funnel-track" cx="84" cy="84" r="63" />
      {tiers.filter(tier => tier.count).map(({ key, start, missing, count }) => <g key={key} transform="rotate(-90 84 84)">
        <motion.circle className={`funnel-segment ${key}`} cx="84" cy="84" r="63" strokeDashoffset={-circumference * start / people.length}
          initial={reduced ? false : { strokeDasharray: `0 ${circumference}` }} animate={{ strokeDasharray: dash(count) }} transition={{ duration: reduced ? 0 : 0.7 }} />
        {missing > 0 && <motion.circle className="funnel-hatch" cx="84" cy="84" r="63" stroke={`url(#${pattern})`} strokeDasharray={dash(missing)} strokeDashoffset={-circumference * (start + count - missing) / people.length}
          initial={reduced ? false : { opacity: 0 }} animate={{ opacity: 0.8 }} transition={{ delay: reduced ? 0 : 0.36, duration: reduced ? 0 : 0.34 }} />}
      </g>)}
    </svg><div><strong>{people.length ? `${Math.round(high * 100 / people.length)}%` : "—"}</strong><span>High-fit conversion</span></div></div>
    <ul className="gauge-legend funnel-legend">{tiers.filter(tier => tier.key !== "review" || tier.count > 0).map(({ key, count }) => <li key={key}><i className={key} />{fitLabels[key]} <b>{count}</b></li>)}<li><i className="hatched" />profile link missing <b>{missing}</b></li></ul>
    <dl className="funnel-metrics">{[["Posts", posts.length], ["Raw comments", raw], ["Deduplicated", people.length], ["High fit", high], ["Multi-post", multi]].map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
  </>;
}

export function Insights({ posts, people, filters, loading, loaded, noMatch, extractedCommenters, update, filterPost }: {
  posts: Post[]; people: Person[]; filters: Filters; loading: boolean; loaded: boolean;
  noMatch: boolean; extractedCommenters?: number;
  update: (filters: Partial<Filters>) => void; filterPost: (id: string) => void;
}) {
  const counts = { high: 0, moderate: 0, low: 0, review: 0 };
  const signals = new Map<string, { label: string; count: number }>();
  let multi = 0;
  for (const person of people) {
    counts[fitTier(person)]++;
    if (person.posts.length >= 2) multi++;
    const seen = new Set<string>();
    for (const value of person.signals?.school_ecosystem_signals ?? []) {
      const label = value.trim();
      const key = label.toLowerCase();
      if (!label || seen.has(key)) continue;
      seen.add(key);
      const current = signals.get(key);
      signals.set(key, { label: current?.label ?? label, count: (current?.count ?? 0) + 1 });
    }
  }
  const raw = posts.reduce((sum, post) => sum + post.comments_retrieved, 0);
  const unique = extractedCommenters ?? people.length;
  const ranked = loaded && !noMatch;
  const top = posts.reduce<Post | undefined>((best, post) => !best || post.comments_retrieved > best.comments_retrieved ? post : best, undefined);
  const topSignals = [...signals].sort((a, b) => b[1].count - a[1].count || a[0].localeCompare(b[0])).slice(0, 10);
  const overlap = people.length ? `${Math.round(multi * 100 / people.length)}%` : "—";
  const waiting = noMatch ? "Ranking was skipped." : loading ? "Loading this run…" : "Run a discovery or open a saved run.";
  const placeholder = <div className={`widget-empty${loading ? " skeleton" : ""}`}>{waiting}</div>;
  return <section className="workspace-section analytics-section" id="insights" aria-labelledby="insights-title" aria-busy={loading}>
    <header className="section-heading"><div><span className="eyebrow"><Activity size={14} /> Run analytics</span><h2 id="insights-title">Discovery overview</h2></div><span className="tag">{loaded ? `${posts.length} source posts` : loading ? "Run in progress" : "No run selected"}</span></header>
    <div className="kpi-grid">
      <Card order={0} className="posts-kpi" title="Posts discovered" icon={<Files size={16} />}>
        <strong className="kpi-number">{loaded ? posts.length : "—"}</strong><span className="kpi-caption">{loaded ? "Source posts in this run" : "Waiting for source posts"}</span>
        {top && <div className="mini-bars" aria-hidden="true">{posts.map(post => <span key={post.id} style={{ height: `${Math.max(7, post.comments_retrieved * 100 / Math.max(top.comments_retrieved, 1))}%` }} />)}</div>}
      </Card>
      <Card order={1} id="commenter-kpi" className="unique-card" title="Unique commenters" icon={<Users size={16} />}>
        <strong className="kpi-number">{loaded ? unique : "—"}</strong>{!noMatch && <span className="overlap-badge"><Network size={13} /> {overlap} multi-post overlap</span>}
        {raw > 0 && <><progress className="dedupe-progress" aria-label="Unique commenters as a share of extracted comments" max={raw} value={unique} /><p className="kpi-caption">Deduplicated from {raw} extracted comments</p></>}
      </Card>
      <article className="insight-card dual-kpi"><div className="dual-stats">
        <button type="button" className="dual-high" disabled={!ranked} aria-pressed={filters.classified && filters.min === displayHighFit} onClick={() => update({ min: filters.classified && filters.min === displayHighFit ? 0 : displayHighFit, classified: !(filters.classified && filters.min === displayHighFit) })}><span>High-fit leads ({displayHighFit}+)</span><strong>{ranked ? counts.high : "—"}</strong><i aria-hidden="true"><ArrowUpRight size={14} /></i></button>
        <button type="button" className="dual-multi" disabled={!ranked} aria-pressed={filters.multi} onClick={() => update({ multi: !filters.multi })}><span>Multi-post engagers (2+)</span><strong>{ranked ? multi : "—"}</strong></button>
      </div><PostSparkline posts={posts} /><div className="dual-footer"><span>{posts.length ? "Extracted comments by post" : "Engagement by post"}</span><a href="#funnel">See all insights <ArrowRight size={14} /></a></div></article>
    </div>
    <div className="analytical-grid">
      <Card order={3} className="engagement-card" title="Commenter engagement by post" icon={<ChartNoAxesCombined size={16} />}>{loaded ? <Engagement posts={posts} selected={filters.post} onPost={filterPost} top={top} /> : placeholder}</Card>
      <Card order={4} id="funnel" className="funnel-card" title="6-stage discovery funnel" icon={<GitBranch size={16} />}>{ranked ? <Funnel people={people} posts={posts} raw={raw} high={counts.high} multi={multi} counts={counts} /> : placeholder}</Card>
    </div>
    <div className="ecosystem-grid">
      <Card order={5} className="fit-card" title="School-ecosystem fit" icon={<CircleGauge size={16} />}>{ranked ? <FitGauge counts={counts} /> : placeholder}</Card>
      <Card order={6} id="persona-cluster" className="persona-card" title="School-ecosystem persona cluster" icon={<Network size={16} />}>
        {ranked ? <div className="map-canvas"><span className="map-center"><Network size={16} /> School ecosystem</span>
          <svg viewBox="0 0 300 170" preserveAspectRatio="none" aria-hidden="true"><path d="M150 85 67 30 M150 85 234 30 M150 85 67 131 M150 85 234 131" /></svg>
          {personas.slice(0, 4).map(group => {
            const count = people.filter(person => inPersona(person, group.id)).length;
            return <button key={group.id} type="button" aria-pressed={filters.persona === group.id} disabled={count === 0} onClick={() => update({ persona: filters.persona === group.id ? "" : group.id })}>{group.label} <code>{count}</code></button>;
          })}
        </div> : placeholder}
      </Card>
      <div className="ecosystem-side"><Card order={7} className="top-post-card" title="Top active post" icon={<Files size={16} />}>
        {top ? <button type="button" className="text-button" aria-pressed={filters.post === top.id} onClick={() => filterPost(top.id)}><span className="post-id">P{posts.indexOf(top) + 1}</span><span>{top.comments_retrieved} extracted</span><ArrowRight size={15} /></button> : <p className="chart-note">{loaded ? "No source posts" : "Waiting for results"}</p>}
      </Card>
      <Card order={8} className="signals-card" title="Ecosystem indicators" icon={<Fingerprint size={16} />}>
        {topSignals.length ? <div className="signal-cloud">{topSignals.map(([key, signal]) => <button type="button" key={key} aria-pressed={filters.signal === key}
          onClick={() => update({ signal: filters.signal === key ? "" : key })}>#{signal.label} <code>{signal.count}</code></button>)}</div> : <p className="chart-note">{noMatch ? "AI analysis was skipped." : loaded ? "No ecosystem signals were extracted." : "Signals appear after AI analysis."}</p>}
      </Card></div>
    </div>
  </section>;
}
