// SÓ DESENVOLVIMENTO: bot que joga um lance legal ao acaso, com atraso simulado.
// Importado apenas por `bots.ts` atrás de `import.meta.env.DEV`: não entra no build de produção.
import { Chess } from 'chess.js'
import { BotAbortError, waitOrAbort, type BotPlayer, type BotRequest } from './bot'

function legalMoves(request: BotRequest): string[] {
  const chess = new Chess(request.startFen)
  for (const uci of request.moves) chess.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] })
  return chess.moves({ verbose: true }).map((m) => `${m.from}${m.to}${m.promotion ?? ''}`)
}

export const testBot: BotPlayer = {
  id: 'test',
  label: 'Bot de teste (só em desenvolvimento)',
  available: true,
  note: 'Joga um lance legal qualquer, sem nenhuma força. Serve só para testar a tela.',
  capabilities: { undo: true, hint: false, eval: false },
  async requestMove(request, signal) {
    const thinkingMs = 400 + Math.floor(Math.random() * 600)
    await waitOrAbort(thinkingMs, signal)
    if (signal.aborted) throw new BotAbortError()
    const moves = legalMoves(request)
    if (moves.length === 0) throw new Error('Sem lances legais.')
    return { uci: moves[Math.floor(Math.random() * moves.length)], thinkingMs }
  },
  async offerDraw(_request, signal) {
    await waitOrAbort(600, signal)
    return { accepted: false }
  },
}
