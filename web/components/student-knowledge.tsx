"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { studentApi } from "@/lib/student-api";
import { RecoveryActions } from "./recovery-actions";
import { recoveryReasonLabels, type RecoveryConcept } from "./student-recovery";
import type { RetentionTopic } from "./student-retention";
import analytics from "./student-analytics.module.css";
import styles from "./student-knowledge.module.css";

const quadrants = [
  ["confident_correct", "Confident and correct", "Strengths shown in practice"],
  ["confident_wrong", "Confident but incorrect", "Possible misconceptions"],
  ["uncertain_correct", "Uncertain but correct", "Knowledge to reinforce"],
  ["uncertain_wrong", "Uncertain and incorrect", "Topics to revisit"],
] as const;
const confidenceLabels = { sure: "Sure", not_sure: "Not sure", guessing: "Guessing", unrated: "Unrated" };
type Quadrant = (typeof quadrants)[number][0];
type Breakdown = {
  missing_confidence?: number; explicit_unrated?: number;
  accuracy: number | null; graded: number; rated: number; unrated: number; skipped: number; ungraded: number;
  gap: "possible" | "repeated" | null;
  quadrants: Record<Quadrant, number>; percentages: Record<Quadrant, number | null>;
  confidence: Record<keyof typeof confidenceLabels, { correct: number; wrong: number }>;
};
type Topic = Breakdown & {
  id: string; subject: string | null; chapter: string | null; topic: string | null;
  subject_key: string; chapter_key: string;
  attempt_count: number; last_practiced_at: string | null;
};
type Facet = { key: string; label: string };
type Knowledge = {
  overall: Breakdown; topics: Topic[]; minimum_graded: number; attempt_count: number; topic_count: number;
  subjects: (Facet & { chapters: Facet[] })[]; next_offset: number | null;
};
type Evidence = {
  attempt_id: string; question_id: string; completed_at: string; source: "web" | "device";
  confidence: keyof typeof confidenceLabels | null; outcome: "correct" | "wrong" | "skipped" | "ungraded";
};
type HistoryPoint = {
  date: string; graded: number; sure: number; accuracy: number; high_confidence_error_rate: number | null;
};
type History = { points: HistoryPoint[]; unit: "day" | "month" | "year" | "multi_year"; years_per_point: number };

const pageSize = 12;
const percentFormat = new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 });
const percent = (value: number) => percentFormat.format(value);
const topicName = (topic: Topic) => topic.topic ?? "Unclassified topic";
const localDate = (value: string) => new Date(value).toLocaleDateString(undefined, { dateStyle: "medium" });
const reviewHref = (attempt: string, question: string) => "/history/" + attempt + "/question/" + encodeURIComponent(question);
const retentionLabels = { due: "Check due", upcoming: "Check scheduled", retained: "Retained", reinforcement: "Needs reinforcement" };

function useKnowledgeData<T>(path: string | null) {
  const [revision, setRevision] = useState(0);
  const key = path === null ? null : path + "#" + revision;
  const [result, setResult] = useState<{ key: string; data?: T }>();
  useEffect(() => {
    if (!path || key === null) return;
    let active = true;
    studentApi<T>(path)
      .then(data => { if (active) setResult({ key, data }); })
      .catch(() => { if (active) setResult({ key }); });
    return () => { active = false; };
  }, [path, key]);
  return {
    data: key !== null && result?.key === key ? result.data : undefined,
    pending: key !== null && result?.key !== key,
    retry: () => setRevision(value => value + 1),
  };
}

function Loading({ children }: { children: ReactNode }) {
  return <div className={styles.skeleton} role="status"><span className="visually-hidden">{children}</span></div>;
}

function Retry({ children, onRetry }: { children: ReactNode; onRetry: () => void }) {
  return <div>
    <p role="alert">{children}</p>
    <button type="button" className="button secondary" onClick={onRetry}>Try again</button>
  </div>;
}

function Trend({ base, params, selected }: { base: string; params: string; selected: Topic | null }) {
  const [period, setPeriod] = useState("30");
  const [metric, setMetric] = useState<"accuracy" | "high_confidence_error_rate">("accuracy");
  const [topicOnly, setTopicOnly] = useState(false);
  const query = new URLSearchParams(params);
  query.set("period", period);
  if (topicOnly && selected) query.set("topic_id", selected.id);
  const { data, pending, retry } = useKnowledgeData<History>(base + "/trend?" + query);
  const confidence = metric === "high_confidence_error_rate";
  const label = confidence ? "Confident mistakes" : "Accuracy";
  const points = data?.points.flatMap(point => {
    const value = point[metric];
    return value === null ? [] : [{ ...point, value, sample: confidence ? point.sure : point.graded }];
  }) ?? [];
  const earliest = data?.points[0]?.date;
  const latest = data?.points.at(-1)?.date;
  const day = (value: string) => Date.parse(value + "T00:00:00Z");
  const x = (value: string) => !earliest || !latest || latest === earliest ? 50 :
    3 + 94 * (day(value) - day(earliest)) / (day(latest) - day(earliest));
  const formatBucket = (value: string) => {
    const year = Number(value.slice(0, 4));
    if (data?.unit === "multi_year") return year + "–" + (year + data.years_per_point - 1);
    return new Intl.DateTimeFormat(undefined, {
      timeZone: "UTC", year: "numeric", ...(data?.unit !== "year" && { month: "short" }),
      ...(data?.unit === "day" && { day: "numeric" }),
    }).format(day(value));
  };

  return <section className={analytics.panel} aria-labelledby="knowledge-trend">
    <h2 id="knowledge-trend">Knowledge progress</h2>
    <p>See how your results change on days with practice. This chart uses your saved history.</p>
    <div className={styles.controls}>
      <label>Metric
        <select value={metric} onChange={event => setMetric(event.target.value as typeof metric)}>
          <option value="accuracy">Accuracy</option>
          <option value="high_confidence_error_rate">Confident mistakes</option>
        </select>
      </label>
      <label>Time range
        <select value={period} onChange={event => setPeriod(event.target.value)}>
          <option value="7">Last 7 days</option><option value="30">Last 30 days</option><option value="all">All time</option>
        </select>
      </label>
      {selected && <label>Trend topic
        <select value={topicOnly ? "selected" : "all"} onChange={event => setTopicOnly(event.target.value === "selected")}>
          <option value="all">All matching topics</option><option value="selected">{topicName(selected)}</option>
        </select>
      </label>}
    </div>
    {pending ? <Loading>Loading progress chart.</Loading> : !data ? <Retry onRetry={retry}>The progress chart is unavailable.</Retry> :
      !points.length ? <p role="status">{confidence ? "No graded Sure answers in this range." : "No graded answers in this range."} Try a longer range or clear a topic filter.</p> :
      <figure className={styles.figure}>
        <figcaption>{label} by {data.unit === "multi_year" ? "group of years" : data.unit} (UTC).
          {" "}{confidence ? "Incorrect answers out of graded Sure answers." : "Correct answers out of graded answers."}</figcaption>
        <div className={styles.chart}>
          <div className={styles.chartScale} aria-hidden="true"><span>100%</span><span>50%</span><span>0%</span></div>
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            {[6, 50, 94].map(y => <line key={y} x1="0" x2="100" y1={y} y2={y} vectorEffect="non-scaling-stroke" />)}
          </svg>
          <div className={styles.chartDots} aria-hidden="true">
            {points.map(point => <span key={point.date}
              title={formatBucket(point.date) + " · " + percent(point.value) + " · " + point.sample + " answers"}
              style={{ left: x(point.date) + "%", top: 94 - point.value * 88 + "%" }} />)}
          </div>
        </div>
        <div className={styles.chartDates} aria-hidden="true">
          <span>{earliest && formatBucket(earliest)}</span>
          {latest && latest !== earliest && <span>{formatBucket(latest)}</span>}
        </div>
        <details className={styles.chartValues}>
          <summary>View dated values ({points.length})</summary>
          <dl>{points.map(point => <div key={point.date}>
            <dt>{formatBucket(point.date)}</dt><dd>{percent(point.value)} · {point.sample} {confidence ? "Sure" : "graded"} {point.sample === 1 ? "answer" : "answers"}</dd>
          </div>)}</dl>
        </details>
      </figure>}
  </section>;
}

function TopicDetails({ base, windowSize, topic, quadrant, profileId, retention, onRefresh }: {
  base: string; windowSize: number; topic: Topic; quadrant: Quadrant | null; profileId: string;
  retention?: RetentionTopic; onRefresh: () => void;
}) {
  const query = new URLSearchParams({ view: "map", window: String(windowSize), topic_id: topic.id });
  if (quadrant) query.set("quadrant", quadrant);
  const { data, pending, retry } = useKnowledgeData<{ evidence: Evidence[]; total: number }>(
    topic.attempt_count ? base + "?" + query : null);
  const check = retention?.can_start || retention?.draft_id ? retention : null;
  return <section className={styles.detail} id="knowledge-topic-detail" aria-label={topicName(topic) + " details"}>
    <h4>{topicName(topic)}</h4>
    <p>{topic.attempt_count} {topic.attempt_count === 1 ? "attempt" : "attempts"} · {topic.accuracy === null ? "No graded answers" :
      percent(topic.accuracy) + " accuracy across " + topic.graded + " graded answers"}.
      {topic.last_practiced_at && " Last practiced " + localDate(topic.last_practiced_at) + "."}</p>
    {topic.graded > 0 && <p>{Object.entries(confidenceLabels).map(([key, label]) => {
      const counts = topic.confidence[key as keyof typeof confidenceLabels];
      return label + " " + (counts.correct + counts.wrong);
    }).join(" · ")}. {topic.quadrants.confident_wrong} confident mistakes.</p>}
    {retention && <p>Retention · {retentionLabels[retention.status]}.</p>}
    {check && <RecoveryActions key={check.id} profileId={profileId} target={{ ...check, can_send_to_pi: false }} onRefresh={onRefresh} />}
    {pending && <Loading>Loading answers to review.</Loading>}
    {!pending && topic.attempt_count > 0 && !data && <Retry onRetry={retry}>Answer details are unavailable.</Retry>}
    {data && data.total > 0 && <>
      <p>Showing {data.evidence.length} of {data.total} {quadrant ? "matching " : ""}recorded answers.</p>
      <ul className={analytics.evidenceList}>{data.evidence.map(answer => <li key={answer.attempt_id + "/" + answer.question_id}>
        <Link href={reviewHref(answer.attempt_id, answer.question_id)}>Review {answer.source === "device" ? "Pi" : "web"} answer</Link>
        <span>{localDate(answer.completed_at)} · {answer.confidence === null ? "Confidence not recorded" : confidenceLabels[answer.confidence]} · {
          answer.outcome === "wrong" ? "Incorrect" : answer.outcome}</span>
      </li>)}</ul>
    </>}
    {!topic.attempt_count && <Link className="button secondary" href={"/practice/" + profileId}>Open Practice</Link>}
  </section>;
}

function Priorities({ profileId, recovery, retention, onRefresh }: {
  profileId: string; recovery: RecoveryConcept[]; retention: RetentionTopic[]; onRefresh: () => void;
}) {
  const due = new Map(retention.filter(topic => topic.status === "due" && (topic.can_start || topic.draft_id))
    .map(topic => [topic.id, topic]));
  const candidates = recovery.flatMap<{ concept: RecoveryConcept; target: RetentionTopic | null; reason: string }>(concept => {
    const recommendation = concept.recommendation;
    const retentionCheck = due.get(concept.id);
    if (retentionCheck) return [{ concept, target: retentionCheck, reason: "A delayed check is due after a successful recovery." }];
    if (concept.verified_attempt_id || !recommendation) return [];
    return [{ concept, target: null, reason: recoveryReasonLabels[recommendation.reason] }];
  }).slice(0, 3);
  return <section className={analytics.panel} aria-labelledby="knowledge-priorities">
    <h2 id="knowledge-priorities">What should you revise next?</h2>
    {!candidates.length ? <p>Recommendations appear when your practice gives us a topic to follow up on.</p> :
      <ol className={styles.priorities}>{candidates.map(({ concept, target, reason }) => <li key={concept.id}>
        <div><h3>{concept.topic}</h3><p>{concept.subject} · {concept.chapter}</p><p>{reason}</p></div>
        {target ?
          <RecoveryActions profileId={profileId} target={{ ...target, can_send_to_pi: false }} onRefresh={onRefresh} /> :
          <Link className="button secondary" href={"/history/" + concept.mistake_attempt_id}>Review attempt</Link>}
      </li>)}</ol>}
  </section>;
}

export default function StudentKnowledge({ profileId, windowSize, recovery, retention, onRefresh }: {
  profileId: string; windowSize: number; recovery: RecoveryConcept[]; retention: RetentionTopic[]; onRefresh: () => void;
}) {
  const [filters, setFilters] = useState({ subject: "", chapter: "", sort: "weakest" });
  const [quadrant, setQuadrant] = useState<Quadrant | null>(null);
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState<string | null>(null);
  const base = "profiles/" + profileId + "/analytics/knowledge";
  const hierarchy = new URLSearchParams();
  if (filters.subject) hierarchy.set("subject", filters.subject);
  if (filters.chapter) hierarchy.set("chapter", filters.chapter);
  const overviewPath = base + "?view=map&window=" + windowSize;
  const filtered = new URLSearchParams(hierarchy);
  filtered.set("sort", filters.sort);
  filtered.set("offset", String(offset));
  if (quadrant) filtered.set("quadrant", quadrant);
  const unfiltered = !filters.subject && !filters.chapter && filters.sort === "weakest" && !quadrant && offset === 0;
  const overview = useKnowledgeData<Knowledge>(overviewPath);
  const filteredTopics = useKnowledgeData<Knowledge>(unfiltered ? null : overviewPath + "&" + filtered);
  const list = unfiltered ? overview : filteredTopics;
  const map = overview.data;
  const overall = map?.overall;
  const selected = list.data?.topics.find(topic => topic.id === open) ?? null;
  const retentionById = new Map(retention.map(topic => [topic.id, topic]));
  const groups = new Map<string, Topic[]>();
  for (const topic of list.data?.topics ?? []) {
    const key = JSON.stringify([topic.subject_key, topic.chapter_key]);
    const group = groups.get(key) ?? [];
    group.push(topic);
    groups.set(key, group);
  }
  const resetList = () => { setOffset(0); setOpen(null); };
  const changeQuadrant = (key: Quadrant | null) => { setQuadrant(key); resetList(); };

  return <div className={styles.knowledge}>
    <section className={analytics.panel} aria-labelledby="knowledge-reliability">
      <h2 id="knowledge-reliability">How confidence matches your answers</h2>
      <p>Select a square to find matching answers in your topic heatmap.</p>
      {overview.pending ? <div className={styles.quadrants}>{quadrants.map(([key]) => <Loading key={key}>Loading confidence results.</Loading>)}</div> :
        !map || !overall ? <Retry onRetry={overview.retry}>The knowledge map is unavailable.</Retry> : <>
          <div className={styles.quadrants}>
            {quadrants.map(([key, label, description]) => <button type="button" key={key} data-tone={key}
              disabled={!overall.quadrants[key]} aria-pressed={quadrant === key} aria-controls="knowledge-heatmap"
              onClick={() => changeQuadrant(quadrant === key ? null : key)}>
              <strong>{label}</strong><small>{description}</small>
              <span className={styles.quadrantValue}>{overall.quadrants[key]}
                <small>{overall.percentages[key] === null ? "—" : percent(overall.percentages[key])}</small>
              </span>
            </button>)}
          </div>
          <p>{overall.rated} of {overall.graded} graded answers were rated across {map.attempt_count} attempts.
            {" "}{overall.unrated} unrated, {overall.skipped} recorded skips, and {overall.ungraded} ungraded answers are outside the squares.</p>
          {overall.missing_confidence !== undefined && <p>{overall.missing_confidence} confidence ratings not recorded;
            {" "}{overall.explicit_unrated} explicitly Unrated.</p>}
          {overall.rated > 0 && overall.rated < map.minimum_graded && <p>Limited evidence. Take care when comparing these percentages.</p>}
          {!overall.rated && <Link className="button secondary" href={"/practice/" + profileId}>Practice and rate your confidence</Link>}
        </>}
    </section>
    {map && <section className={analytics.panel} id="knowledge-heatmap" aria-labelledby="knowledge-topics">
      <h2 id="knowledge-topics">Topic heatmap</h2>
      <p>Each tile shows observed accuracy in this attempt range. Select a topic to see its answers and next steps.</p>
      <div className={styles.controls}>
        <label>Subject<select value={filters.subject} onChange={event => {
          setFilters({ ...filters, subject: event.target.value, chapter: "" }); resetList();
        }}><option value="">All subjects</option>{map.subjects.map(item =>
          <option key={item.key} value={item.key}>{item.label}</option>)}</select></label>
        <label>Chapter<select value={filters.chapter} disabled={!filters.subject} onChange={event => {
          setFilters({ ...filters, chapter: event.target.value }); resetList();
        }}><option value="">All chapters</option>{map.subjects.find(item => item.key === filters.subject)?.chapters.map(item =>
          <option key={item.key} value={item.key}>{item.label}</option>)}</select></label>
        <label>Sort topics<select value={filters.sort} onChange={event => {
          setFilters({ ...filters, sort: event.target.value }); resetList();
        }}><option value="weakest">Weakest first</option><option value="misconceptions">Most confident mistakes</option>
          <option value="recent">Recent activity</option></select></label>
      </div>
      {quadrant && <div className={analytics.actions}>
        <p role="status">Showing topics with {quadrants.find(([key]) => key === quadrant)?.[1].toLowerCase()} answers.</p>
        <button type="button" className="button secondary" onClick={() => changeQuadrant(null)}>Clear quadrant filter</button>
      </div>}
      {list.pending ? <div className={styles.topics}><Loading>Loading topics.</Loading></div> :
        !list.data ? <Retry onRetry={list.retry}>Topic results are unavailable.</Retry> : <>
          {!groups.size && <div><p role="status">{unfiltered ? "Topics appear after you add published packs or complete practice." : "No topics match these filters."}</p>
            {unfiltered ? <Link className="button secondary" href={"/library/" + profileId}>Open Library</Link> :
              <button type="button" className="button secondary" onClick={() => {
                setFilters({ subject: "", chapter: "", sort: "weakest" }); changeQuadrant(null);
              }}>Clear topic filters</button>}
          </div>}
          {[...groups.entries()].map(([key, topics]) => <section className={styles.topicGroup} key={key}>
            <h3>{topics[0].subject ?? "Unclassified subject"} <span> / {topics[0].chapter ?? "Unclassified chapter"}</span></h3>
            <div className={styles.topics}>{topics.map(topic => <button key={topic.id} type="button"
              aria-expanded={topic.id === open} aria-controls={topic.id === open ? "knowledge-topic-detail" : undefined}
              data-mistakes={topic.quadrants.confident_wrong > 0} data-graded={topic.graded > 0}
              style={topic.accuracy === null ? undefined : {
                backgroundColor: `color-mix(in srgb, #d7ede0 ${topic.accuracy * 100}%, #f7f9fc)`,
              }}
              onClick={() => setOpen(topic.id === open ? null : topic.id)}>
              <strong>{topicName(topic)}</strong>
              <span>{topic.accuracy === null ? topic.attempt_count ? "No graded answers" : "Unassessed" : percent(topic.accuracy) + " accuracy"}</span>
              {topic.accuracy !== null && <span className={styles.accuracyBar} aria-hidden="true"><i style={{ width: percent(topic.accuracy) }} /></span>}
              <small>{topic.graded} graded{topic.graded > 0 && topic.graded < map.minimum_graded ? " · Limited sample" : ""}
                {quadrant && " · " + topic.quadrants[quadrant] + " matching"}</small>
            </button>)}</div>
            {selected && topics.includes(selected) && <TopicDetails key={selected.id} base={base} windowSize={windowSize} topic={selected}
              quadrant={quadrant} profileId={profileId} retention={retentionById.get(selected.id)}
              onRefresh={onRefresh} />}
          </section>)}
          {(offset > 0 || list.data.next_offset !== null) && <div className={analytics.actions}>
            <button type="button" className="button secondary" disabled={!offset} onClick={() => { setOpen(null); setOffset(Math.max(0, offset - pageSize)); }}>Previous topics</button>
            <span aria-live="polite">{offset + 1}–{offset + list.data.topics.length} of {list.data.topic_count}</span>
            <button type="button" className="button secondary" disabled={list.data.next_offset === null} onClick={() => { setOpen(null); setOffset(offset + pageSize); }}>Next topics</button>
          </div>}
        </>}
    </section>}
    <Trend base={base} params={hierarchy.toString()} selected={selected} />
    <Priorities profileId={profileId} recovery={recovery} retention={retention} onRefresh={onRefresh} />
  </div>;
}
