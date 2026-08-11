'use client'

import { FormEvent, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, UserPlus, Users } from 'lucide-react'
import { toast } from 'sonner'

import { accountApi } from '@/lib/api/auth'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useTranslation } from '@/lib/hooks/use-translation'

const USERS_KEY = ['auth', 'users'] as const

export function AccountUsersPanel() {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const { data: me } = useQuery({ queryKey: ['auth', 'me'], queryFn: accountApi.me })
  const { data: users = [], isLoading } = useQuery({
    queryKey: USERS_KEY,
    queryFn: accountApi.users,
    enabled: me?.role === 'admin',
  })
  const [username, setUsername] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState<'admin' | 'learner'>('learner')

  const createUser = useMutation({
    mutationFn: accountApi.create,
    onSuccess: async () => {
      setUsername('')
      setDisplayName('')
      setPassword('')
      toast.success(t('accounts.created'))
      await queryClient.invalidateQueries({ queryKey: USERS_KEY })
    },
    onError: () => toast.error(t('accounts.createFailed')),
  })
  const updateStatus = useMutation({
    mutationFn: ({ userId, status }: { userId: string; status: 'active' | 'disabled' }) =>
      accountApi.setStatus(userId, status),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: USERS_KEY }),
  })

  if (me?.role !== 'admin') return null

  const submit = (event: FormEvent) => {
    event.preventDefault()
    createUser.mutate({ username: username.trim(), display_name: displayName.trim(), password, role })
  }

  return (
    <section className="mt-10 rounded-2xl border bg-card p-5 shadow-soft">
      <div className="mb-5 flex items-start gap-3">
        <span className="flex size-10 items-center justify-center rounded-xl bg-primary/10 text-primary"><Users className="size-5" /></span>
        <div><h2 className="font-semibold">{t('accounts.title')}</h2><p className="text-sm text-muted-foreground">{t('accounts.description')}</p></div>
      </div>

      <form onSubmit={submit} className="grid gap-3 rounded-xl border bg-muted/20 p-4 sm:grid-cols-2">
        <Input value={username} onChange={event => setUsername(event.target.value)} placeholder={t('accounts.username')} required />
        <Input value={displayName} onChange={event => setDisplayName(event.target.value)} placeholder={t('accounts.displayName')} required />
        <Input value={password} onChange={event => setPassword(event.target.value)} type="password" minLength={8} placeholder={t('accounts.temporaryPassword')} required />
        <select value={role} onChange={event => setRole(event.target.value as 'admin' | 'learner')} className="h-9 rounded-md border bg-background px-3 text-sm">
          <option value="learner">{t('accounts.learner')}</option><option value="admin">{t('accounts.admin')}</option>
        </select>
        <Button type="submit" disabled={createUser.isPending} className="gap-2 sm:col-span-2 sm:justify-self-start">
          {createUser.isPending ? <Loader2 className="size-4 animate-spin" /> : <UserPlus className="size-4" />}{t('accounts.create')}
        </Button>
      </form>

      <div className="mt-5 space-y-2">
        {isLoading ? <Loader2 className="size-5 animate-spin" /> : users.map(user => (
          <div key={user.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3">
            <div><p className="text-sm font-medium">{user.display_name} <span className="text-muted-foreground">@{user.username}</span></p><p className="text-xs text-muted-foreground">{user.role === 'admin' ? t('accounts.admin') : t('accounts.learner')} · {user.status === 'active' ? t('accounts.active') : t('accounts.disabled')}</p></div>
            <Button variant="outline" size="sm" disabled={user.id === me.id || updateStatus.isPending} onClick={() => updateStatus.mutate({ userId: user.id, status: user.status === 'active' ? 'disabled' : 'active' })}>
              {user.status === 'active' ? t('accounts.disable') : t('accounts.activate')}
            </Button>
          </div>
        ))}
      </div>
    </section>
  )
}
