'use client'

import { useState, useEffect } from 'react'
import { useParams } from 'next/navigation'
import { AppShell } from '@/components/layout/AppShell'
import { NotebookHeader } from '../components/NotebookHeader'
import { SourcesColumn } from '../components/SourcesColumn'
import { NotesColumn } from '../components/NotesColumn'
import { ChatColumn } from '../components/ChatColumn'
import { LearningWorkspace } from '@/components/learning/LearningWorkspace'
import { useNotebook } from '@/lib/hooks/use-notebooks'
import { useNotebookSources } from '@/lib/hooks/use-sources'
import { useNotes } from '@/lib/hooks/use-notes'
import { LoadingSpinner } from '@/components/common/LoadingSpinner'
import { useIsDesktop } from '@/lib/hooks/use-media-query'
import { useTranslation } from '@/lib/hooks/use-translation'
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog'
import { FileText, StickyNote, MessageSquare, ArrowUpRight, BookOpen, BrainCircuit } from 'lucide-react'
import {
  applyBulkSourceContext,
  applyBulkNoteContext,
  computeSourceSelections,
  computeNoteSelections,
  type SourceContextDefault,
  type SourceBulkAction,
  type NoteContextDefault,
} from '@/lib/utils/source-context'

// Re-exported from the shared types module for backward compatibility; several
// components historically import these from this route file.
import type { ContextMode, ContextSelections, NoteContextMode } from '@/lib/types/notebook-context'
export type { ContextMode, ContextSelections, NoteContextMode }

export default function NotebookPage() {
  const { t } = useTranslation()
  const params = useParams()

  // Ensure the notebook ID is properly decoded from URL
  const notebookId = params?.id ? decodeURIComponent(params.id as string) : ''

  const { data: notebook, isLoading: notebookLoading } = useNotebook(notebookId)
  const {
    sources,
    isLoading: sourcesLoading,
    refetch: refetchSources,
    hasNextPage,
    isFetchingNextPage,
    fetchNextPage,
  } = useNotebookSources(notebookId)
  const { data: notes, isLoading: notesLoading } = useNotes(notebookId)

  // Detect desktop to avoid double-mounting ChatColumn
  const isDesktop = useIsDesktop()

  // Mobile tab state (Sources, Notes, or Chat)
  const [mobileActiveTab, setMobileActiveTab] = useState<'sources' | 'notes' | 'chat'>('chat')
  const [contextPanel, setContextPanel] = useState<'sources' | 'notes' | null>(null)
  const [workspaceMode, setWorkspaceMode] = useState<'research' | 'learning'>('research')

  // Context selection state
  const [contextSelections, setContextSelections] = useState<ContextSelections>({
    sources: {},
    notes: {}
  })

  // The default context mode applied to sources as they load. A bulk
  // include/exclude updates this so sources loaded later via pagination follow
  // the same intent instead of reverting to "included" (#223/#915).
  const [sourceContextDefault, setSourceContextDefault] = useState<SourceContextDefault>('include')

  // Same idea for notes loaded later (notes are binary: included/off).
  const [noteContextDefault, setNoteContextDefault] = useState<NoteContextDefault>('include')

  // Initialize and update selections when sources load or change
  useEffect(() => {
    if (sources && sources.length > 0) {
      setContextSelections(prev => ({
        ...prev,
        sources: computeSourceSelections(prev.sources, sources, sourceContextDefault),
      }))
    }
  }, [sources, sourceContextDefault])

  useEffect(() => {
    if (notes && notes.length > 0) {
      setContextSelections(prev => ({
        ...prev,
        notes: computeNoteSelections(prev.notes, notes, noteContextDefault),
      }))
    }
  }, [notes, noteContextDefault])

  const handleSourceContextModeChange = (sourceId: string, mode: ContextMode) => {
    setContextSelections(prev => ({
      ...prev,
      sources: {
        ...prev.sources,
        [sourceId]: mode
      }
    }))
  }

  const handleNoteContextModeChange = (noteId: string, mode: NoteContextMode) => {
    setContextSelections(prev => ({
      ...prev,
      notes: {
        ...prev.notes,
        [noteId]: mode
      }
    }))
  }

  // Bulk-apply a context action (insights-only / full / exclude) to every
  // source at once (#223). Also records the action as the default for sources
  // loaded later (#915).
  const handleBulkSourceContext = (action: SourceBulkAction) => {
    setSourceContextDefault(action)
    setContextSelections(prev => ({
      ...prev,
      sources: applyBulkSourceContext(prev.sources, sources ?? [], action),
    }))
  }

  // Bulk include/exclude every note from the chat context at once (#223).
  const handleBulkNoteContext = (action: NoteContextDefault) => {
    setNoteContextDefault(action)
    setContextSelections(prev => ({
      ...prev,
      notes: applyBulkNoteContext(prev.notes, notes ?? [], action),
    }))
  }

  if (notebookLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <LoadingSpinner size="lg" />
      </div>
    )
  }

  if (!notebook) {
    return (
      <AppShell>
        <div className="p-6">
          <h1 className="text-2xl font-bold mb-4">{t('notebooks.notFound')}</h1>
          <p className="text-muted-foreground">{t('notebooks.notFoundDesc')}</p>
        </div>
      </AppShell>
    )
  }

  return (
    <AppShell>
      <div className="notebook-workspace flex min-h-0 flex-1 flex-col">
        <div className="flex-shrink-0 px-7 pt-6 lg:px-10 lg:pt-7">
          <NotebookHeader notebook={notebook} />
          <div className="mt-4 inline-flex rounded-xl border border-border/70 bg-muted/50 p-1">
            <Button
              type="button"
              size="sm"
              variant={workspaceMode === 'research' ? 'default' : 'ghost'}
              onClick={() => setWorkspaceMode('research')}
              className="gap-2 rounded-lg"
            >
              <BrainCircuit className="size-4" />
              {t('learning.modeResearch')}
            </Button>
            <Button
              type="button"
              size="sm"
              variant={workspaceMode === 'learning' ? 'default' : 'ghost'}
              onClick={() => {
                setContextPanel(null)
                setWorkspaceMode('learning')
              }}
              className="gap-2 rounded-lg"
            >
              <BookOpen className="size-4" />
              {t('learning.modeLearning')}
            </Button>
          </div>
        </div>

        {workspaceMode === 'learning' ? (
          <div className="min-h-0 flex-1 overflow-y-auto px-7 pb-6 pt-5 lg:px-10">
            <LearningWorkspace
              notebookId={notebookId}
              sourceCount={notebook.source_count ?? sources.length}
              onOpenResearch={() => setWorkspaceMode('research')}
            />
          </div>
        ) : (
          <div className="flex min-h-0 flex-1 flex-col overflow-x-auto px-7 pb-6 pt-5 lg:px-10">
          {/* Mobile: Tabbed interface - only render on mobile to avoid double-mounting */}
          {!isDesktop && (
            <>
              <div className="lg:hidden mb-4">
                <Tabs value={mobileActiveTab} onValueChange={(value) => setMobileActiveTab(value as 'sources' | 'notes' | 'chat')}>
                  <TabsList className="grid w-full grid-cols-3">
                    <TabsTrigger value="sources" className="gap-2">
                      <FileText className="h-4 w-4" />
                      {t('navigation.sources')}
                    </TabsTrigger>
                    <TabsTrigger value="notes" className="gap-2">
                      <StickyNote className="h-4 w-4" />
                      {t('common.notes')}
                    </TabsTrigger>
                    <TabsTrigger value="chat" className="gap-2">
                      <MessageSquare className="h-4 w-4" />
                      {t('common.chat')}
                    </TabsTrigger>
                  </TabsList>
                </Tabs>
              </div>

              {/* Mobile: Show only active tab */}
              <div className="flex-1 overflow-hidden lg:hidden">
                {mobileActiveTab === 'sources' && (
                  <SourcesColumn
                    sources={sources}
                    isLoading={sourcesLoading}
                    notebookId={notebookId}
                    notebookName={notebook?.name}
                    onRefresh={refetchSources}
                    contextSelections={contextSelections.sources}
                    onContextModeChange={handleSourceContextModeChange}
                    onBulkContextModeChange={handleBulkSourceContext}
                    hasNextPage={hasNextPage}
                    isFetchingNextPage={isFetchingNextPage}
                    fetchNextPage={fetchNextPage}
                  />
                )}
                {mobileActiveTab === 'notes' && (
                  <NotesColumn
                    notes={notes}
                    isLoading={notesLoading}
                    notebookId={notebookId}
                    contextSelections={contextSelections.notes}
                    onContextModeChange={handleNoteContextModeChange}
                    onBulkContextModeChange={handleBulkNoteContext}
                  />
                )}
                {mobileActiveTab === 'chat' && (
                  <ChatColumn
                    notebookId={notebookId}
                    contextSelections={contextSelections}
                    sources={sources}
                    sourcesLoading={sourcesLoading}
                  />
                )}
              </div>
            </>
          )}

          {/* Desktop: one calm studio canvas; context opens only when requested. */}
          <div className="hidden min-h-0 flex-1 flex-col lg:flex">
            <div className="min-h-0 flex-1">
              <ChatColumn
                notebookId={notebookId}
                contextSelections={contextSelections}
                sources={sources}
                sourcesLoading={sourcesLoading}
                layout="studio"
                composerActions={(
                  <>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setContextPanel('sources')}
                      className="gap-1.5 text-xs text-muted-foreground"
                    >
                      <FileText className="size-3.5" />
                      {t('navigation.sources')}
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setContextPanel('notes')}
                      className="gap-1.5 text-xs text-muted-foreground"
                    >
                      <StickyNote className="size-3.5" />
                      {t('common.notes')}
                    </Button>
                  </>
                )}
                emptyActions={(
                  <div className="mt-8 grid w-full grid-cols-2 gap-3">
                    <Button
                      type="button"
                      variant="outline"
                      onClick={() => setContextPanel('sources')}
                      className="group h-auto justify-start rounded-xl border-border/80 bg-card/80 px-4 py-3.5 text-left shadow-soft hover:-translate-y-px hover:border-clay/35 hover:bg-card hover:shadow-lift"
                    >
                      <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-clay-tint text-clay-deep">
                        <FileText className="size-4" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block text-sm font-semibold">{t('navigation.sources')}</span>
                        <span className="block text-xs font-normal text-muted-foreground">{sources?.length ?? 0}</span>
                      </span>
                      <ArrowUpRight className="size-4 text-muted-foreground transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      onClick={() => setContextPanel('notes')}
                      className="group h-auto justify-start rounded-xl border-border/80 bg-card/80 px-4 py-3.5 text-left shadow-soft hover:-translate-y-px hover:border-clay/35 hover:bg-card hover:shadow-lift"
                    >
                      <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
                        <StickyNote className="size-4" />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block text-sm font-semibold">{t('common.notes')}</span>
                        <span className="block text-xs font-normal text-muted-foreground">{notes?.length ?? 0}</span>
                      </span>
                      <ArrowUpRight className="size-4 text-muted-foreground transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />
                    </Button>
                  </div>
                )}
              />
            </div>
          </div>
          </div>
        )}
      </div>

      <Dialog open={workspaceMode === 'research' && contextPanel !== null} onOpenChange={(open) => !open && setContextPanel(null)}>
        <DialogContent className="left-auto right-4 top-4 h-[calc(100vh-2rem)] w-[min(460px,calc(100vw-2rem))] max-w-[460px] translate-x-0 translate-y-0 gap-0 rounded-2xl border-border/70 bg-background/95 p-3 shadow-overlay backdrop-blur-xl sm:max-w-[460px]">
          <DialogTitle className="sr-only">
            {contextPanel === 'sources' ? t('navigation.sources') : t('common.notes')}
          </DialogTitle>
          <div className="min-h-0 overflow-hidden pt-8">
            {contextPanel === 'sources' && (
              <SourcesColumn
                sources={sources}
                isLoading={sourcesLoading}
                notebookId={notebookId}
                notebookName={notebook?.name}
                onRefresh={refetchSources}
                contextSelections={contextSelections.sources}
                onContextModeChange={handleSourceContextModeChange}
                onBulkContextModeChange={handleBulkSourceContext}
                hasNextPage={hasNextPage}
                isFetchingNextPage={isFetchingNextPage}
                fetchNextPage={fetchNextPage}
                allowCollapse={false}
              />
            )}
            {contextPanel === 'notes' && (
              <NotesColumn
                notes={notes}
                isLoading={notesLoading}
                notebookId={notebookId}
                contextSelections={contextSelections.notes}
                onContextModeChange={handleNoteContextModeChange}
                onBulkContextModeChange={handleBulkNoteContext}
                allowCollapse={false}
              />
            )}
          </div>
        </DialogContent>
      </Dialog>
    </AppShell>
  )
}
