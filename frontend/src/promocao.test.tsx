// Seletor de promoção do tabuleiro (dama, torre, bispo, cavalo): mouse, toque, teclado, foco e Esc.
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { Chessboard } from 'react-chessboard'
import { describe, expect, it, vi } from 'vitest'
import { Board } from './components/Board'

vi.mock('react-chessboard', () => {
  const calls: any[] = []
  function ChessboardMock(props: any) {
    calls.push(props.options)
    return null
  }
  ;(ChessboardMock as any).calls = calls
  return { Chessboard: ChessboardMock }
})
const board = () => ((Chessboard as any).calls as any[]).at(-1)

const WHITE_PROMO = '8/P7/8/8/8/8/k1K5/8 w - - 0 1'
const WHITE_CAPTURE_PROMO = '1n6/P7/8/8/8/8/k1K5/8 w - - 0 1' // a8 livre e axb8 possível
const BLACK_PROMO = '4k3/8/8/8/8/8/p7/4K3 b - - 0 1'
const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'

function setup(fen = WHITE_PROMO) {
  const onMove = vi.fn()
  const view = render(<Board fen={fen} orientation="white" label="Teste" onMove={onMove} />)
  return { onMove, ...view }
}
const dropOn = (from: string, to: string) => {
  let result: boolean | undefined
  act(() => {
    result = board().onPieceDrop({ sourceSquare: from, targetSquare: to })
  })
  return result
}
const picker = () => screen.findByRole('dialog', { name: 'Escolha a peça da promoção' })

describe('Seletor de promoção', () => {
  it('arrastar o peão até a última fileira abre o seletor e ainda não joga', async () => {
    const { onMove } = setup()
    expect(dropOn('a7', 'a8')).toBe(false)
    const dialog = await picker()
    expect(onMove).not.toHaveBeenCalled()
    const names = within(dialog).getAllByRole('button').map((b) => b.textContent)
    expect(names.map((n) => n?.replace(/[♔-♟]/g, ''))).toEqual(['Dama', 'Torre', 'Bispo', 'Cavalo', 'Cancelar'])
  })

  it.each([
    ['Dama', 'a7a8q'],
    ['Torre', 'a7a8r'],
    ['Bispo', 'a7a8b'],
    ['Cavalo', 'a7a8n'],
  ])('escolher %s joga %s e fecha o seletor', async (name, uci) => {
    const { onMove } = setup()
    dropOn('a7', 'a8')
    fireEvent.click(within(await picker()).getByRole('button', { name: new RegExp(name) }))
    expect(onMove).toHaveBeenCalledTimes(1)
    expect(onMove).toHaveBeenCalledWith(uci)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('também abre pelo clique em origem e destino (toque) e na captura com promoção', async () => {
    const { onMove } = setup(WHITE_CAPTURE_PROMO)
    act(() => board().onSquareClick({ square: 'a7' }))
    act(() => board().onSquareClick({ square: 'b8' }))
    const dialog = await picker()
    expect(onMove).not.toHaveBeenCalled()
    fireEvent.click(within(dialog).getByRole('button', { name: /Cavalo/ }))
    expect(onMove).toHaveBeenCalledWith('a7b8n')
  })

  it('o foco vai para a primeira opção (dama) ao abrir', async () => {
    setup()
    dropOn('a7', 'a8')
    const dialog = await picker()
    await waitFor(() => expect(within(dialog).getByRole('button', { name: /Dama/ })).toHaveFocus())
  })

  it('as setas movem o foco entre as peças e a Tab fica presa no seletor', async () => {
    setup()
    dropOn('a7', 'a8')
    const dialog = await picker()
    const [queen, rook, bishop, knight, cancel] = within(dialog).getAllByRole('button')
    await waitFor(() => expect(queen).toHaveFocus())
    fireEvent.keyDown(queen, { key: 'ArrowRight' })
    expect(rook).toHaveFocus()
    fireEvent.keyDown(rook, { key: 'ArrowDown' })
    expect(bishop).toHaveFocus()
    fireEvent.keyDown(bishop, { key: 'ArrowLeft' })
    expect(rook).toHaveFocus()
    fireEvent.keyDown(queen, { key: 'ArrowLeft' })
    // Volta ao fim da lista: de dama (a primeira) para "Cancelar".
    queen.focus()
    fireEvent.keyDown(queen, { key: 'ArrowLeft' })
    expect(cancel).toHaveFocus()
    knight.focus()
    fireEvent.keyDown(knight, { key: 'Tab' })
    expect(cancel).toHaveFocus()
    fireEvent.keyDown(cancel, { key: 'Tab' })
    expect(queen).toHaveFocus() // a Tab não escapa do seletor
    fireEvent.keyDown(queen, { key: 'Tab', shiftKey: true })
    expect(cancel).toHaveFocus()
  })

  it('enquanto o seletor está aberto o tabuleiro fica inerte, e volta ao normal depois', async () => {
    const { container } = setup()
    const surface = () => container.querySelector('.board > div') as HTMLElement
    expect(surface()).not.toHaveAttribute('inert')
    dropOn('a7', 'a8')
    const dialog = await picker()
    expect(surface()).toHaveAttribute('inert')
    fireEvent.keyDown(dialog, { key: 'Escape' })
    await waitFor(() => expect(surface()).not.toHaveAttribute('inert'))
  })

  it('a Tab e as setas não deixam o navegador agir (evita o foco sair do seletor)', async () => {
    setup()
    dropOn('a7', 'a8')
    const dialog = await picker()
    const queen = within(dialog).getByRole('button', { name: /Dama/ })
    expect(fireEvent.keyDown(queen, { key: 'Tab' })).toBe(false)
    expect(fireEvent.keyDown(queen, { key: 'ArrowRight' })).toBe(false)
  })

  it('Enter na peça com foco escolhe', async () => {
    const { onMove } = setup()
    dropOn('a7', 'a8')
    const dialog = await picker()
    const rook = within(dialog).getByRole('button', { name: /Torre/ })
    rook.focus()
    fireEvent.click(rook) // Enter/Espaço num botão vira clique
    expect(onMove).toHaveBeenCalledWith('a7a8r')
  })

  it('Esc cancela: não joga, fecha e devolve o foco ao tabuleiro', async () => {
    const { onMove, container } = setup()
    dropOn('a7', 'a8')
    fireEvent.keyDown(await picker(), { key: 'Escape' })
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(onMove).not.toHaveBeenCalled()
    await waitFor(() => expect(container.querySelector('.board')).toHaveFocus())
    // Depois de cancelar dá para tentar de novo.
    dropOn('a7', 'a8')
    expect(await picker()).toBeInTheDocument()
  })

  it('o botão Cancelar e o clique fora também cancelam', async () => {
    const { onMove, container } = setup()
    dropOn('a7', 'a8')
    fireEvent.click(within(await picker()).getByRole('button', { name: 'Cancelar' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    dropOn('a7', 'a8')
    await picker()
    fireEvent.click(container.querySelector('.promotion-backdrop')!)
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(onMove).not.toHaveBeenCalled()
  })

  it('clicar dentro do seletor (fora dos botões) não cancela', async () => {
    setup()
    dropOn('a7', 'a8')
    fireEvent.click(await picker())
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('lance comum não abre o seletor e sai na hora', () => {
    const { onMove } = setup(START)
    expect(dropOn('e2', 'e4')).toBe(true)
    expect(onMove).toHaveBeenCalledWith('e2e4')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('lance ilegal continua recusado e sem seletor', () => {
    const { onMove } = setup()
    expect(dropOn('a7', 'b8')).toBe(false)
    expect(onMove).not.toHaveBeenCalled()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('trocar a posição enquanto o seletor está aberto fecha o seletor', async () => {
    const onMove = vi.fn()
    const { rerender } = render(<Board fen={WHITE_PROMO} orientation="white" label="x" onMove={onMove} />)
    dropOn('a7', 'a8')
    await picker()
    rerender(<Board fen={START} orientation="white" label="x" onMove={onMove} />)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(onMove).not.toHaveBeenCalled()
  })

  it('as pretas veem as peças pretas; as brancas, as brancas', async () => {
    const black = render(<Board fen={BLACK_PROMO} orientation="black" label="x" onMove={() => {}} />)
    dropOn('a2', 'a1')
    expect((await picker()).textContent).toContain('♛')
    black.unmount()
    setup()
    dropOn('a7', 'a8')
    expect((await picker()).textContent).toContain('♕')
  })

  it('só leitura (sem onMove) não tem seletor nem foco no quadro', () => {
    const { container } = render(<Board fen={WHITE_PROMO} orientation="white" label="x" />)
    expect(container.querySelector('.board')).not.toHaveAttribute('tabindex')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})
