import { describe, expect, it } from 'vitest'

import { FORMATS } from '../../test/renderHome'
import { acceptAttribute, categoryLabel, matchInputFormat, matchesSearch, targetsFor } from './formats'

const inputs = FORMATS.inputs

describe('matchInputFormat', () => {
  it('matches on the file extension regardless of case', () => {
    expect(matchInputFormat('Holiday.PNG', inputs)?.name).toBe('png')
  })

  it('prefers the longest matching extension', () => {
    expect(matchInputFormat('backup.tar.gz', inputs)?.name).toBe('targz')
    expect(matchInputFormat('backup.tgz', inputs)?.name).toBe('targz')
    expect(matchInputFormat('notes.gz', inputs)?.name).toBe('gz')
  })

  it('returns null for an unsupported or missing extension', () => {
    expect(matchInputFormat('installer.exe', inputs)).toBeNull()
    expect(matchInputFormat('README', inputs)).toBeNull()
  })
})

describe('targetsFor', () => {
  it('resolves the registry target names to output formats', () => {
    const targets = targetsFor(inputs.find((input) => input.name === 'docx')!, FORMATS)

    expect(targets.map((target) => target.name)).toEqual(['pdf', 'md'])
  })

  it('skips targets the registry did not describe as outputs', () => {
    const broken = { ...inputs[0], targets: ['mp3', 'nope'] }

    expect(targetsFor(broken, FORMATS).map((target) => target.name)).toEqual(['mp3'])
  })
})

describe('acceptAttribute', () => {
  it('offers every known extension to the file picker', () => {
    expect(acceptAttribute(inputs).split(',')).toContain('.tar.gz')
    expect(acceptAttribute(inputs).split(',')).toContain('.docx')
  })
})

describe('matchesSearch', () => {
  it('matches any value case-insensitively and accepts an empty term', () => {
    expect(matchesSearch('WEB', 'webp', 'WebP')).toBe(true)
    expect(matchesSearch('  ', 'anything')).toBe(true)
    expect(matchesSearch('psd', 'webp', 'WebP')).toBe(false)
  })
})

describe('categoryLabel', () => {
  it('names every category the backend can report', () => {
    expect(categoryLabel('spreadsheet')).toBe('Spreadsheet')
    expect(categoryLabel('presentation')).toBe('Presentation')
    expect(categoryLabel('archive')).toBe('Archive')
    expect(categoryLabel('other')).toBe('Other')
  })
})
