import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api } from '@/lib/api'
import type { Story } from '@/lib/stories'

const storiesKey = ['stories'] as const

export function useStories() {
  return useQuery({ queryKey: storiesKey, queryFn: () => api<Story[]>('/stories') })
}

export function useSaveStory() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ id, text }: { id: number; text: string }) =>
      api<Story>(`/stories/${id}`, { method: 'PUT', body: { text } }),
    onSuccess: (saved) => {
      queryClient.setQueryData<Story[]>(storiesKey, (stories) =>
        stories?.map((story) => (story.id === saved.id ? saved : story)),
      )
    },
  })
}
