"use client";

import Link from "next/link";
import { useState } from "react";
import { displayDuration, type HistoryAttempt, type Result } from "@/lib/practice";
import styles from "./student-analytics.module.css";

export const RECENT_ATTEMPT_LIMIT = 20;

const outcomes = [
  { key: "correct", label: "Correct" },
  { key: "wrong", label: "Incorrect" },
  { key: "skipped", label: "Skipped" },
] as const;

const confidenceLevels = [
  { key: "sure", label: "Sure" },
  { key: "not_sure", label: "Not sure" },
  { key: "guessing", label: "Guessing" },
  { key: "unrated", label: "Unrated" },
] as const;
const accuracyTicks = [100, 75, 50, 25, 0];

const formatCount = new Intl.NumberFormat();
const formatDate = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" });
const formatPercent = new Intl.NumberFormat(undefined, { style: "percent", maximumFractionDigits: 1 });
const percent = (value: number, total: number) => total ? formatPercent.format(value / total) : "—";
const accuracy = (result: Result) => {
  const graded = result.correct + result.wrong;
  return graded ? result.correct / graded : null;
};

function AccuracyTrend({ attempts }: { attempts: HistoryAttempt[] }) {
  const [selectedId, setSelectedId] = useState("");
  const selection = attempts.findIndex(attempt => attempt.attempt_id === selectedId);
  const selected = selection >= 0 ? selection : attempts.length - 1;
  const attempt = attempts[selected];
  const points = attempts.map(({ result }, index) => {
    const value = accuracy(result);
    return {
      x: attempts.length === 1 ? 50 : 2 + index * 96 / (attempts.length - 1),
      y: value === null ? null : 5 + (1 - value) * 90,
    };
  });
  const trace = points.map(({ x, y }, index) => y === null ? ""
    : (index === 0 || points[index - 1].y === null ? "M" : "L") + x + "," + y).join(" ");
  const range = formatDate.formatRange(new Date(attempts[0].completed_at), new Date(attempts[attempts.length - 1].completed_at));

  return <section className={`${styles.panel} ${styles.trend}`} aria-labelledby="accuracy-trend">
    <div className={styles.panelHeader}>
      <div><h2 id="accuracy-trend">Accuracy trend</h2><p>Correct answers across recent attempts</p></div>
      <span className={styles.badge}>{range}</span>
    </div>
    {points.some(point => point.y !== null) ? (
      <div className={styles.chart} aria-hidden="true">
        <div className={styles.chartAxis}>{accuracyTicks.map(value => <span key={value}>{value}%</span>)}</div>
        <div className={styles.chartBody}>
          <div className={styles.gridLines}>{accuracyTicks.map(value => <i key={value} />)}</div>
          <svg viewBox="0 0 100 100" preserveAspectRatio="none">
            <path d={trace} fill="none" vectorEffect="non-scaling-stroke" />
          </svg>
          {points.map(({ x, y }, index) => y !== null && <span
            key={attempts[index].attempt_id} className={styles.point} data-selected={index === selected}
            style={{ left: x + "%", top: y + "%" }} />)}
        </div>
        <div className={styles.chartRange}>
          <span>{attempts.length === 1 ? "1 completed attempt" : "Oldest"}</span>
          {attempts.length > 1 && <span>Latest</span>}
        </div>
      </div>
    ) : <div className={styles.chartEmpty}>Complete an attempt with graded answers to plot your accuracy.</div>}
    <div className={styles.inspect}>
      <label>Inspect an attempt
        <select value={attempt.attempt_id} onChange={event => setSelectedId(event.target.value)}>
          {attempts.map(({ attempt_id, completed_at, title }, index) =>
            <option key={attempt_id} value={attempt_id}>{index + 1}. {formatDate.format(new Date(completed_at))} · {title}</option>)}
        </select>
      </label>
      <div className={styles.attemptDetail} aria-live="polite">
        <strong>{percent(attempt.result.correct, attempt.result.correct + attempt.result.wrong)}</strong>
        <span>{attempt.result.correct} correct · {attempt.result.wrong} incorrect · {attempt.result.skipped} skipped</span>
      </div>
      <Link href={"/history/" + attempt.attempt_id}>View result</Link>
    </div>
  </section>;
}

export default function StudentPerformance({ attempts, profileId }: {
  attempts: HistoryAttempt[];
  profileId: string;
}) {
  const [windowSize, setWindowSize] = useState(RECENT_ATTEMPT_LIMIT);
  const recent = attempts.slice(0, windowSize).reverse();
  const counts = recent.reduce((total, { result, source }) => {
    for (const { key } of outcomes) total[key] += result[key];
    total.duration += result.duration_ms;
    if (source === "device") total.device++;
    return total;
  }, { correct: 0, wrong: 0, skipped: 0, device: 0, duration: 0 });
  const graded = counts.correct + counts.wrong;
  const confidence = confidenceLevels.map(level => ({
    ...level,
    ...recent.reduce((counts, { result }) => {
      const bucket = result.confidence?.[level.key];
      counts.correct += bucket?.correct ?? 0;
      counts.wrong += bucket?.wrong ?? 0;
      return counts;
    }, { correct: 0, wrong: 0 }),
  }));
  const largestBucket = Math.max(...confidence.map(bucket => bucket.correct + bucket.wrong));

  if (!attempts.length) return <section className={styles.panel} aria-labelledby="performance-heading">
    <h2 id="performance-heading">Performance</h2>
    <p>Your performance analytics will appear here.</p>
    <Link className="button primary" href={"/practice/" + profileId}>Open Practice</Link>
  </section>;

  return <section className={styles.performance} aria-labelledby="performance-heading">
    <div className={styles.sectionHeader}>
      <div>
        <h2 id="performance-heading">Performance</h2>
        <p>Showing {recent.length} recent {recent.length === 1 ? "attempt" : "attempts"} across web and Pi</p>
      </div>
      <label>Attempt range
        <select value={windowSize} onChange={event => setWindowSize(Number(event.target.value))}>
          <option value={5}>Last 5 attempts</option>
          <option value={10}>Last 10 attempts</option>
          <option value={RECENT_ATTEMPT_LIMIT}>Last {RECENT_ATTEMPT_LIMIT} attempts</option>
        </select>
      </label>
    </div>

    <dl className={styles.metrics}>
      <div><dt>Completed attempts</dt><dd>{formatCount.format(recent.length)}</dd>
        <dd className={styles.metricNote}>{recent.length - counts.device} web · {counts.device} Pi</dd></div>
      <div><dt>Overall accuracy</dt><dd>{percent(counts.correct, graded)}</dd>
        <dd className={styles.metricNote}>Across graded answers</dd></div>
      <div><dt>Graded answers</dt><dd>{formatCount.format(graded)}</dd>
        <dd className={styles.metricNote}>{formatCount.format(counts.correct)} correct</dd></div>
      <div><dt>Practice time</dt><dd>{displayDuration(counts.duration)}</dd>
        <dd className={styles.metricNote}>Recorded across these attempts</dd></div>
    </dl>

    <div className={styles.charts}>
      <AccuracyTrend attempts={recent} />
      <div className={styles.sideCharts}>
        <section className={styles.panel} aria-labelledby="answer-breakdown">
          <h2 id="answer-breakdown">Answer breakdown</h2>
          <div className={styles.stacked} aria-hidden="true">
            {outcomes.map(({ key }) => <span key={key} data-outcome={key} style={{ flexGrow: counts[key] }} />)}
          </div>
          <ul className={styles.outcomes}>
            {outcomes.map(({ key, label }) => <li key={key}>
              <span data-outcome={key} aria-hidden="true" />
              <div>{label}<strong>{formatCount.format(counts[key])}</strong></div>
            </li>)}
          </ul>
        </section>
        <section className={styles.panel} aria-labelledby="confidence-breakdown">
          <h2 id="confidence-breakdown">Confidence vs. results</h2>
          <p>Graded answers at each confidence level</p>
          {largestBucket === 0
            ? <p className={styles.quiet}>No confidence results in these attempts.</p>
            : <ul className={styles.confidenceBars}>
              {confidence.map(({ key, label, correct, wrong }) => <li key={key}>
                <div className={styles.barLabel}><span>{label}</span>
                  <span>{correct + wrong ? `${correct} correct · ${wrong} incorrect` : "No answers"}</span></div>
                <div className={styles.stacked} aria-hidden="true">
                  <span data-outcome="correct" style={{ width: correct / largestBucket * 100 + "%" }} />
                  <span data-outcome="wrong" style={{ width: wrong / largestBucket * 100 + "%" }} />
                </div>
              </li>)}
            </ul>}
        </section>
      </div>
    </div>
  </section>;
}
