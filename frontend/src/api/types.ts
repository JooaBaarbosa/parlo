export type Level = "beginner" | "intermediate" | "advanced"

export const LEVEL_LABELS: Record<Level, string> = {
  beginner: "Iniciante",
  intermediate: "Intermediário",
  advanced: "Avançado",
}

export type ScenarioType = "practice" | "interview"
export type SessionKind = "conversation" | "writing"
export type ItemKind = "sentence" | "task"
export type AttemptStatus = "pending" | "ok" | "failed"
export type Genre = "email" | "message" | "answer" | "paragraph"
export type WordStatus = "used_correctly" | "used_incorrectly" | "not_used"
export type CorrectionKind = "grammar" | "vocab" | "naturalness"

export interface Me {
  kind: "owner" | "visitor"
}

export interface Scenario {
  id: string
  title: string
  description: string
  type: ScenarioType
  levels: Level[]
}

export interface ScenarioRef {
  id: string
  title: string
  type: ScenarioType
}

export interface TargetWord {
  id: number
  word: string
  ipa: string
  definition: string
}

export interface SessionOut {
  id: string
  kind: SessionKind
  scenario: ScenarioRef
  level: Level
  status: string
  target_words: TargetWord[]
  turn_limit: number
}

export interface Message {
  id: number
  role: string
  content: string
}

export interface Correction {
  original: string
  suggestion: string
  kind: CorrectionKind
  explanation: string
}

export interface WordUsage {
  word_id: number
  status: WordStatus
}

export interface AnalysisOut {
  message_id: number
  status: string
  corrections: Correction[]
  word_usage: WordUsage[]
}

export interface WritingWordUsage {
  word: string
  status: WordStatus
}

export interface WritingFeedback {
  verdict: "correct" | "needs_work"
  corrections: Correction[]
  word_usage: WritingWordUsage[]
  improved_version: string
  comment: string
}

export interface Attempt {
  attempt: number
  text: string
  status: AttemptStatus
  feedback: WritingFeedback | null
}

export interface WritingWord extends TargetWord {
  example: string
}

export interface WritingItem {
  position: number
  kind: ItemKind
  word: WritingWord | null
  attempts: Attempt[]
}

export interface WritingTask {
  genre: Genre
  instruction: string
  min_words: number
  max_words: number
}

export interface SessionDetail extends SessionOut {
  messages: Message[]
  analyses: AnalysisOut[]
  items: WritingItem[]
  writing_task: WritingTask | null
}

export interface SessionSummary {
  id: string
  kind: SessionKind
  scenario_title: string
  level: Level
  status: string
  created_at: string
}

export interface ScoreboardEntry {
  word_id: number
  word: string
  ipa: string
  definition: string
  example: string
  status: WordStatus
}

export interface InterviewAssessment {
  clarity: string
  structure: string
  vocabulary: string
}

export interface ReportFeedback {
  improvements: string[]
  interview: InterviewAssessment | null
}

export interface Report {
  kind: "conversation"
  session_id: string
  scenario: string
  scoreboard: ScoreboardEntry[]
  corrections_by_kind: Record<string, Correction[]>
  feedback: ReportFeedback | null
  unavailable_turns: number
}

export interface WritingTaskResult {
  instruction: string
  attempts: Attempt[]
}

export interface WritingReport {
  kind: "writing"
  session_id: string
  scenario: string
  scoreboard: ScoreboardEntry[]
  corrections_by_kind: Record<string, Correction[]>
  task: WritingTaskResult
  items_without_feedback: number
}

export type AnyReport = Report | WritingReport

export type TurnEvent =
  | { type: "tutor_delta"; text: string }
  | { type: "tutor_done"; message_id: number }
  | ({ type: "analysis" } & AnalysisOut)
  | { type: "error"; code: string }
  | { type: "session_finished" }

export interface Book {
  id: string
  title: string
  author: string
  level: Level
  gutenberg_id: number
  pages: number
}

export interface GlossWord {
  ipa: string
  level: Level
  definition: string
}

export interface Gloss {
  lemma: string
  pos: string
  meaning_pt: string
  word: GlossWord | null
}

export interface ReadingPage {
  book: Book
  page: number
  total_pages: number
  section_title: string
  paragraphs: string[]
  glossary: Record<string, Gloss>
  source_url: string
}
