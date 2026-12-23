import { cleanup, fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { featureLabel } from '@/lib/metrics'
import { mockApi, renderAt } from '@/test-utils'

const STORY = {
  id: 1,
  title: 'Cutting latency',
  employer: 'Acme',
  text: 'Old text.',
  created_at: '2026-12-23T12:00:00Z',
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

async function editor() {
  return (await screen.findByLabelText('Text of Cutting latency')) as HTMLTextAreaElement
}

const saveButton = () =>
  screen.getByRole('button', { name: 'Save Cutting latency' }) as HTMLButtonElement

describe('Stories page', () => {
  it('saves only when the button is pressed', async () => {
    const calls = mockApi(({ method, body }) => ({
      body: method === 'PUT' ? { ...STORY, ...(body as object) } : [STORY],
    }))
    renderAt('/stories')
    const field = await editor()
    expect(saveButton().disabled).toBe(true)

    fireEvent.change(field, { target: { value: 'New text.' } })
    fireEvent.blur(field)
    expect(calls.filter((c) => c.method === 'PUT')).toEqual([])

    fireEvent.click(saveButton())

    await waitFor(() => expect(saveButton().disabled).toBe(true))
    expect(calls.filter((c) => c.method === 'PUT')).toEqual([
      { method: 'PUT', path: '/api/stories/1', body: { text: 'New text.' } },
    ])
    expect(field.value).toBe('New text.')
  })

  it('keeps what was typed when saving fails', async () => {
    mockApi(({ method }) =>
      method === 'PUT'
        ? { status: 502, body: { detail: 'The story was not saved. Try again.' } }
        : { body: [STORY] },
    )
    renderAt('/stories')
    const field = await editor()

    fireEvent.change(field, { target: { value: 'New text.' } })
    fireEvent.click(saveButton())

    expect(await screen.findByText('The story was not saved. Try again.')).toBeTruthy()
    expect(field.value).toBe('New text.')
    expect(saveButton().disabled).toBe(false)
  })

  it('says how to load stories when there are none', async () => {
    mockApi(() => ({ body: [] }))
    renderAt('/stories')

    expect(await screen.findByText(/No stories yet/)).toBeTruthy()
  })

  it('names embedding calls on the insights table', () => {
    expect(featureLabel('embedding')).toBe('Embedding')
  })
})
