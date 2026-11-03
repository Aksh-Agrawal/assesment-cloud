"use client";

import { use, useEffect, useState, useRef } from "react";
import Link from "next/link";

type Option = {
  key: string;
  text: string;
};

type Question = {
  id: string;
  position: number;
  question_text: string;
  options: Option[];
  correct_key: string;
  explanation: string;
  needs_answer?: boolean;
  confidence?: string;
};

type SessionContext = {
  status: string;
  student_name: string;
  profile_name: string;
  exam_context: string;
  expires_at: string;
  candidate_questions: Question[];
  metadata_suggestion: {
    title: string;
    subject: string;
    chapter: string;
    question_count?: number;
  };
  result_set_id: string | null;
  error_code?: string;
  error_message?: string;
};

export default function QuickAddMobilePage({
  params,
}: {
  params: Promise<{ token: string }>;
}) {
  const { token } = use(params);

  const [loading, setLoading] = useState(true);
  const [sessionContext, setSessionContext] = useState<SessionContext | null>(null);
  const [errorBanner, setErrorBanner] = useState<string>("");
  const [expired, setExpired] = useState(false);

  // Flow mode: 'select_mode' | 'pdf_uploading' | 'processing' | 'review' | 'manual_builder' | 'publishing' | 'published'
  const [mode, setMode] = useState<string>("select_mode");
  const [uploadProgress, setUploadProgress] = useState<number>(0);
  const [processingStatusText, setProcessingStatusText] = useState<string>("");

  // Review & Edit state
  const [questions, setQuestions] = useState<Question[]>([]);
  const [title, setTitle] = useState("");
  const [subject, setSubject] = useState("");
  const [chapter, setChapter] = useState("");
  const [addToPractice, setAddToPractice] = useState(true);
  const [publishedPack, setPublishedPack] = useState<{
    set_id: string;
    title: string;
    question_count: number;
  } | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    async function initSession() {
      try {
        setLoading(true);
        setErrorBanner("");
        const res = await fetch(`/api/mobile-upload/${encodeURIComponent(token)}`);
        if (res.status === 410) {
          setExpired(true);
          setLoading(false);
          return;
        }
        if (!res.ok) {
          const body = await res.json().catch(() => ({}));
          setErrorBanner(body.detail?.message || "Invalid or expired link.");
          setLoading(false);
          return;
        }

        const data: SessionContext = await res.json();
        setSessionContext(data);

        // Prepopulate metadata
        setTitle(data.metadata_suggestion.title || `${data.profile_name} Practice`);
        setSubject(data.metadata_suggestion.subject || "Biology");
        setChapter(data.metadata_suggestion.chapter || "Quick Add Practice");

        if (data.status === "SYNCING_TO_DEVICE" || data.status === "READY" || data.status === "COMPLETED") {
          setMode("published");
          if (data.result_set_id) {
            setPublishedPack({
              set_id: data.result_set_id,
              title: data.metadata_suggestion.title || "Quick Add Questions",
              question_count: data.candidate_questions?.length || 0,
            });
          }
        } else if (data.status === "NEEDS_REVIEW" && data.candidate_questions?.length > 0) {
          setQuestions(data.candidate_questions);
          setMode("review");
        } else {
          setMode("select_mode");
        }
      } catch (err) {
        setErrorBanner("Network error. Please check your phone's internet connection.");
      } finally {
        setLoading(false);
      }
    }

    if (token) {
      void initSession();
    }
  }, [token]);

  const handleFileUpload = async (file: File) => {
    if (!file) return;

    if (file.size > 20 * 1024 * 1024) {
      setErrorBanner("File size exceeds 20 MB limit.");
      return;
    }

    setErrorBanner("");
    setMode("pdf_uploading");
    setUploadProgress(15);
    setProcessingStatusText("Uploading document...");

    const formData = new FormData();
    formData.append("file", file);

    try {
      // Simulate real progress steps
      const progressTimer = setInterval(() => {
        setUploadProgress((prev) => {
          if (prev >= 85) {
            clearInterval(progressTimer);
            return 85;
          }
          return prev + 20;
        });
      }, 150);

      const res = await fetch(`/api/mobile-upload/${encodeURIComponent(token)}/upload`, {
        method: "POST",
        body: formData,
      });

      clearInterval(progressTimer);
      setUploadProgress(100);

      if (!res.ok) {
        const errorData = await res.json().catch(() => ({}));
        const msg = errorData.detail?.message || errorData.detail || "Could not process file.";
        setErrorBanner(msg);
        setMode("select_mode");
        return;
      }

      setMode("processing");
      setProcessingStatusText("Detecting questions...");

      const data = await res.json();
      const extracted: Question[] = data.candidate_questions || [];

      if (!extracted.length) {
        setErrorBanner("No questions could be detected in this document. Please try typing questions manually.");
        setMode("select_mode");
        return;
      }

      setQuestions(extracted);
      if (data.metadata_suggestion) {
        if (data.metadata_suggestion.title) setTitle(data.metadata_suggestion.title);
        if (data.metadata_suggestion.subject) setSubject(data.metadata_suggestion.subject);
        if (data.metadata_suggestion.chapter) setChapter(data.metadata_suggestion.chapter);
      }

      setMode("review");
    } catch {
      setErrorBanner("Upload interrupted. Please check network and try again.");
      setMode("select_mode");
    }
  };

  const handlePublish = async () => {
    setErrorBanner("");

    // Check that every question has a correct answer selected
    const missingAnswerIdx = questions.findIndex((q) => !q.correct_key || !["A", "B", "C", "D"].includes(q.correct_key.toUpperCase()));
    if (missingAnswerIdx !== -1) {
      setErrorBanner(`Question ${missingAnswerIdx + 1} needs a correct answer. Please select A, B, C, or D before publishing.`);
      const elem = document.getElementById(`question-card-${missingAnswerIdx}`);
      if (elem) elem.scrollIntoView({ behavior: "smooth", block: "center" });
      return;
    }

    if (!title.trim()) {
      setErrorBanner("Please provide a title for this question set.");
      return;
    }

    setMode("publishing");
    try {
      const payload = {
        title: title.trim(),
        subject: subject.trim() || "Biology",
        chapter: chapter.trim() || "Practice",
        questions: questions.map((q) => ({
          question_text: q.question_text.trim(),
          options: q.options.map((opt) => ({
            key: opt.key.toUpperCase(),
            text: opt.text.trim(),
          })),
          correct_key: q.correct_key.toUpperCase(),
          explanation: q.explanation?.trim() || "",
        })),
        add_to_practice: addToPractice,
      };

      const res = await fetch(`/api/mobile-upload/${encodeURIComponent(token)}/publish`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const errorData = await res.json().catch(() => ({}));
        setErrorBanner(errorData.detail?.message || "Publishing failed. Please verify question text.");
        setMode("review");
        return;
      }

      const data = await res.json();
      setPublishedPack({
        set_id: data.set_id,
        title: data.title || title,
        question_count: data.question_count || questions.length,
      });
      setMode("published");
    } catch {
      setErrorBanner("Network error while publishing. Please tap Publish again.");
      setMode("review");
    }
  };

  const updateQuestionText = (index: number, text: string) => {
    setQuestions((prev) =>
      prev.map((q, i) => (i === index ? { ...q, question_text: text } : q)),
    );
  };

  const updateOptionText = (qIndex: number, optKey: string, text: string) => {
    setQuestions((prev) =>
      prev.map((q, i) =>
        i === qIndex
          ? {
              ...q,
              options: q.options.map((opt) =>
                opt.key === optKey ? { ...opt, text } : opt,
              ),
            }
          : q,
      ),
    );
  };

  const selectCorrectKey = (qIndex: number, key: string) => {
    setQuestions((prev) =>
      prev.map((q, i) =>
        i === qIndex ? { ...q, correct_key: key, needs_answer: false } : q,
      ),
    );
  };

  const updateExplanation = (index: number, text: string) => {
    setQuestions((prev) =>
      prev.map((q, i) => (i === index ? { ...q, explanation: text } : q)),
    );
  };

  const deleteQuestion = (index: number) => {
    if (questions.length <= 1) {
      setErrorBanner("You need at least one question in the set.");
      return;
    }
    setQuestions((prev) =>
      prev.filter((_, i) => i !== index).map((q, i) => ({ ...q, position: i + 1 })),
    );
  };

  const addNewQuestion = () => {
    const newQ: Question = {
      id: `q-${Date.now()}`,
      position: questions.length + 1,
      question_text: "",
      options: [
        { key: "A", text: "" },
        { key: "B", text: "" },
        { key: "C", text: "" },
        { key: "D", text: "" },
      ],
      correct_key: "A",
      explanation: "",
      needs_answer: false,
    };
    setQuestions((prev) => [...prev, newQ]);
  };

  const startManualBuilder = () => {
    setErrorBanner("");
    if (!questions.length) {
      addNewQuestion();
    }
    setMode("review");
  };

  // ---------------------------------------------------------------------------
  // RENDER: Loading Skeleton
  // ---------------------------------------------------------------------------
  if (loading) {
    return (
      <main className="min-h-screen bg-[#F5F7F2] p-4 flex flex-col items-center justify-center font-sans">
        <div className="w-full max-w-md bg-white rounded-2xl p-6 shadow-sm border border-[#DCE4DC] space-y-4">
          <div className="h-6 w-32 bg-[#E7EEE5] rounded-md animate-pulse" />
          <div className="h-4 w-48 bg-[#E7EEE5] rounded-md animate-pulse" />
          <div className="h-28 bg-[#F0F4ED] rounded-xl animate-pulse" />
          <div className="h-12 bg-[#E7EEE5] rounded-xl animate-pulse" />
        </div>
      </main>
    );
  }

  // ---------------------------------------------------------------------------
  // RENDER: Expired / Invalid
  // ---------------------------------------------------------------------------
  if (expired) {
    return (
      <main className="min-h-screen bg-[#F5F7F2] p-4 flex flex-col items-center justify-center font-sans">
        <div className="w-full max-w-md bg-white rounded-2xl p-6 shadow-sm border border-[#DCE4DC] text-center space-y-4">
          <div className="w-14 h-14 bg-[#FFF0ED] text-[#D85A38] rounded-full mx-auto flex items-center justify-center text-2xl font-bold">
            !
          </div>
          <h1 className="text-xl font-bold text-[#18332E]">This upload link has expired</h1>
          <p className="text-[#66746D] text-sm">
            Upload links stay active for 10 minutes. Please tap <strong>Quick Add Questions</strong> on your Assessment Device to generate a fresh QR code.
          </p>
        </div>
      </main>
    );
  }

  return (
    <main className="min-h-screen bg-[#F5F7F2] text-[#18332E] font-sans pb-12">
      {/* Top Header */}
      <header className="bg-white border-b border-[#DCE4DC] px-4 py-3 sticky top-0 z-20">
        <div className="max-w-md mx-auto flex items-center justify-between">
          <div className="flex items-center gap-2">
            <span className="w-7 h-7 bg-[#E8F1EC] text-[#11634F] rounded-lg flex items-center justify-center text-sm font-bold">
              ⚡
            </span>
            <span className="font-semibold text-base">Quick Add</span>
          </div>
          {sessionContext && (
            <span className="text-xs bg-[#E7EEE5] text-[#2C4A3E] px-2.5 py-1 rounded-full font-medium">
              {sessionContext.student_name}
            </span>
          )}
        </div>
      </header>

      <div className="max-w-md mx-auto p-4 space-y-4">
        {/* Context Card */}
        {sessionContext && mode !== "published" && (
          <section className="bg-white rounded-2xl p-4 border border-[#DCE4DC] shadow-sm">
            <h1 className="text-lg font-bold text-[#18332E]">Add questions from your phone</h1>
            <p className="text-xs text-[#66746D] mt-1">
              Adding to <strong>{sessionContext.profile_name}</strong>
              {sessionContext.exam_context ? ` • ${sessionContext.exam_context}` : ""}
            </p>
            <p className="text-xs text-[#11634F] mt-2 flex items-center gap-1 font-medium">
              <span>✓</span> Questions will automatically appear on your Assessment Device
            </p>
          </section>
        )}

        {/* Error Alert */}
        {errorBanner && (
          <div
            role="alert"
            className="bg-[#FFF0ED] border border-[#F3C5BA] rounded-xl p-3 text-sm text-[#9E342D] space-y-1"
          >
            <div className="font-semibold flex items-center gap-1.5">
              <span>⚠</span>
              <span>Notice</span>
            </div>
            <p>{errorBanner}</p>
          </div>
        )}

        {/* ------------------------------------------------------------------- */}
        {/* MODE: Select Input Method                                           */}
        {/* ------------------------------------------------------------------- */}
        {mode === "select_mode" && (
          <section className="space-y-3">
            <div className="bg-white rounded-2xl p-5 border border-[#DCE4DC] shadow-sm space-y-3">
              <h2 className="text-base font-bold text-[#18332E]">Choose How to Add</h2>

              {/* Upload PDF Option */}
              <label className="block w-full border-2 border-dashed border-[#11634F]/40 hover:border-[#11634F] bg-[#F9FBF8] rounded-xl p-5 text-center cursor-pointer transition">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="application/pdf,.pdf,application/json,.json"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) void handleFileUpload(f);
                  }}
                />
                <div className="w-11 h-11 bg-[#E8F1EC] text-[#11634F] rounded-full mx-auto flex items-center justify-center text-xl mb-2">
                  📄
                </div>
                <div className="font-semibold text-[#18332E] text-base">Upload PDF or Document</div>
                <div className="text-xs text-[#66746D] mt-1">
                  Upload lecture notes, assignment sheets, or mock tests (up to 20 MB)
                </div>
              </label>

              <div className="relative flex py-1 items-center">
                <div className="flex-grow border-t border-[#DCE4DC]"></div>
                <span className="flex-shrink mx-3 text-xs text-[#66746D] uppercase tracking-wider font-semibold">
                  or
                </span>
                <div className="flex-grow border-t border-[#DCE4DC]"></div>
              </div>

              {/* Manual Question Builder Option */}
              <button
                type="button"
                onClick={startManualBuilder}
                className="w-full min-h-[48px] bg-[#E7EEE5] hover:bg-[#DCE4DC] text-[#18332E] font-semibold rounded-xl p-3 flex items-center justify-center gap-2 text-sm transition"
              >
                <span>✍️</span> Type Questions Manually
              </button>
            </div>

            {/* Privacy notice */}
            <p className="text-xs text-center text-[#66746D] px-2">
              🔒 Your file is used solely to generate your private question set. It is never made public.
            </p>
          </section>
        )}

        {/* ------------------------------------------------------------------- */}
        {/* MODE: Uploading / Processing                                       */}
        {/* ------------------------------------------------------------------- */}
        {(mode === "pdf_uploading" || mode === "processing") && (
          <section className="bg-white rounded-2xl p-6 border border-[#DCE4DC] shadow-sm text-center space-y-4">
            <div className="w-12 h-12 border-4 border-[#11634F] border-t-transparent rounded-full animate-spin mx-auto" />
            <div>
              <h2 className="text-lg font-bold text-[#18332E]">
                {mode === "pdf_uploading" ? "Uploading Document..." : "Analyzing Questions..."}
              </h2>
              <p className="text-xs text-[#66746D] mt-1">{processingStatusText}</p>
            </div>
            {mode === "pdf_uploading" && (
              <div className="w-full bg-[#E7EEE5] rounded-full h-2.5 overflow-hidden">
                <div
                  className="bg-[#11634F] h-2.5 rounded-full transition-all duration-300"
                  style={{ width: `${uploadProgress}%` }}
                />
              </div>
            )}
          </section>
        )}

        {/* ------------------------------------------------------------------- */}
        {/* MODE: Review & Edit Questions                                      */}
        {/* ------------------------------------------------------------------- */}
        {mode === "review" && (
          <section className="space-y-4">
            {/* Summary Banner */}
            <div className="bg-[#E8F1EC] rounded-xl p-3 flex items-center justify-between text-sm">
              <span className="font-semibold text-[#11634F]">
                {questions.length} Question{questions.length === 1 ? "" : "s"} Ready for Review
              </span>
              <button
                type="button"
                onClick={addNewQuestion}
                className="text-xs bg-white text-[#11634F] border border-[#11634F] px-3 py-1.5 rounded-lg font-semibold min-h-[36px]"
              >
                + Add Question
              </button>
            </div>

            {/* Pack Metadata Form */}
            <fieldset className="bg-white rounded-2xl p-4 border border-[#DCE4DC] shadow-sm space-y-3">
              <legend className="text-sm font-bold text-[#18332E] px-1">Question Set Details</legend>

              <div>
                <label htmlFor="meta-title" className="block text-xs font-semibold text-[#66746D] mb-1">
                  Title
                </label>
                <input
                  id="meta-title"
                  type="text"
                  required
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  className="w-full bg-[#F5F7F2] border border-[#DCE4DC] rounded-xl px-3 py-2 text-sm text-[#18332E] focus:outline-none focus:border-[#11634F]"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label htmlFor="meta-subject" className="block text-xs font-semibold text-[#66746D] mb-1">
                    Subject
                  </label>
                  <input
                    id="meta-subject"
                    type="text"
                    value={subject}
                    onChange={(e) => setSubject(e.target.value)}
                    className="w-full bg-[#F5F7F2] border border-[#DCE4DC] rounded-xl px-3 py-2 text-sm text-[#18332E] focus:outline-none focus:border-[#11634F]"
                  />
                </div>
                <div>
                  <label htmlFor="meta-chapter" className="block text-xs font-semibold text-[#66746D] mb-1">
                    Chapter / Topic
                  </label>
                  <input
                    id="meta-chapter"
                    type="text"
                    value={chapter}
                    onChange={(e) => setChapter(e.target.value)}
                    className="w-full bg-[#F5F7F2] border border-[#DCE4DC] rounded-xl px-3 py-2 text-sm text-[#18332E] focus:outline-none focus:border-[#11634F]"
                  />
                </div>
              </div>

              {/* Add to Practice Checkbox */}
              <label className="flex items-center gap-2 pt-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={addToPractice}
                  onChange={(e) => setAddToPractice(e.target.checked)}
                  className="w-4 h-4 text-[#11634F] rounded border-[#DCE4DC] focus:ring-[#11634F]"
                />
                <span className="text-xs font-medium text-[#18332E]">
                  Also add to Practice on your Assessment Device
                </span>
              </label>
            </fieldset>

            {/* Questions List */}
            <div className="space-y-3">
              {questions.map((q, qIdx) => {
                const needsAnswer = !q.correct_key || !["A", "B", "C", "D"].includes(q.correct_key.toUpperCase());

                return (
                  <article
                    key={q.id || qIdx}
                    id={`question-card-${qIdx}`}
                    className={`bg-white rounded-2xl p-4 border ${
                      needsAnswer ? "border-[#E27D60] ring-1 ring-[#E27D60]" : "border-[#DCE4DC]"
                    } shadow-sm space-y-3`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-sm text-[#18332E]">Question {qIdx + 1}</span>
                      <div className="flex items-center gap-2">
                        {needsAnswer && (
                          <span className="bg-[#FFF0ED] text-[#D85A38] text-[11px] font-bold px-2 py-0.5 rounded-full">
                            Needs answer
                          </span>
                        )}
                        <button
                          type="button"
                          onClick={() => deleteQuestion(qIdx)}
                          className="text-xs text-[#9E342D] hover:underline p-1 min-h-[32px]"
                          aria-label={`Delete question ${qIdx + 1}`}
                        >
                          Delete
                        </button>
                      </div>
                    </div>

                    {/* Question Text */}
                    <div>
                      <label htmlFor={`q-text-${qIdx}`} className="sr-only">
                        Question {qIdx + 1} prompt
                      </label>
                      <textarea
                        id={`q-text-${qIdx}`}
                        rows={2}
                        required
                        value={q.question_text}
                        onChange={(e) => updateQuestionText(qIdx, e.target.value)}
                        placeholder="Enter question text..."
                        className="w-full bg-[#F5F7F2] border border-[#DCE4DC] rounded-xl p-2.5 text-sm text-[#18332E] focus:outline-none focus:border-[#11634F]"
                      />
                    </div>

                    {/* Options A, B, C, D */}
                    <fieldset className="space-y-2">
                      <legend className="text-xs font-semibold text-[#66746D]">
                        Options (select radio button for correct answer):
                      </legend>

                      {q.options.map((opt) => {
                        const isSelected = q.correct_key.toUpperCase() === opt.key;

                        return (
                          <div
                            key={opt.key}
                            className={`flex items-center gap-2 p-2 rounded-xl border transition ${
                              isSelected
                                ? "bg-[#E8F1EC] border-[#11634F]"
                                : "bg-[#FAFBF9] border-[#E5EBE3]"
                            }`}
                          >
                            <label className="flex items-center justify-center w-7 h-7 cursor-pointer">
                              <input
                                type="radio"
                                name={`correct-key-${qIdx}`}
                                checked={isSelected}
                                onChange={() => selectCorrectKey(qIdx, opt.key)}
                                className="w-4 h-4 text-[#11634F] focus:ring-[#11634F] cursor-pointer"
                              />
                              <span className="sr-only">Option {opt.key} is correct</span>
                            </label>
                            <span className="font-bold text-xs text-[#11634F] w-4">{opt.key}</span>
                            <input
                              type="text"
                              required
                              value={opt.text}
                              onChange={(e) => updateOptionText(qIdx, opt.key, e.target.value)}
                              placeholder={`Option ${opt.key} text`}
                              className="flex-1 bg-transparent text-sm text-[#18332E] focus:outline-none"
                            />
                          </div>
                        );
                      })}
                    </fieldset>

                    {/* Explanation */}
                    <div>
                      <label htmlFor={`q-exp-${qIdx}`} className="block text-xs font-medium text-[#66746D] mb-1">
                        Explanation (optional)
                      </label>
                      <input
                        id={`q-exp-${qIdx}`}
                        type="text"
                        value={q.explanation || ""}
                        onChange={(e) => updateExplanation(qIdx, e.target.value)}
                        placeholder="Why is this answer correct?"
                        className="w-full bg-[#F5F7F2] border border-[#DCE4DC] rounded-xl px-3 py-1.5 text-xs text-[#18332E] focus:outline-none focus:border-[#11634F]"
                      />
                    </div>
                  </article>
                );
              })}
            </div>

            {/* Bottom Actions */}
            <div className="pt-2 space-y-2 sticky bottom-4 z-10">
              <button
                type="button"
                onClick={handlePublish}
                className="w-full min-h-[48px] bg-[#11634F] hover:bg-[#0E5140] text-white font-bold text-base rounded-xl py-3 shadow-md flex items-center justify-center gap-2 transition"
              >
                <span>Publish {questions.length} Question{questions.length === 1 ? "" : "s"}</span>
              </button>
            </div>
          </section>
        )}

        {/* ------------------------------------------------------------------- */}
        {/* MODE: Publishing                                                   */}
        {/* ------------------------------------------------------------------- */}
        {mode === "publishing" && (
          <section className="bg-white rounded-2xl p-8 border border-[#DCE4DC] shadow-sm text-center space-y-4">
            <div className="w-12 h-12 border-4 border-[#11634F] border-t-transparent rounded-full animate-spin mx-auto" />
            <h2 className="text-lg font-bold text-[#18332E]">Publishing to your Library...</h2>
            <p className="text-xs text-[#66746D]">
              Validating pack structure and preparing delivery for your Assessment Device.
            </p>
          </section>
        )}

        {/* ------------------------------------------------------------------- */}
        {/* MODE: Published / Success                                          */}
        {/* ------------------------------------------------------------------- */}
        {mode === "published" && (
          <section className="bg-white rounded-2xl p-6 border border-[#DCE4DC] shadow-sm text-center space-y-4">
            <div className="w-16 h-16 bg-[#E8F1EC] text-[#11634F] rounded-full mx-auto flex items-center justify-center text-3xl">
              ✓
            </div>
            <div>
              <h2 className="text-xl font-bold text-[#18332E]">Questions Added!</h2>
              <p className="text-sm text-[#66746D] mt-1">
                {publishedPack?.title || "Your question set"} ({publishedPack?.question_count || questions.length} questions) is now in your Library.
              </p>
            </div>

            <div className="bg-[#F5F7F2] rounded-xl p-4 text-xs text-left space-y-2 border border-[#DCE4DC]">
              <div className="font-semibold text-[#18332E]">What happens next?</div>
              <p className="text-[#66746D]">
                • Your Raspberry Pi will automatically download and install this question set.
              </p>
              <p className="text-[#66746D]">
                • Once downloaded, the Pi will display <strong>Ready to practice</strong>.
              </p>
              <p className="text-[#66746D]">
                • If your Pi is currently offline, the questions will sync automatically as soon as it reconnects.
              </p>
            </div>

            <p className="text-xs text-[#66746D]">
              You can now safely close this browser tab.
            </p>
          </section>
        )}
      </div>
    </main>
  );
}
