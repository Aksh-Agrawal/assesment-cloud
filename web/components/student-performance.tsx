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

  return <section className={styles.panel} aria-labelledby="accuracy-trend">
    <div className={styles.panelHeader}>
      <h2 id="accuracy-trend">Accuracy trend</h2>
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
    <details className={styles.inspectPanel}>
      <summary>Inspect an attempt</summary>
      <div className={styles.inspect}>
        <div className={styles.inspectControl}>
          <label htmlFor="analytics-inspect-attempt">Attempt</label>
          <select id="analytics-inspect-attempt" value={attempt.attempt_id} onChange={event => setSelectedId(event.target.value)}>
            {attempts.map(({ attempt_id, completed_at, title }, index) =>
              <option key={attempt_id} value={attempt_id}>{index + 1}. {formatDate.format(new Date(completed_at))} · {title}</option>)}
          </select>
        </div>
        <div className={styles.attemptDetail} aria-live="polite">
          <strong>{percent(attempt.result.correct, attempt.result.correct + attempt.result.wrong)}</strong>
          <span>{attempt.result.correct} correct · {attempt.result.wrong} incorrect · {attempt.result.skipped} skipped</span>
        </div>
        <Link href={"/history/" + attempt.attempt_id}>View result</Link>
      </div>
    </details>
  </section>;
}

function RecentAttempts({ attempts, profileId, search }: {
  attempts: HistoryAttempt[];
  profileId: string;
  search: string;
}) {
  const query = search.trim().toLowerCase();
  const matches = attempts.filter(attempt => attempt.title.toLowerCase().includes(query));
  return <section className={styles.panel} aria-labelledby="recent-attempts">
    <div className={styles.panelHeader}>
      <h2 id="recent-attempts">Recent attempts</h2>
      <Link className={styles.viewAll} href={"/history/profile/" + profileId}>View all attempts</Link>
    </div>
    {matches.length ? <table className={styles.attemptTable}>
      <thead><tr><th scope="col">Practice set</th><th scope="col">Completed</th><th scope="col">Source</th><th scope="col">Accuracy</th><th scope="col">Result</th></tr></thead>
      <tbody>{matches.slice(0, 5).map(attempt => <tr key={attempt.attempt_id}>
        <th scope="row">{attempt.title}</th>
        <td><time dateTime={attempt.completed_at}>{formatDate.format(new Date(attempt.completed_at))}</time></td>
        <td><span className={styles.badge} data-source={attempt.source}>{attempt.source === "device" ? "Pi" : "Web"}</span></td>
        <td>{percent(attempt.result.correct, attempt.result.correct + attempt.result.wrong)}</td>
        <td><Link href={"/history/" + attempt.attempt_id} aria-label={"Review " + attempt.title}>Review</Link></td>
      </tr>)}</tbody>
    </table> : <p role="status" className={styles.quiet}>No recent attempts match your search.</p>}
  </section>;
}

export default function StudentPerformance({ attempts, profileId, search }: {
  attempts: HistoryAttempt[];
  profileId: string;
  search: string;
}) {
  const [windowSize, setWindowSize] = useState(RECENT_ATTEMPT_LIMIT);
  const recent = attempts.slice(0, windowSize).reverse();
  const counts = recent.reduce((total, { result, source }) => {
    for (const { key } of outcomes) total[key] += result[key];
    total.duration += result.duration_ms;
    if (result.response_time_ms !== undefined) {
      total.responseTime += result.response_time_ms;
      total.answered += result.answered ?? result.correct + result.wrong;
    }
    if (source === "device") total.device++;
    return total;
  }, { correct: 0, wrong: 0, skipped: 0, device: 0, duration: 0, responseTime: 0, answered: 0 });
  const graded = counts.correct + counts.wrong;
  const averageAnswerTime = counts.answered ? Math.round(counts.responseTime / counts.answered) : null;
  const confidence = confidenceLevels.map(level => ({
    ...level,
    ...recent.reduce((counts, { result }) => {
      const bucket = result.confidence?.[level.key];
      counts.correct += bucket?.correct ?? 0;
      counts.wrong += bucket?.wrong ?? 0;
      return counts;
    }, { correct: 0, wrong: 0 }),
  }));
  const largestBucket = Math.max(...confidence.flatMap(({ correct, wrong }) => [correct, wrong]));
  const tickStep = Math.max(1, Math.ceil(largestBucket / 4));
  const confidenceTicks = [4, 3, 2, 1, 0].map(tick => tick * tickStep);

  if (!attempts.length) return <>
    <h1>Analytics overview</h1>
    <section className={styles.panel} aria-label="Performance">
      <p>Your performance analytics will appear here.</p>
      <Link className="button primary" href={"/practice/" + profileId}>Open Practice</Link>
    </section>
  </>;

  return <section className={styles.performance} aria-label="Performance">
    <div className={styles.rangeControl}>
      <h1>Analytics overview</h1>
      <label><span className="visually-hidden">Attempt range</span>
        <select value={windowSize} onChange={event => setWindowSize(Number(event.target.value))}>
          <option value={5}>Last 5 attempts</option>
          <option value={10}>Last 10 attempts</option>
          <option value={RECENT_ATTEMPT_LIMIT}>Last {RECENT_ATTEMPT_LIMIT} attempts</option>
        </select>
      </label>
    </div>
    <div className={styles.metrics}>
      <section className={styles.panel} aria-labelledby="completed-attempts">
        <h2 id="completed-attempts">Completed attempts</h2>
        <svg className={styles.metricIcon} viewBox="0 0 24 24" aria-hidden="true"><path d="M8 4H5v17h14V4h-3 M9 3h6v4H9z M8 13l3 3 5-6" /></svg>
        <strong>{formatCount.format(recent.length)}</strong>
        <dl className={styles.metricDetails}>
          <div><dt>Web</dt><dd>{formatCount.format(recent.length - counts.device)}</dd></div>
          <div><dt>Raspberry Pi</dt><dd>{formatCount.format(counts.device)}</dd></div>
        </dl>
      </section>
      <section className={styles.panel} aria-labelledby="overall-accuracy">
        <h2 id="overall-accuracy">Overall accuracy</h2>
        <svg className={styles.metricIcon} viewBox="0 0 24 24" aria-hidden="true"><path d="M21 12a9 9 0 1 1-9-9 9 9 0 0 1 9 9z M8 12l3 3 5-6" /></svg>
        <strong>{percent(counts.correct, graded)}</strong>
        <dl className={styles.metricDetails}>
          {outcomes.map(({ key, label }) => <div key={key} data-result={key}>
            <dt>{label}</dt><dd>{formatCount.format(counts[key])}</dd>
          </div>)}
        </dl>
      </section>
      <section className={`${styles.panel} ${styles.timeCard}`} aria-labelledby="practice-time">
        <h2 id="practice-time">Practice time</h2>
        <svg className={styles.metricIcon} viewBox="0 0 24 24" aria-hidden="true"><path d="M21 12a9 9 0 1 1-9-9 9 9 0 0 1 9 9z M12 7v5l3 2" /></svg>
        <strong>{displayDuration(counts.duration)}</strong>
        <p className={styles.quiet}>{formatCount.format(graded)} graded {graded === 1 ? "answer" : "answers"}</p>
      </section>
      <section className={`${styles.panel} ${styles.answerTimeCard}`} aria-labelledby="average-answer-time">
        <h2 id="average-answer-time">Average answer time</h2>
        <svg className={styles.metricIcon} viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3a9 9 0 1 0 9 9 9 9 0 0 0-9-9z M12 7v5l3 2" /></svg>
        <strong>{averageAnswerTime === null ? "-" : averageAnswerTime < 60_000
          ? `${Math.round(averageAnswerTime / 1000)} sec`
          : `${Math.floor(averageAnswerTime / 60_000)}m ${Math.round(averageAnswerTime % 60_000 / 1000)}s`}</strong>
        <p className={styles.quiet}>across answered questions</p>
      </section>
    </div>

    <div className={styles.charts}>
      <section className={styles.panel} aria-labelledby="confidence-breakdown">
        <div className={styles.panelHeader}>
          <h2 id="confidence-breakdown">Confidence vs. results</h2>
          <ul className={styles.legend}>
            {outcomes.slice(0, 2).map(({ key, label }) => <li key={key}>
              <span data-outcome={key} aria-hidden="true" />{label}
            </li>)}
          </ul>
        </div>
        {largestBucket ? <>
          <div className={styles.chart} aria-hidden="true">
            <div className={styles.chartAxis}>{confidenceTicks.map(value => <span key={value}>{value}</span>)}</div>
            <div className={styles.chartBody}>
              <div className={styles.gridLines}>{confidenceTicks.map(value => <i key={value} />)}</div>
              <div className={styles.barGroups}>
                {confidence.map(({ key, correct, wrong }) => <div key={key}>
                  <span data-outcome="correct" style={{ height: correct / confidenceTicks[0] * 100 + "%" }} />
                  <span data-outcome="wrong" style={{ height: wrong / confidenceTicks[0] * 100 + "%" }} />
                </div>)}
              </div>
            </div>
            <div className={styles.barLabels}>{confidence.map(({ key, label }) => <span key={key}>{label}</span>)}</div>
          </div>
          <ul className="visually-hidden">
            {confidence.map(({ key, label, correct, wrong }) => <li key={key}>{label}, {correct} correct, {wrong} incorrect</li>)}
          </ul>
        </> : <div className={styles.chartEmpty}>No confidence results in these attempts.</div>}
      </section>
      <AccuracyTrend attempts={recent} />
    </div>
    <RecentAttempts attempts={attempts} profileId={profileId} search={search} />
  </section>;
}
