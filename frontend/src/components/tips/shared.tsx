import { Link } from 'react-router'
import type { TipsDestination } from '../../api/types'

/** Painel vazio: ainda não há partida analisada, então não há o que resumir. */
export function NoAnalysisTips() {
  return (
    <div className="empty">
      <p>
        <strong>Você ainda não tem partidas analisadas.</strong> As dicas partem das suas estatísticas, e elas só
        existem depois que o Stockfish analisa as partidas.
      </p>
      <Link className="button" to="/">
        Ir ao Painel para sincronizar e analisar
      </Link>
    </div>
  )
}

/** A URL do proxy nunca chega à tela: só o fato de que ele existe. */
export const PROXY_TEXT = 'A chamada passará por um proxy configurado no ambiente do servidor.'

export function destinationText(destination: TipsDestination | null): string {
  if (!destination) return 'Nenhum: nada sai desta máquina.'
  if (destination.local) return `Esta máquina (${destination.host}): nada sai do seu computador.`
  return `Fora desta máquina: ${destination.host}.${destination.via_proxy ? ` ${PROXY_TEXT}` : ''}`
}

/** Dois dígitos do relógio local, para "começou às 14:30". */
export function clock(iso: string): string {
  return new Date(iso).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })
}
