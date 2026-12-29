import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { toast } from 'sonner'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { mockApi, renderAt, sampleAnalysis, sampleApplication, sampleEvent } from '@/test-utils'

vi.mock('sonner', () => ({
  toast: { success: vi.fn(), error: vi.fn() },
  Toaster: () => null,
}))

const PDF_PATH = '/api/resumes/7/pdf'
let saved: { name: string; href: string }[]

beforeEach(() => {
  vi.mocked(toast.error).mockClear()
  saved = []
  URL.createObjectURL = vi.fn(() => 'blob:resume')
  URL.revokeObjectURL = vi.fn()
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    saved.push({ name: this.download, href: this.href })
  })
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

/** A detail page with one tailored resume. `pdf` answers the PDF request. */
function pdfApi(status: string, pdf: () => Response) {
  const resume = {
    id: 7,
    application_id: 1,
    status,
    prompt_version: 'v1',
    example_count: 0,
    content_markdown: '# Jordan Avery',
    created_at: '2026-11-16T12:00:00Z',
    reviewed_at: status === 'draft' ? null : '2026-11-17T12:00:00Z',
    guardrail_flags: [],
    outcome: status === 'draft' ? 'pending' : status,
    displayed: true,
  }
  const calls = mockApi(({ method, path, body }) => {
    if (path === '/api/applications/1') return { body: sampleApplication() }
    if (path === '/api/applications/1/timeline') return { body: [sampleEvent()] }
    if (path === '/api/applications/1/analysis') {
      return { body: sampleAnalysis({ status: 'approved' }) }
    }
    if (path === '/api/applications/1/tailored-resumes') return { body: [resume] }
    if (path === '/api/resumes/7' && method === 'PATCH') {
      resume.content_markdown = (body as { content_markdown: string }).content_markdown
      const coverage = { covered: [], missing: [], ratio: 0, newly_covered: [], still_missing: [] }
      return {
        body: { ...resume, coverage: { ...coverage, base: { covered: [], missing: [], ratio: 0 } } },
      }
    }
    return { status: 404, body: { detail: 'not found' } }
  })
  const json = globalThis.fetch
  vi.stubGlobal('fetch', (input: string, init?: RequestInit) =>
    input === PDF_PATH ? Promise.resolve(pdf()) : json(input, init),
  )
  return calls
}

const file = (pages: string | null) => () =>
  new Response('%PDF', {
    headers: {
      'Content-Disposition': 'attachment; filename="Jordan_Avery_Resume.pdf"',
      ...(pages && { 'X-Page-Count': pages }),
    },
  })

async function openSection() {
  const section = within(await screen.findByRole('region', { name: 'Tailored resume' }))
  await section.findByRole('button', { name: 'Tailor again' })
  return section
}

const button = (section: Awaited<ReturnType<typeof openSection>>) =>
  section.getByRole('button', { name: 'Download PDF' }) as HTMLButtonElement

describe('Download PDF', () => {
  it.each(['draft', 'approved'])('saves the file under the name the API gives (%s)', async (status) => {
    pdfApi(status, file('1'))
    renderAt('/applications/1')

    const section = await openSection()
    fireEvent.click(button(section))

    expect(await section.findByText('1 page')).toBeTruthy()
    expect(saved).toEqual([{ name: 'Jordan_Avery_Resume.pdf', href: 'blob:resume' }])
  })

  it('points out a resume that is longer than one page, until its text changes', async () => {
    pdfApi('draft', file('2'))
    renderAt('/applications/1')

    const section = await openSection()
    fireEvent.click(button(section))
    expect(await section.findByText('2 pages, longer than one')).toBeTruthy()

    fireEvent.change(section.getByRole('textbox'), { target: { value: '# Jordan Avery\nShort' } })
    expect(section.queryByText(/2 pages/)).toBeNull()
    expect(button(section).disabled).toBe(true)
    expect(button(section).title).toBe('Save your edits first')

    fireEvent.click(section.getByRole('button', { name: 'Save edits' }))
    await waitFor(() => expect(button(section).disabled).toBe(false))
    expect(section.queryByText(/2 pages/)).toBeNull()
  })

  it('says nothing about the pages when the API could not count them', async () => {
    pdfApi('approved', file(null))
    renderAt('/applications/1')

    const section = await openSection()
    fireEvent.click(button(section))

    await waitFor(() => expect(saved).toHaveLength(1))
    expect(section.queryByRole('status')).toBeNull()
  })

  it('shows why the PDF could not be made, and saves nothing', async () => {
    const detail = 'Google Chrome was not found. Install it, or set CHROME_PATH in .env.'
    pdfApi('approved', () => new Response(JSON.stringify({ detail }), { status: 503 }))
    renderAt('/applications/1')

    const section = await openSection()
    fireEvent.click(button(section))

    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(detail))
    expect(saved).toEqual([])
    expect(button(section).disabled).toBe(false)
  })

  it('is not offered for a rejected resume', async () => {
    pdfApi('rejected', file('1'))
    renderAt('/applications/1')

    const section = await openSection()
    expect(section.queryByRole('button', { name: 'Download PDF' })).toBeNull()
  })
})
