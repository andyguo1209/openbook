'use client'

import Link from 'next/link'
import { Settings } from 'lucide-react'
import { NotebookResponse } from '@/lib/types/api'
import { Button } from '@/components/ui/button'
import { useTranslation } from '@/lib/hooks/use-translation'

interface NotebookHeaderProps {
  notebook: NotebookResponse
}

export function NotebookHeader({ notebook }: NotebookHeaderProps) {
  const { t } = useTranslation()

  return (
    <div className="flex h-10 items-start justify-between">
      <div className="flex min-w-0 items-center gap-2 text-[10px] font-semibold uppercase tracking-[0.2em] text-muted-foreground/70">
        <span>{t('common.appName')}</span>
        <span aria-hidden>/</span>
        <span className="max-w-[24rem] truncate">{notebook.name}</span>
      </div>
      <Button
        asChild
        type="button"
        variant="outline"
        size="icon"
        className="size-10 rounded-xl border-border/80 bg-card/85 shadow-soft"
      >
        <Link href="/settings" aria-label={t('navigation.settings')}>
          <Settings className="size-4" />
        </Link>
      </Button>
    </div>
  )
}
