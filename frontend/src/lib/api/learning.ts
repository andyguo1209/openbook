import apiClient from './client'
import type {
  LearningExamDetail,
  LearningOverview,
  LearningQuestionType,
  LearningTopicStatus,
} from '@/lib/types/api'

export interface LearningJobResponse {
  command_id: string
}

export interface LearningExamConfig {
  mode?: 'quick' | 'advanced'
  topic_ids?: string[]
  question_types?: LearningQuestionType[]
  difficulty?: 'easy' | 'medium' | 'hard'
  count?: number
  duration_minutes?: number
  model_id?: string
}

interface CommandStatus {
  status: string
  error_message?: string | null
}

export const learningApi = {
  overview: async (notebookId: string) => {
    const response = await apiClient.get<LearningOverview>(`/notebooks/${notebookId}/learning`)
    return response.data
  },

  generateTopics: async (notebookId: string, modelId?: string) => {
    const response = await apiClient.post<LearningJobResponse>(
      `/notebooks/${notebookId}/learning/topics/generate`,
      { model_id: modelId ?? null }
    )
    return response.data
  },

  updateTopic: async (topicId: string, status: LearningTopicStatus) => {
    const response = await apiClient.patch(`/learning/topics/${topicId}`, { status })
    return response.data
  },

  generateMap: async (notebookId: string, modelId?: string) => {
    const response = await apiClient.post<LearningJobResponse>(
      `/notebooks/${notebookId}/learning/map/generate`,
      { model_id: modelId ?? null }
    )
    return response.data
  },

  generateExam: async (notebookId: string, config: LearningExamConfig) => {
    const response = await apiClient.post<LearningJobResponse>(
      `/notebooks/${notebookId}/learning/exams/generate`,
      config
    )
    return response.data
  },

  exam: async (examId: string) => {
    const response = await apiClient.get<LearningExamDetail>(`/learning/exams/${examId}`)
    return response.data
  },

  saveAnswer: async (examId: string, questionId: string, responseValue: unknown) => {
    await apiClient.put(`/learning/exams/${examId}/answer`, {
      question_id: questionId,
      response: responseValue,
    })
  },

  submitExam: async (examId: string, modelId?: string) => {
    const response = await apiClient.post<LearningJobResponse>(
      `/learning/exams/${examId}/submit`,
      { model_id: modelId ?? null }
    )
    return response.data
  },

  generateReflection: async (notebookId: string, modelId?: string) => {
    const response = await apiClient.post<LearningJobResponse>(
      `/notebooks/${notebookId}/learning/reflection/generate`,
      { model_id: modelId ?? null }
    )
    return response.data
  },

  waitForJob: async (commandId: string, maxAttempts = 180) => {
    for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
      const response = await apiClient.get<CommandStatus>(`/commands/jobs/${commandId}`)
      if (response.data.status === 'completed') return
      if (['failed', 'canceled'].includes(response.data.status)) {
        throw new Error(response.data.error_message || 'Learning job failed')
      }
      await new Promise(resolve => setTimeout(resolve, 2000))
    }
    throw new Error('Learning job timed out')
  },
}

