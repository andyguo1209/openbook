'use client'

import { useEffect, useMemo, useState } from 'react'
import { CheckCircle2, CircleAlert, Loader2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { useTranslation } from '@/lib/hooks/use-translation'
import {
  useLearningExam,
  useSaveLearningAnswer,
  useSubmitLearningExam,
} from '@/lib/hooks/use-learning'
import { normalizeLearningResponses, toggleMultipleChoice } from '@/lib/utils/learning-state'
import type { LearningQuestion } from '@/lib/types/api'

interface LearningExamPanelProps {
  notebookId: string
  examId: string
  onClose: () => void
}

export function LearningExamPanel({ notebookId, examId, onClose }: LearningExamPanelProps) {
  const { t } = useTranslation()
  const { data, isLoading, error } = useLearningExam(examId)
  const saveAnswer = useSaveLearningAnswer(examId)
  const submitExam = useSubmitLearningExam(notebookId, examId)
  const questionIds = useMemo(() => data?.questions.map(question => question.id) ?? [], [data?.questions])
  const [responses, setResponses] = useState<Record<string, unknown>>({})

  useEffect(() => {
    setResponses(normalizeLearningResponses(data?.answers, questionIds))
  }, [data?.answers, questionIds])

  const save = (questionId: string, response: unknown) => {
    setResponses(previous => ({ ...previous, [questionId]: response }))
    if (data?.exam.status !== 'submitted') {
      saveAnswer.mutate({ questionId, response })
    }
  }

  if (isLoading) {
    return <div className="flex min-h-64 items-center justify-center"><Loader2 className="size-6 animate-spin" /></div>
  }
  if (error || !data) {
    return <p className="rounded-xl border border-destructive/30 bg-destructive/5 p-4 text-sm text-destructive">{t('learning.loadFailed')}</p>
  }

  const submitted = data.exam.status === 'submitted'
  return (
    <section className="space-y-5">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Button variant="ghost" size="sm" onClick={onClose} className="mb-2 px-0">← {t('common.back')}</Button>
          <h2 className="text-xl font-semibold">{data.exam.title}</h2>
          <p className="text-sm text-muted-foreground">
            {data.questions.length} {t('learning.questions')} · {data.exam.total_points} {t('learning.points')}
          </p>
        </div>
        {submitted && (
          <div className="rounded-xl bg-primary/10 px-4 py-3 text-right">
            <p className="text-xs text-muted-foreground">{t('learning.score')}</p>
            <p className="text-2xl font-semibold text-primary">{data.exam.score ?? 0}/{data.exam.total_points}</p>
          </div>
        )}
      </header>

      <div className="space-y-4">
        {data.questions.map((question, index) => (
          <QuestionCard
            key={question.id}
            question={question}
            index={index}
            response={responses[question.id]}
            submitted={submitted}
            result={data.answers[question.id]}
            onChange={value => save(question.id, value)}
          />
        ))}
      </div>

      {!submitted && (
        <div className="sticky bottom-4 flex justify-end rounded-2xl border bg-background/95 p-3 shadow-lg backdrop-blur">
          <Button onClick={() => submitExam.mutate()} disabled={submitExam.isPending}>
            {submitExam.isPending && <Loader2 className="mr-2 size-4 animate-spin" />}
            {submitExam.isPending ? t('learning.grading') : t('learning.submitExam')}
          </Button>
        </div>
      )}
    </section>
  )
}

function QuestionCard({
  question,
  index,
  response,
  submitted,
  result,
  onChange,
}: {
  question: LearningQuestion
  index: number
  response: unknown
  submitted: boolean
  result?: { is_correct: boolean | null; score: number | null; feedback: string | null }
  onChange: (value: unknown) => void
}) {
  const { t } = useTranslation()
  return (
    <article className="rounded-2xl border border-border/70 bg-card p-5 shadow-soft">
      <div className="mb-3 flex items-center justify-between gap-3 text-xs text-muted-foreground">
        <span>{t('learning.question')} {index + 1} · {question.topic}</span>
        <span>{question.points} {t('learning.points')}</span>
      </div>
      <h3 className="mb-4 font-medium leading-7">{question.prompt}</h3>
      <QuestionInput question={question} response={response} disabled={submitted} onChange={onChange} />
      {submitted && result && (
        <div className={`mt-4 flex gap-2 rounded-xl p-3 text-sm ${result.is_correct ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300' : 'bg-amber-500/10 text-amber-800 dark:text-amber-300'}`}>
          {result.is_correct ? <CheckCircle2 className="mt-0.5 size-4 shrink-0" /> : <CircleAlert className="mt-0.5 size-4 shrink-0" />}
          <div>
            <p>{result.feedback}</p>
            {question.explanation && <p className="mt-2 text-foreground/80">{question.explanation}</p>}
          </div>
        </div>
      )}
    </article>
  )
}

function QuestionInput({ question, response, disabled, onChange }: {
  question: LearningQuestion
  response: unknown
  disabled: boolean
  onChange: (value: unknown) => void
}) {
  if (question.type === 'single_choice') {
    return <div className="space-y-2">{question.options.map(option => (
      <label key={option} className="flex cursor-pointer items-center gap-3 rounded-xl border p-3 hover:bg-muted/50">
        <input type="radio" name={question.id} checked={response === option} disabled={disabled} onChange={() => onChange(option)} />
        <span>{option}</span>
      </label>
    ))}</div>
  }
  if (question.type === 'multiple_choice') {
    const selected = Array.isArray(response) ? response.filter((value): value is string => typeof value === 'string') : []
    return <div className="space-y-2">{question.options.map(option => (
      <label key={option} className="flex cursor-pointer items-center gap-3 rounded-xl border p-3 hover:bg-muted/50">
        <input type="checkbox" checked={selected.includes(option)} disabled={disabled} onChange={() => onChange(toggleMultipleChoice(selected, option))} />
        <span>{option}</span>
      </label>
    ))}</div>
  }
  if (question.type === 'true_false') {
    return <div className="flex gap-2">
      <Button type="button" variant={response === true ? 'default' : 'outline'} disabled={disabled} onClick={() => onChange(true)}>✓</Button>
      <Button type="button" variant={response === false ? 'default' : 'outline'} disabled={disabled} onClick={() => onChange(false)}>✕</Button>
    </div>
  }
  return (
    <textarea
      className="min-h-28 w-full rounded-xl border bg-background p-3 text-sm outline-none focus:ring-2 focus:ring-primary/30"
      value={typeof response === 'string' ? response : ''}
      disabled={disabled}
      onChange={event => onChange(event.target.value)}
    />
  )
}
