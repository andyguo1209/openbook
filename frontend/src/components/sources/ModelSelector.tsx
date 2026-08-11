'use client'

import { useMemo } from 'react'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Settings2 } from 'lucide-react'
import { useModelDefaults, useModels } from '@/lib/hooks/use-models'
import { useTranslation } from '@/lib/hooks/use-translation'
import { LoadingSpinner } from '@/components/common/LoadingSpinner'

interface ModelSelectorProps {
  currentModel?: string
  onModelChange: (model?: string) => void
  disabled?: boolean
}

export function ModelSelector({ 
  currentModel, 
  onModelChange,
  disabled = false 
}: ModelSelectorProps) {
  const { t } = useTranslation()
  const { data: models, isLoading } = useModels()
  const { data: defaults } = useModelDefaults()

  // Filter for language models only and sort by name
  const languageModels = useMemo(() => {
    if (!models) {
      return []
    }
    return [...models]
      .filter((model) => model.type === 'language')
      .sort((a, b) => a.name.localeCompare(b.name))
  }, [models])

  const defaultModel = useMemo(() => {
    if (!defaults?.default_chat_model) return undefined
    return languageModels.find(model => model.id === defaults.default_chat_model)
  }, [defaults?.default_chat_model, languageModels])

  const currentModelName = (() => {
    if (currentModel) {
      return languageModels.find(model => model.id === currentModel)?.name || currentModel
    }
    if (defaultModel) {
      return defaultModel.name
    }
    return t('common.default')
  })()

  const handleModelChange = (model: string) => {
    onModelChange(model === 'default' ? undefined : model)
  }

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button 
          variant="outline" 
          size="sm"
          disabled={disabled}
          className="max-w-64 gap-2"
          aria-label={`${t('chat.model')}: ${currentModelName}`}
        >
          <Settings2 className="h-4 w-4" />
          <span className="truncate text-xs">
            {currentModelName}
          </span>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-72">
        <DropdownMenuRadioGroup
          value={currentModel || 'default'}
          onValueChange={handleModelChange}
        >
          <DropdownMenuRadioItem value="default">
            <span className="min-w-0 flex-1 truncate">
              {defaultModel
                ? `${t('common.default')} (${defaultModel.name})`
                : t('transformations.systemDefault')}
            </span>
            {defaultModel?.provider && (
              <span className="ml-2 shrink-0 text-xs text-muted-foreground">
                {defaultModel.provider}
              </span>
            )}
          </DropdownMenuRadioItem>
          {isLoading ? (
            <div className="flex items-center justify-center py-2">
              <LoadingSpinner size="sm" />
            </div>
          ) : (
            languageModels.map((model) => (
              <DropdownMenuRadioItem key={model.id} value={model.id}>
                <span className="min-w-0 flex-1 truncate">{model.name}</span>
                <span className="ml-2 shrink-0 text-xs text-muted-foreground">
                  {model.provider}
                </span>
              </DropdownMenuRadioItem>
            ))
          )}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
