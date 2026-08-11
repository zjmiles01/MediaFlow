import '@testing-library/jest-dom/vitest'

import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  sessionStorage.clear()
})

if (!URL.createObjectURL) {
  URL.createObjectURL = vi.fn(() => 'blob:mediaflow/test')
  URL.revokeObjectURL = vi.fn()
}
