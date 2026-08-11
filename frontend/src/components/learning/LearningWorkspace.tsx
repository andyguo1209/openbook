'use client'

import { useState } from 'react'
import { BookOpen, BrainCircuit, FileCheck2, FileText, Loader2, RefreshCw, Target } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { LearningExamPanel } from './LearningExamPanel'
import { useTranslation } from '@/lib/hooks/use-translation'
import {
  useGenerateLearningExam,
  useGenerateLearningMap,
  useGenerateLearningReflection,
  useGenerateLearningTopics,
  useLearningOverview,
  useUpdateLearningTopic,
} from '@/lib/hooks/use-learning'
import type { LearningStep, LearningTopicStatus } from '@/lib/types/api'

interface LearningWorkspaceProps {
  notebookId: string
  sourceCount: number
  onOpenResearch: () => void
}

export function LearningWorkspace({ notebookId, sourceCount, onOpenResearch }: LearningWorkspaceProps) {
  const { t } = useTranslation()
  const { data, isLoading, error, refetch } = useLearningOverview(notebookId)
  const generateTopics = useGenerateLearningTopics(notebookId)
  const generateMap = useGenerateLearningMap(notebookId)
  const generateExam = useGenerateLearningExam(notebookId)
  const generateReflection = useGenerateLearningReflection(notebookId)
  const updateTopic = useUpdateLearningTopic(notebookId)
  const [step, setStep] = useState<LearningStep>('sources')
  const [selectedExamId, setSelectedExamId] = useState<string | null>(null)

  if (selectedExamId) {
    return <LearningExamPanel notebookId={notebookId} examId={selectedExamId} onClose={() => setSelectedExamId(null)} />
  }
  if (isLoading) return <div className="flex min-h-64 items-center justify-center"><Loader2 className="size-6 animate-spin" /></div>
  if (error || !data) return (
    <div className="rounded-2xl border border-destructive/30 bg-destructive/5 p-5">
      <p className="text-sm text-destructive">{t('learning.loadFailed')}</p>
      <Button variant="outline" size="sm" onClick={() => refetch()} className="mt-3"><RefreshCw className="mr-2 size-4" />{t('common.retry')}</Button>
    </div>
  )

  const hasSources = sourceCount > 0
  const busy = generateTopics.isPending || generateMap.isPending || generateExam.isPending || generateReflection.isPending
  return (
    <section className="mx-auto w-full max-w-6xl pb-8">
      <header className="mb-5 flex flex-wrap items-start justify-between gap-4 rounded-2xl border border-border/70 bg-card p-5 shadow-soft">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.18em] text-primary">{t('learning.kicker')}</p>
          <h2 className="mt-1 text-2xl font-semibold">{t('learning.title')}</h2>
          <p className="mt-1 max-w-2xl text-sm text-muted-foreground">{t('learning.description')}</p>
        </div>
        <Button variant="outline" onClick={onOpenResearch}><BrainCircuit className="mr-2 size-4" />{t('learning.researchMode')}</Button>
      </header>

      <Tabs value={step} onValueChange={value => setStep(value as LearningStep)}>
        <TabsList className="mb-5 grid h-auto w-full grid-cols-4 rounded-xl p-1">
          <TabsTrigger value="sources" className="gap-2 py-2.5"><FileText className="size-4" />{t('learning.sources')}</TabsTrigger>
          <TabsTrigger value="learn" className="gap-2 py-2.5"><BookOpen className="size-4" />{t('learning.learn')}</TabsTrigger>
          <TabsTrigger value="assess" className="gap-2 py-2.5"><FileCheck2 className="size-4" />{t('learning.assess')}</TabsTrigger>
          <TabsTrigger value="reinforce" className="gap-2 py-2.5"><Target className="size-4" />{t('learning.reinforce')}</TabsTrigger>
        </TabsList>

        <TabsContent value="sources">
          <EmptyOrCard icon={<FileText className="size-6" />} title={t('learning.sourceReadyTitle')} description={t('learning.sourceReadyDesc', { count: sourceCount })}>
            <Button onClick={onOpenResearch}>{t('learning.manageSources')}</Button>
          </EmptyOrCard>
        </TabsContent>

        <TabsContent value="learn" className="space-y-4">
          {!data.topics.length ? (
            <EmptyOrCard icon={<BookOpen className="size-6" />} title={t('learning.noTopics')} description={t('learning.noTopicsDesc')}>
              <Button disabled={!hasSources || busy} onClick={() => generateTopics.mutate()}>{generateTopics.isPending && <Loader2 className="mr-2 size-4 animate-spin" />}{t('learning.generateTopics')}</Button>
            </EmptyOrCard>
          ) : (
            <>
              <div className="grid gap-4 lg:grid-cols-[1.35fr_.65fr]">
                <div className="rounded-2xl border bg-card p-5 shadow-soft">
                  <div className="mb-4 flex items-center justify-between"><h3 className="font-semibold">{t('learning.topicPath')}</h3><span className="text-xs text-muted-foreground">{data.topics.length}</span></div>
                  <div className="space-y-3">{data.topics.map(topic => (
                    <button key={topic.id} type="button" onClick={() => updateTopic.mutate({ topicId: topic.id, status: nextStatus(topic.status) })} className="w-full rounded-xl border p-4 text-left transition hover:border-primary/40 hover:bg-muted/30">
                      <div className="flex items-center justify-between gap-3"><strong className="text-sm">{topic.position + 1}. {topic.title}</strong><span className="rounded-full bg-primary/10 px-2 py-1 text-[11px] text-primary">{translateTopicStatus(t, topic.status)}</span></div>
                      <p className="mt-2 text-sm text-muted-foreground">{topic.summary}</p>
                    </button>
                  ))}</div>
                </div>
                <div className="rounded-2xl border bg-card p-5 shadow-soft">
                  <h3 className="font-semibold">{t('learning.strategies')}</h3>
                  {data.learning_map ? <ol className="mt-3 space-y-3 text-sm text-muted-foreground">{data.learning_map.strategies.map((strategy, index) => <li key={strategy} className="flex gap-2"><span className="font-semibold text-primary">{index + 1}</span><span>{strategy}</span></li>)}</ol> : <p className="mt-3 text-sm text-muted-foreground">{t('learning.noMap')}</p>}
                  <Button variant="outline" className="mt-4 w-full" disabled={busy} onClick={() => generateMap.mutate()}>{generateMap.isPending && <Loader2 className="mr-2 size-4 animate-spin" />}{data.learning_map ? t('learning.refreshMap') : t('learning.generateMap')}</Button>
                </div>
              </div>
              {data.learning_map && <div className="rounded-2xl border bg-card p-5 shadow-soft"><h3 className="mb-4 font-semibold">{t('learning.conceptMap')}</h3><p className="mb-4 text-sm text-muted-foreground">{data.learning_map.summary}</p><div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{data.learning_map.nodes.map(node => <article key={node.id} className="rounded-xl border p-3"><span className="text-[10px] uppercase text-primary">L{node.level}</span><h4 className="mt-1 text-sm font-semibold">{node.title}</h4><p className="mt-1 text-xs text-muted-foreground">{node.summary}</p></article>)}</div></div>}
            </>
          )}
        </TabsContent>

        <TabsContent value="assess" className="space-y-4">
          <div className="flex justify-end"><Button disabled={!data.topics.length || busy} onClick={() => generateExam.mutate({ mode: 'quick', count: 10, duration_minutes: 20, difficulty: 'medium' })}>{generateExam.isPending && <Loader2 className="mr-2 size-4 animate-spin" />}{t('learning.generateExam')}</Button></div>
          {!data.exams.length ? <EmptyOrCard icon={<FileCheck2 className="size-6" />} title={t('learning.noExams')} description={t('learning.noExamsDesc')} /> : <div className="grid gap-3 sm:grid-cols-2">{data.exams.map(exam => <button type="button" key={exam.id} onClick={() => setSelectedExamId(exam.id)} className="rounded-2xl border bg-card p-5 text-left shadow-soft transition hover:-translate-y-0.5 hover:border-primary/40"><div className="flex items-start justify-between gap-3"><h3 className="font-semibold">{exam.title}</h3><span className="rounded-full bg-muted px-2 py-1 text-[11px]">{translateExamStatus(t, exam.status)}</span></div><p className="mt-3 text-sm text-muted-foreground">{exam.status === 'submitted' ? `${exam.score ?? 0}/${exam.total_points}` : `${exam.total_points} ${t('learning.points')}`}</p></button>)}</div>}
        </TabsContent>

        <TabsContent value="reinforce" className="space-y-4">
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="rounded-2xl border bg-card p-5 shadow-soft"><h3 className="font-semibold">{t('learning.mistakes')}</h3>{!data.mistakes.length ? <p className="mt-3 text-sm text-muted-foreground">{t('learning.noMistakes')}</p> : <div className="mt-3 space-y-3">{data.mistakes.map(mistake => <article key={mistake.id} className="rounded-xl border p-4"><div className="flex items-center justify-between"><strong className="text-sm">{mistake.topic_title}</strong><span className="text-xs text-muted-foreground">{mistake.reinforcement_attempts}/3</span></div><p className="mt-2 text-sm">{mistake.prompt}</p><p className="mt-2 text-xs text-muted-foreground">{mistake.analysis}</p></article>)}</div>}</div>
            <div className="rounded-2xl border bg-card p-5 shadow-soft"><div className="flex items-center justify-between gap-3"><h3 className="font-semibold">{t('learning.reflection')}</h3><Button size="sm" variant="outline" disabled={!data.exams.some(exam => exam.status === 'submitted') || busy} onClick={() => generateReflection.mutate()}>{generateReflection.isPending && <Loader2 className="mr-2 size-4 animate-spin" />}{data.reflection ? t('learning.refresh') : t('learning.generate')}</Button></div>{data.reflection ? <div className="mt-4 space-y-4"><div><h4 className="text-xs font-semibold uppercase text-primary">{t('learning.patterns')}</h4>{data.reflection.patterns.map(pattern => <p key={pattern.title} className="mt-2 text-sm"><strong>{pattern.title}</strong> — <span className="text-muted-foreground">{pattern.detail}</span></p>)}</div><div><h4 className="text-xs font-semibold uppercase text-primary">{t('learning.actionPlan')}</h4><ol className="mt-2 space-y-2">{data.reflection.action_plan.map((action, index) => <li key={action.step} className="text-sm"><strong>{index + 1}. {action.step}</strong><p className="text-xs text-muted-foreground">{action.timing} · {action.success_metric}</p></li>)}</ol></div></div> : <p className="mt-3 text-sm text-muted-foreground">{t('learning.noReflection')}</p>}</div>
          </div>
        </TabsContent>
      </Tabs>
    </section>
  )
}

function EmptyOrCard({ icon, title, description, children }: { icon: React.ReactNode; title: string; description: string; children?: React.ReactNode }) {
  return <div className="flex min-h-64 flex-col items-center justify-center rounded-2xl border border-dashed bg-card/60 p-8 text-center"><span className="mb-4 flex size-12 items-center justify-center rounded-xl bg-primary/10 text-primary">{icon}</span><h3 className="font-semibold">{title}</h3><p className="mt-2 max-w-lg text-sm text-muted-foreground">{description}</p>{children && <div className="mt-5">{children}</div>}</div>
}

function nextStatus(status: LearningTopicStatus): LearningTopicStatus {
  const statuses: LearningTopicStatus[] = ['not_started', 'learning', 'needs_review', 'mastered']
  return statuses[(statuses.indexOf(status) + 1) % statuses.length]
}

function translateTopicStatus(t: (key: string) => string, status: LearningTopicStatus) {
  const labels: Record<LearningTopicStatus, string> = {
    not_started: t('learning.status.not_started'),
    learning: t('learning.status.learning'),
    needs_review: t('learning.status.needs_review'),
    mastered: t('learning.status.mastered'),
  }
  return labels[status]
}

function translateExamStatus(t: (key: string) => string, status: 'draft' | 'in_progress' | 'submitted') {
  const labels = {
    draft: t('learning.examStatus.draft'),
    in_progress: t('learning.examStatus.in_progress'),
    submitted: t('learning.examStatus.submitted'),
  }
  return labels[status]
}
