import type { LearningAnswerState } from '@/lib/types/api'

export function normalizeLearningResponses(
  answers: unknown,
  questionIds: string[]
): Record<string, unknown> {
  const source = answers && typeof answers === 'object' ? answers as Record<string, unknown> : {}
  return Object.fromEntries(questionIds.map(questionId => {
    const entry = source[questionId]
    const response = entry && typeof entry === 'object' && 'response' in entry
      ? (entry as LearningAnswerState).response
      : null
    return [questionId, response]
  }))
}

export function toggleMultipleChoice(current: unknown, option: string): string[] {
  const values = Array.isArray(current) ? current.filter(value => typeof value === 'string') : []
  return values.includes(option)
    ? values.filter(value => value !== option)
    : [...values, option]
}

