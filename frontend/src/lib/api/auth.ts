import apiClient from './client'

export interface AccountUser {
  id: string
  username: string
  display_name: string
  role: 'admin' | 'learner'
  status: 'active' | 'disabled'
  must_change_password: boolean
}

export const accountApi = {
  me: async () => (await apiClient.get<AccountUser>('/auth/me')).data,
  users: async () => (await apiClient.get<AccountUser[]>('/auth/users')).data,
  create: async (payload: {
    username: string
    display_name: string
    password: string
    role: 'admin' | 'learner'
  }) => (await apiClient.post<AccountUser>('/auth/users', payload)).data,
  setStatus: async (userId: string, status: 'active' | 'disabled') => {
    await apiClient.patch(`/auth/users/${userId}/status`, { status })
  },
}
