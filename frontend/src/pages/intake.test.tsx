import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { toast } from 'sonner'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import {
  mockApi,
  renderAt,
  sampleAnalysis,
  sampleApplication,
  sampleEvent,
  sampleList,
} from '@/test-utils'

vi.mock('sonner', () => ({
  toast: { success: vi.fn(), error: vi.fn() },
  Toaster: () => null,
}))

globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
}

beforeEach(() => {
  vi.mocked(toast.error).mockClear()
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const DRAFT = {
  id: 7,
  application_id: 1,
  status: 'draft',
  prompt_version: 'v1',
  content_markdown: '## Summary\nA tailored draft.',
  created_at: '2026-11-16T12:00:00Z',
  reviewed_at: null,
  guardrail_flags: [],
  outcome: 'pending',
  displayed: true,
  example_count: 0,
}

function intakeApi({
  intake,
  drafts = [],
  analysis = sampleAnalysis(),
  application = sampleApplication(),
}: {
  intake?: { status: number; body: unknown }
  drafts?: Record<string, unknown>[]
  analysis?: Record<string, unknown>
  application?: Record<string, unknown>
} = {}) {
  const list = [...drafts]
  return mockApi(({ method, path }) => {
    if (path === '/api/applications/intake') return intake ?? { status: 201, body: application }
    if (path === '/api/applications') return { body: sampleList([]) }
    if (path === '/api/applications/1') return { body: application }
    if (path.endsWith('/timeline')) return { body: [sampleEvent()] }
    if (path.endsWith('/analysis')) return { body: analysis }
    if (path.endsWith('/submittable-resumes')) return { body: [] }
    if (path.endsWith('/tailored-resumes')) {
      if (method === 'GET') return { body: list }
      list.unshift(DRAFT)
      return { status: 201, body: DRAFT }
    }
    return { status: 404, body: { detail: 'not found' } }
  })
}

async function paste(text = 'Menu\nSenior Backend Engineer', url = '') {
  const box = (await screen.findByLabelText('Job page text')) as HTMLTextAreaElement
  fireEvent.change(box, { target: { value: text } })
  fireEvent.change(screen.getByLabelText(/^Link/), { target: { value: url } })
  fireEvent.click(screen.getByRole('button', { name: 'Create resume' }))
  return box
}

const tailorings = (calls: { method: string; path: string }[]) =>
  calls.filter((c) => c.method === 'POST' && c.path.endsWith('/tailored-resumes'))

describe('pasting a job page', () => {
  it('sends the text and the link, opens the application and tailors once', async () => {
    const calls = intakeApi()
    const { router } = renderAt('/')

    await paste('Menu\nSenior Backend Engineer', ' https://example.com/1 ')

    const section = within(await screen.findByRole('region', { name: 'Tailored resume' }))
    await section.findByText(/A tailored draft/)
    expect(router.state.location.pathname).toBe('/applications/1')
    expect(calls.find((c) => c.path === '/api/applications/intake')?.body).toEqual({
      text: 'Menu\nSenior Backend Engineer',
      posting_url: 'https://example.com/1',
    })
    expect(tailorings(calls)).toHaveLength(1)
    // Cleared, so a reload does not start another one.
    expect(router.state.location.state).toBeNull()
  })

  it('needs some text', async () => {
    intakeApi()
    renderAt('/')

    await screen.findByLabelText('Job page text')
    const button = screen.getByRole('button', { name: 'Create resume' }) as HTMLButtonElement
    expect(button.disabled).toBe(true)
  })

  it('keeps the paste and says why when the page could not be read', async () => {
    const detail = 'The page could not be read. Try again.'
    const calls = intakeApi({ intake: { status: 502, body: { detail } } })
    const { router } = renderAt('/')

    const box = await paste()

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(detail))
    expect(box.value).toBe('Menu\nSenior Backend Engineer')
    expect(router.state.location.pathname).toBe('/')
    expect(tailorings(calls)).toHaveLength(0)
  })

  it('does not tailor again when the application already has a draft', async () => {
    const calls = intakeApi({ drafts: [DRAFT] })
    renderAt('/')

    await paste()

    await screen.findByText(/A tailored draft/)
    expect(tailorings(calls)).toHaveLength(0)
  })
})

describe('the detail page', () => {
  it('does not start a tailoring when opened from a link', async () => {
    const calls = intakeApi()
    renderAt('/applications/1')

    await screen.findByRole('button', { name: 'Tailor resume' })
    expect(tailorings(calls)).toHaveLength(0)
  })

  it('asks for a company or role the page did not name', async () => {
    intakeApi({
      application: sampleApplication({ company: 'Unknown company', needs_details: true }),
    })
    renderAt('/applications/1')

    fireEvent.click(await screen.findByRole('button', { name: 'Fill in details' }))

    expect(await screen.findByRole('dialog')).toBeTruthy()
  })

  it('says nothing about details when both are known', async () => {
    intakeApi()
    renderAt('/applications/1')

    await screen.findByRole('button', { name: 'Tailor resume' })
    expect(screen.queryByRole('button', { name: 'Fill in details' })).toBeNull()
  })
})
