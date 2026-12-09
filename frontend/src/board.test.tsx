import { render, waitFor } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { Board } from './components/Board'

// Sem mock: o que importa aqui é o DOM que a biblioteca (react-chessboard + dnd-kit) gera de verdade.
const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'

describe('Board com lances (árvore de aberturas)', () => {
  it('tira as peças da ordem de Tab, dá nome em português e silencia os avisos em inglês', async () => {
    const { container, getByLabelText } = render(
      <Board fen={START} orientation="white" label="Posição inicial" onMove={() => {}} />,
    )

    // 32 peças, nenhuma parada de Tab.
    await waitFor(() => expect(container.querySelectorAll('[data-piece]')).toHaveLength(32))
    await waitFor(() => expect(container.querySelectorAll('[tabindex="0"]')).toHaveLength(0))
    expect(container.querySelectorAll('[tabindex="-1"]').length).toBeGreaterThanOrEqual(32)

    expect(getByLabelText('peão branco em e2')).toBeInTheDocument()
    expect(getByLabelText('torre preta em a8')).toBeInTheDocument()
    expect(getByLabelText('dama branca em d1')).toBeInTheDocument()
    expect(getByLabelText('rei preto em e8')).toBeInTheDocument()
    expect(container.querySelector('[aria-roledescription]')).toBeNull()
    expect(container.querySelector('[aria-describedby]')).toBeNull()

    // Instruções e anúncios do dnd-kit (inglês) ficam fora do leitor de tela.
    const hidden = container.querySelectorAll('[id^="DndDescribedBy"], [id^="DndLiveRegion"]')
    expect(hidden.length).toBeGreaterThan(0)
    for (const element of hidden) expect(element).toHaveAttribute('aria-hidden', 'true')
    expect(container.querySelector('[aria-live="assertive"]')).toBeNull()
  })

  it('o tabuleiro continua sendo um grupo com a posição por extenso, e só leitura continua imagem', async () => {
    const { container, rerender } = render(
      <Board fen={START} orientation="white" label="Posição inicial" onMove={() => {}} />,
    )
    await waitFor(() => expect(container.querySelectorAll('[data-piece]')).toHaveLength(32))
    await waitFor(() => expect(container.querySelectorAll('[tabindex="0"]')).toHaveLength(0))
    const board = container.querySelector('.board')!
    expect(board).toHaveAttribute('role', 'group')
    expect(board.getAttribute('aria-label')).toMatch(/^Posição inicial\. .*Brancas: rei e1/)
    // As peças são imagens nomeadas dentro do grupo, nunca botões sem nome.
    expect(container.querySelectorAll('[role="button"]')).toHaveLength(0)
    expect(container.querySelectorAll('[role="img"][aria-label]').length).toBeGreaterThanOrEqual(32)

    rerender(<Board fen={START} orientation="white" label="Posição inicial" />)
    expect(container.querySelector('.board')).toHaveAttribute('role', 'img')
  })

  it('segue arrumado depois que a posição muda', async () => {
    const afterE4 = 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1'
    const { container, rerender, getByLabelText } = render(
      <Board fen={START} orientation="white" label="x" onMove={() => {}} />,
    )
    await waitFor(() => expect(container.querySelectorAll('[data-piece]')).toHaveLength(32))
    rerender(<Board fen={afterE4} orientation="white" label="x" onMove={() => {}} />)
    await waitFor(() => expect(getByLabelText('peão branco em e4')).toBeInTheDocument())
    await waitFor(() => expect(container.querySelectorAll('[tabindex="0"]')).toHaveLength(0))
  })
})
