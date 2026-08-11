import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { FORMATS } from '../../test/renderHome'
import { SupportedConversions } from './SupportedConversions'

function renderCatalog(onPrepare = vi.fn()) {
  render(<SupportedConversions formats={FORMATS} onPrepare={onPrepare} />)
  return onPrepare
}

const sourceNames = () =>
  within(screen.getByRole('list', { name: 'Source formats' }))
    .getAllByRole('button')
    .map((button) => button.textContent)

describe('SupportedConversions', () => {
  it('summarises the registry it was given', () => {
    renderCatalog()

    expect(screen.getByRole('heading', { name: 'Supported conversions' })).toBeInTheDocument()
    expect(screen.getByText('6 source formats • 10 conversions')).toBeInTheDocument()
  })

  it('lists every source format and only the categories that exist', () => {
    renderCatalog()

    expect(sourceNames()).toEqual([
      'mp4.mp4',
      'png.png',
      'wav.wav',
      'docx.docx',
      'gz.gz',
      'targz.tar.gz',
    ])
    const tabs = screen.getByRole('group', { name: 'Source categories' })
    expect(within(tabs).getAllByRole('button').map((button) => button.textContent)).toEqual([
      'Popular',
      'Video',
      'Audio',
      'Image',
      'Document',
      'Archive',
    ])
  })

  it('filters the sources by category', async () => {
    renderCatalog()
    const tabs = screen.getByRole('group', { name: 'Source categories' })

    await userEvent.click(within(tabs).getByRole('button', { name: 'Archive' }))

    expect(sourceNames()).toEqual(['gz.gz', 'targz.tar.gz'])
  })

  it('searches by format name and by extension', async () => {
    renderCatalog()
    const search = screen.getByLabelText('Search supported formats')

    await userEvent.type(search, 'tar.gz')
    expect(sourceNames()).toEqual(['targz.tar.gz'])

    await userEvent.clear(search)
    await userEvent.type(search, 'doc')
    expect(sourceNames()).toEqual(['docx.docx'])
  })

  it('reports when nothing matches the search', async () => {
    renderCatalog()

    await userEvent.type(screen.getByLabelText('Search supported formats'), 'psd')

    expect(screen.getByText('No supported format matches that search.')).toBeInTheDocument()
    expect(screen.queryByRole('list', { name: 'Source formats' })).not.toBeInTheDocument()
  })

  it('shows only the valid targets for the chosen source', async () => {
    renderCatalog()

    await userEvent.click(screen.getByRole('button', { name: /^png/i }))

    const targets = screen.getByRole('list', { name: 'Targets for PNG' })
    expect(within(targets).getAllByRole('button').map((button) => button.textContent)).toEqual([
      'jpg',
      'webp',
    ])
  })

  it('hands the chosen pair back for Quick Convert', async () => {
    const onPrepare = renderCatalog()

    await userEvent.click(screen.getByRole('button', { name: /^docx/i }))
    await userEvent.click(screen.getByRole('button', { name: 'pdf' }))

    expect(onPrepare).toHaveBeenCalledTimes(1)
    expect(onPrepare.mock.calls[0][0].name).toBe('docx')
    expect(onPrepare.mock.calls[0][1]).toBe('pdf')
  })
})
