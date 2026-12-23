import { useState } from 'react'
import { toast } from 'sonner'

import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Textarea } from '@/components/ui/textarea'
import { useSaveStory, useStories } from '@/hooks/useStories'
import type { Story } from '@/lib/stories'

function StoryCard({ story }: { story: Story }) {
  const save = useSaveStory()
  // What the user has typed since the last save. null means the editor shows the saved text.
  const [draft, setDraft] = useState<string | null>(null)
  const text = draft ?? story.text
  const changed = text !== story.text

  function handleSave() {
    save.mutate(
      { id: story.id, text },
      {
        onSuccess: () => {
          setDraft(null)
          toast.success('Story saved')
        },
        onError: (error) => toast.error(error.message || 'Could not save the story'),
      },
    )
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{story.title}</CardTitle>
        <CardDescription>{story.employer ?? 'No employer'}</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-3">
        <Textarea
          aria-label={`Text of ${story.title}`}
          value={text}
          onChange={(e) => setDraft(e.target.value)}
          disabled={save.isPending}
          className="min-h-40 resize-y"
        />
        <div className="flex items-center justify-end gap-4">
          {changed && <span className="text-sm text-muted-foreground">Unsaved changes</span>}
          <Button
            aria-label={`Save ${story.title}`}
            onClick={handleSave}
            disabled={!changed || text.trim() === '' || save.isPending}
          >
            {save.isPending ? 'Saving…' : 'Save'}
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}

export function StoriesPage() {
  const { data: stories, isPending, isError } = useStories()

  if (isPending) return <p className="text-sm text-muted-foreground">Loading…</p>
  if (isError) return <p className="text-sm text-muted-foreground">Could not load the stories.</p>

  return (
    <div className="grid gap-6">
      <div>
        <h1 className="text-3xl font-semibold tracking-tight">Stories</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          Your storybank. Nothing changes until you press Save.
        </p>
      </div>
      {stories.length === 0 && (
        <p className="text-sm text-muted-foreground">
          No stories yet. Load them with <code>make stories DIR=path/to/folder</code>.
        </p>
      )}
      {stories.map((story) => (
        <StoryCard key={story.id} story={story} />
      ))}
    </div>
  )
}
