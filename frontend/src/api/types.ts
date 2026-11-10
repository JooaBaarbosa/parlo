export type Level = "beginner" | "intermediate" | "advanced"

export const LEVEL_LABELS: Record<Level, string> = {
  beginner: "Iniciante",
  intermediate: "Intermediário",
  advanced: "Avançado",
}

export type ScenarioType = "practice" | "interview"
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

export interface SessionDetail extends SessionOut {
  messages: Message[]
  analyses: AnalysisOut[]
}

export interface SessionSummary {
  id: string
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
  session_id: string
  scenario: string
  scoreboard: ScoreboardEntry[]
  corrections_by_kind: Record<string, Correction[]>
  feedback: ReportFeedback | null
  unavailable_turns: number
}

export type TurnEvent =
  | { type: "tutor_delta"; text: string }
  | { type: "tutor_done"; message_id: number }
  | ({ type: "analysis" } & AnalysisOut)
  | { type: "error"; code: string }
  | { type: "session_finished" }
