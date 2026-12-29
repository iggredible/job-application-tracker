import { Loader2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { toast } from 'sonner'

import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { useIntake } from '@/hooks/useApplications'
import type { Application } from '@/lib/applications'

/** Paste a job page, however messy. The API finds the posting in it and saves an application. The
 * text stays in the box when that fails, so nothing has to be copied again. */
export function PasteIntakeCard({ onCreated }: { onCreated: (application: Application) => void }) {
  const [text, setText] = useState('')
  const [url, setUrl] = useState('')
  const intake = useIntake()

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    intake.mutate(
      { text, posting_url: url.trim() === '' ? null : url.trim() },
      {
        onSuccess: onCreated,
        onError: (error) => toast.error(error.message || 'The page could not be read. Try again.'),
      },
    )
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-lg">Create resume from a job page</CardTitle>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="grid gap-4" aria-busy={intake.isPending}>
          <div className="grid gap-2">
            <Label htmlFor="intake-text">Job page text</Label>
            <Textarea
              id="intake-text"
              className="max-h-[40vh] min-h-32 overflow-y-auto"
              placeholder="Select everything on the job page, copy it and paste it here. Menus and other clutter are fine."
              value={text}
              onChange={(e) => setText(e.target.value)}
              disabled={intake.isPending}
              required
            />
          </div>
          <div className="flex flex-wrap items-end gap-4">
            <div className="grid min-w-64 flex-1 gap-2">
              <Label htmlFor="intake-url">
                Link <span className="font-normal text-muted-foreground">(optional)</span>
              </Label>
              <Input
                id="intake-url"
                type="url"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                disabled={intake.isPending}
              />
            </div>
            <Button type="submit" disabled={intake.isPending || text.trim() === ''}>
              {intake.isPending ? (
                <>
                  <Loader2 className="animate-spin" aria-hidden="true" />
                  Reading the page…
                </>
              ) : (
                'Create resume'
              )}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  )
}
