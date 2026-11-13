"use client";

import Link from "next/link";
import katex from "katex";
import sanitizeHtml from "sanitize-html";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { studentApi } from "@/lib/student-api";

export type JeeMainChapter = {
  id: string;
  subject: string;
  title: string;
  count: number | null;
  years: number[];
  library_packs?: { set_id: string; title: string; question_count: number }[];
};
export type JeeMainCatalog = { chapters: JeeMainChapter[]; total: number | null; min_year?: number };
type QuestionPage = {
  total: number;
  question: {
    id: string; paper: string; kind: "choice" | "numeric"; prompt: string;
    options: { key: string; text: string }[];
  };
};
type Check = { correct: boolean; answer: string; solution: string };

const figureHosts = new Set(["cdn-question-pool.getmarks.app", "cdn.quizrr.in"]);
const mathTags = [
  "math", "mi", "mn", "mo", "mtext", "mspace", "mrow", "mfrac", "msqrt", "mroot",
  "mstyle", "merror", "mpadded", "mphantom", "mfenced", "menclose", "msub", "msup",
  "msubsup", "munder", "mover", "munderover", "mmultiscripts", "mprescripts", "none",
  "mtable", "mtr", "mtd", "maligngroup", "malignmark", "mstack", "msrow", "msline",
  "maction", "semantics",
];
const mathAttributes = [
  "accent", "accentunder", "actiontype", "bevelled", "charalign", "close", "columnalign",
  "columnlines", "columnspacing", "dir", "display", "displaystyle", "equalcolumns",
  "equalrows", "frame", "largeop", "linebreak", "lspace", "mathbackground", "mathsize",
  "mathvariant", "notation", "open", "rowlines", "rowspacing", "separators", "stackalign",
  "stretchy", "underaccent", "voffset", "width",
];

function safeFigure(source: string) {
  const url = source.trim();
  if (url.length <= 2_000_000 && /^data:image\/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/.test(url)) return url;
  try {
    const parsed = new URL(url);
    if (parsed.protocol === "https:" && !parsed.username && !parsed.password && !parsed.port &&
        figureHosts.has(parsed.hostname)) return parsed.href;
  } catch {
    return undefined;
  }
  return undefined;
}

function RichText({ text }: { text: string }) {
  const html = useMemo(() => {
    const math: string[] = [];
    const input = text.replace(/<(\/?)(?:mml|m):(?=[a-z])/gi, "<$1")
      .replace(/\\begin\{array\}[\s\S]*?\\end\{array\}/g,
        block => block.replace(/<br\s*\/?\s*>/gi, " ").replaceAll("$", ""));
    const marked = input.replace(/\$\$([\s\S]*?)\$\$|\$([^$]+)\$/g, (_, display, inline) => {
      const expression = (display ?? inline).replaceAll("&lt;", "<").replaceAll("&gt;", ">").replaceAll("&amp;", "&");
      return "ZZJEEMATH" + (math.push(katex.renderToString(expression, {
        displayMode: display !== undefined, trust: false, throwOnError: false,
        strict: "ignore", maxExpand: 500, maxSize: 30,
      })) - 1) + "ZZ";
    });
    return sanitizeHtml(marked, {
      allowedTags: ["p", "div", "span", "br", "b", "strong", "i", "em", "u", "sub", "sup",
        "ul", "ol", "li", "blockquote", "table", "thead", "tbody", "tr", "th", "td", "img", ...mathTags],
      allowedAttributes: {
        ...Object.fromEntries(mathTags.map(tag => [tag, mathAttributes])),
        img: ["src", "alt", "loading", "referrerpolicy"], th: ["colspan", "rowspan"], td: ["colspan", "rowspan"],
      },
      allowedSchemes: ["https"],
      allowedSchemesByTag: { img: ["https", "data"] },
      transformTags: {
        img: (_tag, attributes): sanitizeHtml.Tag => {
          const src = safeFigure(attributes.src || "");
          return src ? {
            tagName: "img", attribs: {
              src, alt: attributes.alt || "Figure supplied with the question",
              loading: "lazy", referrerpolicy: "no-referrer",
            },
          } : { tagName: "span", attribs: {}, text: "Figure unavailable." };
        },
      },
    }).split(/(<[^>]+>)/g).map(segment => segment.startsWith("<") ? segment :
      segment.replace(/ZZJEEMATH(\d+)ZZ/g, (_, index) => math[Number(index)] ?? "")).join("");
  }, [text]);
  return <div className="jee-rich-text" dangerouslySetInnerHTML={{ __html: html }} />;
}

export default function JeeMain({ initialChapterId, libraryHref = "/library" }: {
  initialChapterId?: string;
  libraryHref?: string;
}) {
  const [catalog, setCatalog] = useState<JeeMainCatalog | null>(null);
  const [location, setLocation] = useState({ chapterId: "", year: "", index: 0 });
  const [page, setPage] = useState<QuestionPage | null>(null);
  const [loadError, setLoadError] = useState("");
  const [retry, setRetry] = useState(0);
  const [answer, setAnswer] = useState("");
  const [result, setResult] = useState<Check | null>(null);
  const [checkError, setCheckError] = useState("");
  const [checking, setChecking] = useState(false);
  const [savingPacks, setSavingPacks] = useState(false);
  const [saveMessage, setSaveMessage] = useState("");
  const { chapterId, year, index } = location;
  const chapter = catalog?.chapters.find(item => item.id === chapterId);
  const subjects = [...new Set(catalog?.chapters.map(item => item.subject))];
  const path = "jee-main/chapters/" + chapterId;

  useEffect(() => {
    let active = true;
    studentApi<JeeMainCatalog>("jee-main").then(data => {
      if (active) {
        setCatalog(data);
        const first = data.chapters.find((chapter) => chapter.id === initialChapterId) ?? data.chapters[0];
        setLocation(previous => previous.chapterId || !data.chapters.length
          ? previous : { chapterId: first.id, year: "", index: 0 });
      }
    }).catch(error => { if (active) setLoadError(error.message); });
    return () => { active = false; };
  }, [initialChapterId, retry]);

  useEffect(() => {
    if (!chapterId) return;
    let active = true;
    const query = new URLSearchParams({ index: String(index) });
    if (year) query.set("year", year);
    studentApi<QuestionPage>(path + "/question?" + query).then(data => {
      if (active) setPage(data);
    }).catch(error => { if (active) setLoadError(error.message); });
    return () => { active = false; };
  }, [chapterId, index, path, retry, year]);

  function move(next: typeof location) {
    setPage(null);
    setAnswer("");
    setResult(null);
    setCheckError("");
    setLoadError("");
    setSaveMessage("");
    setLocation(next);
  }

  async function saveChapterPacks() {
    if (!chapter?.library_packs?.length || savingPacks) return;
    setSavingPacks(true);
    setSaveMessage("");
    let completed = 0;
    try {
      for (const pack of chapter.library_packs) {
        await studentApi("collection/" + encodeURIComponent(pack.set_id), "PUT");
        completed += 1;
      }
      setSaveMessage(completed + " JEE pack(s) saved to My Library. Open Library to add them to Practice and send to Pi.");
    } catch (error) {
      setSaveMessage(completed + " pack(s) saved. " +
        (error instanceof Error ? error.message : "Try saving the remaining packs again."));
    } finally {
      setSavingPacks(false);
    }
  }

  async function check(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!page || checking || !answer.trim()) return;
    setChecking(true);
    setCheckError("");
    try {
      setResult(await studentApi<Check>(path + "/check", "POST", {
        question_id: page.question.id, answer: answer.trim(),
      }));
    } catch (error) {
      setCheckError(error instanceof Error ? error.message : "Unable to check this answer.");
    } finally {
      setChecking(false);
    }
  }

  return (
    <section className="jee-main-page" aria-labelledby="jee-main-title">
      <Link href={libraryHref}>Back to Library</Link>
      <h1 id="jee-main-title">JEE Main</h1>
      <p>Practise previous-year questions from MARKS, one at a time.</p>
      {catalog && <p>{catalog.total === null
        ? `Question total unavailable across ${catalog.chapters.length} chapters`
        : `${catalog.total.toLocaleString()} questions across ${catalog.chapters.length} chapters`}</p>}
      {loadError && <div>
        <p role="alert">{loadError}</p>
        <button className="button" type="button" onClick={() => { setLoadError(""); setRetry(retry + 1); }}>Try again</button>
      </div>}
      {!catalog && !loadError && <p role="status">Loading the JEE Main question bank…</p>}
      {catalog?.chapters.length === 0 && <p>The JEE Main question bank is empty.</p>}
      {chapter && Boolean(chapter.library_packs?.length) && <div className="jee-library-actions">
        <p>{chapter.library_packs?.length} downloadable pack(s) for this chapter</p>
        <button type="button" className="button secondary" disabled={savingPacks}
          onClick={() => void saveChapterPacks()}>
          {savingPacks ? "Saving…" : "Save chapter packs to My Library"}
        </button>
        {saveMessage && <p role="status">{saveMessage}</p>}
      </div>}
      {chapter && <div className="jee-filters">
        <label>Subject<select value={chapter.subject} disabled={checking} onChange={event => {
          const next = catalog?.chapters.find(item => item.subject === event.target.value);
          if (next) move({ chapterId: next.id, year: "", index: 0 });
        }}>
          {subjects.map(subject => <option key={subject}>{subject}</option>)}
        </select></label>
        <label>Chapter<select value={chapterId} disabled={checking} onChange={event =>
          move({ chapterId: event.target.value, year: "", index: 0 })}>
          {catalog?.chapters.filter(item => item.subject === chapter.subject).map(item =>
            <option key={item.id} value={item.id}>{item.title}</option>)}
        </select></label>
        <label>Year<select value={year} disabled={checking} onChange={event =>
          move({ chapterId, year: event.target.value, index: 0 })}>
          <option value="">All years</option>
          {chapter.years.map(value => <option key={value}>{value}</option>)}
        </select></label>
      </div>}
      {chapter && !page && !loadError && <p role="status">Loading question…</p>}
      {page && <article className="jee-question">
        <h2>Question {index + 1} of {page.total}</h2>
        <p>{page.question.paper}</p>
        <RichText text={page.question.prompt} />
        <form onSubmit={event => void check(event)}>
          <fieldset disabled={checking || Boolean(result)}>
            <legend>{page.question.kind === "numeric" ? "Enter your answer" : "Choose one answer"}</legend>
            {page.question.kind === "numeric" ? (
              <input aria-label="Numerical answer" inputMode="decimal" autoComplete="off"
                value={answer} onChange={event => setAnswer(event.target.value)} />
            ) : page.question.options.map(option => (
              <div className="jee-choice" key={option.key}>
                <input id={"jee-option-" + option.key} type="radio" name="jee-answer" value={option.key}
                  checked={answer === option.key} onChange={() => setAnswer(option.key)}
                  aria-labelledby={"jee-option-label-" + option.key + " jee-option-text-" + option.key} />
                <label id={"jee-option-label-" + option.key} htmlFor={"jee-option-" + option.key}>
                  {option.key}.
                </label>
                <div id={"jee-option-text-" + option.key}><RichText text={option.text} /></div>
              </div>
            ))}
          </fieldset>
          {!result && <button type="submit" className="button primary" disabled={checking || !answer.trim()}>
            {checking ? "Checking…" : "Check answer"}
          </button>}
          {checkError && <p role="alert">{checkError}</p>}
        </form>
        {result && <div role="status">
          <p><strong>{result.correct ? "Correct" : "Incorrect"}</strong> · Answer: {result.answer}</p>
          {result.solution && <RichText text={result.solution} />}
        </div>}
        <div className="paging-actions" role="group" aria-label="Question navigation">
          <button type="button" className="button secondary" data-paging-icon="previous" aria-label="Previous question"
            disabled={checking || index === 0} onClick={() => move({ chapterId, year, index: index - 1 })}>
            <span className="paging-label">Previous question</span>
          </button>
          <button type="button" className={result ? "button primary" : "button secondary"} data-paging-icon="next"
            aria-label="Next question" disabled={checking || index + 1 >= page.total}
            onClick={() => move({ chapterId, year, index: index + 1 })}>
            <span className="paging-label">Next question</span>
          </button>
        </div>
      </article>}
    </section>
  );
}
