import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'
import { MovePicker } from './components/MovePicker'

const LEGAL = [
  { uci: 'e2e4', san: 'e4' },
  { uci: 'g1f3', san: 'Nf3' },
]

function Harness({ blocked = false, onPlay = () => {} }: { blocked?: boolean; onPlay?: (uci: string) => void }) {
  const [legal, setLegal] = useState(LEGAL)
  return (
    <>
      <MovePicker legal={legal} blocked={blocked} onPlay={onPlay} />
      <button type="button" onClick={() => setLegal([{ uci: 'd2d4', san: 'd4' }])}>
        trocar posição
      </button>
    </>
  )
}

describe('MovePicker', () => {
  it('joga o lance escolhido ao confirmar e limpa a escolha', async () => {
    const user = userEvent.setup()
    const onPlay = vi.fn()
    render(<Harness onPlay={onPlay} />)
    await user.selectOptions(screen.getByRole('combobox', { name: 'Seu lance' }), 'g1f3')
    expect(onPlay).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Jogar este lance' }))
    expect(onPlay).toHaveBeenCalledWith('g1f3')
    expect(screen.getByRole('combobox', { name: 'Seu lance' })).toHaveValue('')
  })

  it('bloqueado: o botão é aria-disabled e nem clique, nem Enter enviam', async () => {
    const user = userEvent.setup()
    const onPlay = vi.fn()
    render(<Harness blocked onPlay={onPlay} />)
    const select = screen.getByRole('combobox', { name: 'Seu lance' })
    await user.selectOptions(select, 'e2e4')
    const button = screen.getByRole('button', { name: 'Jogar este lance' })
    expect(button).toHaveAttribute('aria-disabled', 'true')
    await user.click(button)
    select.focus()
    await user.keyboard('{Enter}')
    fireEvent.submit(select.closest('form')!)
    expect(onPlay).not.toHaveBeenCalled()
    expect(select).toHaveValue('e2e4') // a escolha fica para quando liberar
  })

  it('sem escolha o botão está desabilitado e não envia', () => {
    const onPlay = vi.fn()
    render(<Harness onPlay={onPlay} />)
    expect(screen.getByRole('button', { name: 'Jogar este lance' })).toHaveAttribute('aria-disabled', 'true')
    fireEvent.click(screen.getByRole('button', { name: 'Jogar este lance' }))
    expect(onPlay).not.toHaveBeenCalled()
  })

  it('a escolha deixa de valer quando a lista de lances muda', async () => {
    const user = userEvent.setup()
    const onPlay = vi.fn()
    render(<Harness onPlay={onPlay} />)
    const select = screen.getByRole('combobox', { name: 'Seu lance' })
    await user.selectOptions(select, 'e2e4')
    fireEvent.click(screen.getByRole('button', { name: 'trocar posição' }))
    expect(select).toHaveValue('')
    fireEvent.submit(select.closest('form')!)
    expect(onPlay).not.toHaveBeenCalled()
  })

  it('o botão enabled pede o rótulo próprio', () => {
    render(<MovePicker legal={LEGAL} blocked={false} onPlay={() => {}} label="Outro lance" />)
    expect(screen.getByRole('combobox', { name: 'Outro lance' })).toBeInTheDocument()
  })
})
