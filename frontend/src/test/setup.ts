import '@testing-library/jest-dom/vitest'
import { cleanup, configure } from '@testing-library/react'
import { afterEach } from 'vitest'

// As telas são grandes: com a máquina ocupada, uma busca por role passa do padrão de 1 s.
// O limite de cada teste está em vite.config.ts.
configure({ asyncUtilTimeout: 5000 })

afterEach(() => {
  cleanup()
})
