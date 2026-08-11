import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { learningApi, type LearningExamConfig, type LearningJobResponse } from '@/lib/api/learning'
import { QUERY_KEYS } from '@/lib/api/query-client'
import type { LearningTopicStatus } from '@/lib/types/api'

async function waitForLearningJob(job: LearningJobResponse) {
  await learningApi.waitForJob(job.command_id)
  return job
}

export function useLearningOverview(notebookId: string) {
  return useQuery({
    queryKey: QUERY_KEYS.learning(notebookId),
    queryFn: () => learningApi.overview(notebookId),
    enabled: Boolean(notebookId),
  })
}

export function useLearningExam(examId: string | null) {
  return useQuery({
    queryKey: QUERY_KEYS.learningExam(examId ?? ''),
    queryFn: () => learningApi.exam(examId ?? ''),
    enabled: Boolean(examId),
  })
}

export function useGenerateLearningTopics(notebookId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async () => waitForLearningJob(await learningApi.generateTopics(notebookId)),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: QUERY_KEYS.learning(notebookId) }),
  })
}

export function useGenerateLearningMap(notebookId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async () => waitForLearningJob(await learningApi.generateMap(notebookId)),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: QUERY_KEYS.learning(notebookId) }),
  })
}

export function useUpdateLearningTopic(notebookId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ topicId, status }: { topicId: string; status: LearningTopicStatus }) =>
      learningApi.updateTopic(topicId, status),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: QUERY_KEYS.learning(notebookId) }),
  })
}

export function useGenerateLearningExam(notebookId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async (config: LearningExamConfig) =>
      waitForLearningJob(await learningApi.generateExam(notebookId, config)),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: QUERY_KEYS.learning(notebookId) }),
  })
}

export function useSaveLearningAnswer(examId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ questionId, response }: { questionId: string; response: unknown }) =>
      learningApi.saveAnswer(examId, questionId, response),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: QUERY_KEYS.learningExam(examId) }),
  })
}

export function useSubmitLearningExam(notebookId: string, examId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async () => waitForLearningJob(await learningApi.submitExam(examId)),
    onSuccess: () => Promise.all([
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.learning(notebookId) }),
      queryClient.invalidateQueries({ queryKey: QUERY_KEYS.learningExam(examId) }),
    ]),
  })
}

export function useGenerateLearningReflection(notebookId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async () => waitForLearningJob(await learningApi.generateReflection(notebookId)),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: QUERY_KEYS.learning(notebookId) }),
  })
}

