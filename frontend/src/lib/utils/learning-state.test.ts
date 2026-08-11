import { describe, expect, it } from 'vitest'
import { normalizeLearningResponses, toggleMultipleChoice } from './learning-state'

describe('learning state compatibility boundary', () => {
  it('defaults missing and legacy answer shapes safely', () => {
    expect(normalizeLearningResponses(undefined, ['q1', 'q2'])).toEqual({ q1: null, q2: null })
    expect(normalizeLearningResponses({ q1: { response: 'A' }, stale: 'ignored' }, ['q1', 'q2']))
      .toEqual({ q1: 'A', q2: null })
  })

  it('adds and removes multiple choice values without duplicates', () => {
    expect(toggleMultipleChoice(undefined, 'A')).toEqual(['A'])
    expect(toggleMultipleChoice(['A'], 'B')).toEqual(['A', 'B'])
    expect(toggleMultipleChoice(['A', 'B'], 'A')).toEqual(['B'])
  })
})

