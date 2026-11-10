"use client";

import { useEffect, useState } from "react";
import { studentApi } from "@/lib/student-api";

export default function NeetPreview() {
  const [questions, setQuestions] = useState<string[]>();
  const [error, setError] = useState(false);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let active = true;
    studentApi<{ questions: string[] }>("library/streams/neet")
      .then(({ questions }) => { if (active) setQuestions(questions); })
      .catch(() => { if (active) setError(true); });
    return () => { active = false; };
  }, [revision]);

  return (
    <section aria-labelledby="neet-preview-title">
      <h2 id="neet-preview-title">NEET sample preview</h2>
      <p className="mb-4">Explore example questions from the original Biology demo sets while the NEET stream is in development.</p>
      {error ? (
        <div className="empty-state">
          <p role="alert">The NEET samples could not be loaded.</p>
          <button type="button" className="button secondary" onClick={() => {
            setError(false);
            setRevision((value) => value + 1);
          }}>Reload samples</button>
        </div>
      ) : !questions ? (
        <p role="status">Loading NEET samples…</p>
      ) : (
        <article className="content-card">
          <h3 className="font-semibold">Biology sample questions</h3>
          <ol className="mt-3 list-decimal space-y-2 pl-5">
            {questions.map((question) => <li key={question}>{question}</li>)}
          </ol>
        </article>
      )}
    </section>
  );
}
