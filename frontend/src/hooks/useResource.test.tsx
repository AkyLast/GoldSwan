import { act, renderHook, waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { useResource } from './useResource'

describe('useResource: keepOnReloadError', () => {
  it('sem a opção, uma recarga que falha apaga os dados (o comportamento das outras telas)', async () => {
    let fail = false
    const { result } = renderHook(() =>
      useResource(true, 'a', async () => {
        if (fail) throw new Error('falha')
        return 'dados'
      }),
    )
    await waitFor(() => expect(result.current.data).toBe('dados'))
    fail = true
    act(() => result.current.reload())
    await waitFor(() => expect(result.current.error).not.toBeNull())
    expect(result.current.data).toBeNull()
    expect(result.current.refreshError).toBeNull()
  })

  it('com a opção, a recarga da mesma consulta que falha mantém os dados e expõe refreshError', async () => {
    let fail = false
    const { result } = renderHook(() =>
      useResource(
        true,
        'a',
        async () => {
          if (fail) throw new Error('falha')
          return 'dados'
        },
        { keepOnReloadError: true },
      ),
    )
    await waitFor(() => expect(result.current.data).toBe('dados'))
    const before = result.current.settled
    fail = true
    act(() => result.current.reload())
    await waitFor(() => expect(result.current.refreshError).not.toBeNull())
    expect(result.current.data).toBe('dados')
    expect(result.current.error).toBeNull()
    expect(result.current.settled).not.toBe(before)
  })

  it('com a opção, uma consulta NOVA que falha não mostra os dados da anterior', async () => {
    let fail = false
    const { result, rerender } = renderHook(
      ({ key }) =>
        useResource(
          true,
          key,
          async () => {
            if (fail) throw new Error('falha')
            return `dados ${key}`
          },
          { keepOnReloadError: true },
        ),
      { initialProps: { key: 'a' } },
    )
    await waitFor(() => expect(result.current.data).toBe('dados a'))
    fail = true
    rerender({ key: 'b' })
    await waitFor(() => expect(result.current.error).not.toBeNull())
    expect(result.current.data).toBeNull()
    expect(result.current.refreshError).toBeNull()
  })
})
