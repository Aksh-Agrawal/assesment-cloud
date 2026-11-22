export type AnswerState = {
  question_id: string; selected_key: string | null; confidence: string | null;
  marked_review: boolean; response_time_ms: number;
};
export type Progress = { current_index: number; phase: "question" | "confidence" | "submit_confirm"; responses: AnswerState[] };
export type Practice = {
  rich_text?: boolean;
  attempt_id: string; study_profile_id: string; status: string; revision: number;
  set_id: string; version: number; title: string; subject: string; chapter: string;
  question_order: string[]; progress: Progress;
  questions: { id: string; question_text: string; options: { key: string; text: string }[]; has_media: boolean; figure_url?: string | null }[];
};
export type Result = {
  score: number; maximum_score: number | null; correct: number; wrong: number; skipped: number;
  accuracy: number; duration_ms: number; scoring: string; answered?: number;
  response_time_ms?: number; average_response_time_ms?: number | null;
  verified_recovery?: string[];
  confidence: Record<string, { total: number; correct: number; wrong: number }>;
};
export type HistoryAttempt = {
  rich_text?: boolean;
  content_origin?: string; study_profile_name?: string;
  assignment_title?: string; institute_name?: string; institute_assignment_id?: string | null; context?: "personal" | "institute";
  attempt_id: string; study_profile_id: string; source: "web" | "device"; title: string;
  set_id: string; version: number; completed_at: string; result: Result;
  review?: { question_id: string; question_text: string | null; figure_url?: string | null; solution_figure_url?: string | null; options: { key: string; text: string }[];
    selected_key: string | null; correct_key: string | null; confidence: string | null;
    is_correct: boolean | null; marked_review: boolean; explanation: string | null }[];
};
export function progressCounts(progress: Progress) {
  const answered = progress.responses.filter(a => a.selected_key !== null).length;
  return { answered, unanswered: progress.responses.length - answered,
    marked: progress.responses.filter(a => a.marked_review).length };
}
export function displayDuration(ms: number) {
  const seconds = Math.floor(ms / 1000);
  return Math.floor(seconds / 60) + "m " + seconds % 60 + "s";
}

// Read only from effects and interaction handlers, never to derive rendered state.
export function practiceClock() { return performance.now(); }
