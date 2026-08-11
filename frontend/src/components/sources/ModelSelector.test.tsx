import { fireEvent, render, screen } from '@testing-library/react'
import { beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { ModelSelector } from './ModelSelector'

const { useModelsMock, useModelDefaultsMock } = vi.hoisted(() => ({
  useModelsMock: vi.fn(),
  useModelDefaultsMock: vi.fn(),
}))

vi.mock('@/lib/hooks/use-models', () => ({
  useModels: useModelsMock,
  useModelDefaults: useModelDefaultsMock,
}))

const models = [
  {
    id: 'model-alpha',
    name: 'Alpha',
    provider: 'provider-a',
    type: 'language',
    created: '',
    updated: '',
  },
  {
    id: 'model-beta',
    name: 'Beta',
    provider: 'provider-b',
    type: 'language',
    created: '',
    updated: '',
  },
]

describe('ModelSelector', () => {
  beforeAll(() => {
    window.PointerEvent = MouseEvent as typeof PointerEvent
    window.HTMLElement.prototype.hasPointerCapture = vi.fn()
    window.HTMLElement.prototype.setPointerCapture = vi.fn()
    window.HTMLElement.prototype.releasePointerCapture = vi.fn()
  })

  beforeEach(() => {
    vi.clearAllMocks()
    useModelsMock.mockReturnValue({ data: models, isLoading: false })
    useModelDefaultsMock.mockReturnValue({
      data: { default_chat_model: 'model-alpha' },
    })
  })

  it('opens an inline model list and applies a selection immediately', async () => {
    const onModelChange = vi.fn()
    render(<ModelSelector onModelChange={onModelChange} />)

    fireEvent.pointerDown(screen.getByRole('button', { name: 'chat.model: Alpha' }), {
      button: 0,
      ctrlKey: false,
    })

    expect(await screen.findByRole('menu')).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()

    fireEvent.click(screen.getByText('Beta'))

    expect(onModelChange).toHaveBeenCalledWith('model-beta')
  })

  it('selecting the default option clears the session override', async () => {
    const onModelChange = vi.fn()
    render(
      <ModelSelector currentModel="model-beta" onModelChange={onModelChange} />
    )

    fireEvent.pointerDown(screen.getByRole('button', { name: 'chat.model: Beta' }), {
      button: 0,
      ctrlKey: false,
    })
    fireEvent.click(await screen.findByText('common.default (Alpha)'))

    expect(onModelChange).toHaveBeenCalledWith(undefined)
  })
})
