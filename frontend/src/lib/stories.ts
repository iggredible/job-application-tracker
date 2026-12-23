// The shape of GET /stories.

export interface Story {
  id: number
  title: string
  employer: string | null
  text: string
  created_at: string
}
