'use client'

import { useRouter, useParams } from 'next/navigation'
import { useCallback, useState } from 'react'
import { Button } from '@/components/ui/button'
import { ArrowLeft } from 'lucide-react'
import { useSourceChat } from '@/lib/hooks/use-source-chat'
import { ChatPanel } from '@/components/sources/ChatPanel'
import { useNavigation } from '@/lib/hooks/use-navigation'
import { SourceDetailContent } from '@/components/sources/SourceDetailContent'
import { AppShell } from '@/components/layout/AppShell'
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog'
import { useTranslation } from '@/lib/hooks/use-translation'

export default function SourceDetailPage() {
  const { t } = useTranslation()
  const router = useRouter()
  const params = useParams()
  const sourceId = params?.id ? decodeURIComponent(params.id as string) : ''
  const navigation = useNavigation()
  const [chatOpen, setChatOpen] = useState(false)

  // Initialize source chat
  const chat = useSourceChat(sourceId)

  const handleBack = useCallback(() => {
    const returnPath = navigation.getReturnPath()
    router.push(returnPath)
    navigation.clearReturnTo()
  }, [navigation, router])

  return (
    <AppShell>
      <div className="notebook-workspace flex min-h-0 flex-1 flex-col">
        <header className="flex-shrink-0 px-6 pt-5 lg:px-10 lg:pt-7">
          <Button
            variant="ghost"
            size="sm"
            onClick={handleBack}
            className="h-8 gap-2 px-1 text-[11px] font-semibold uppercase tracking-[0.14em] text-muted-foreground hover:bg-transparent hover:text-foreground"
          >
            <ArrowLeft className="size-3.5" />
            {t('common.back')} · {t('navigation.sources')}
          </Button>
        </header>

        <main className="min-h-0 flex-1 overflow-y-auto px-6 pb-8 pt-4 lg:px-10">
          <div className="mx-auto w-full max-w-6xl">
            <SourceDetailContent
              sourceId={sourceId}
              showChatButton
              onChatClick={() => setChatOpen(true)}
              onClose={handleBack}
              layout="workspace"
            />
          </div>
        </main>

        <Dialog open={chatOpen} onOpenChange={setChatOpen}>
          <DialogContent className="flex h-[min(82vh,820px)] max-w-5xl flex-col overflow-hidden p-0">
            <DialogTitle className="sr-only">
              {t('chat.chatWith', { name: t('navigation.sources') })}
            </DialogTitle>
          <ChatPanel
            messages={chat.messages}
            isStreaming={chat.isStreaming}
            contextIndicators={chat.contextIndicators}
            onSendMessage={(message, model) => chat.sendMessage(message, model)}
            modelOverride={chat.currentSession?.model_override}
            onModelChange={(model) => {
              if (chat.currentSessionId) {
                chat.updateSession(chat.currentSessionId, { model_override: model })
              }
            }}
            sessions={chat.sessions}
            currentSessionId={chat.currentSessionId}
            onCreateSession={(title) => chat.createSession({ title })}
            onSelectSession={chat.switchSession}
            onUpdateSession={(sessionId, title) => chat.updateSession(sessionId, { title })}
            onDeleteSession={chat.deleteSession}
            loadingSessions={chat.loadingSessions}
          />
          </DialogContent>
        </Dialog>
      </div>
    </AppShell>
  )
}
