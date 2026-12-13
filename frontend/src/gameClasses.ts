// As nove classes por partida na lista (etapa 10), no mesmo vocabulário e nos mesmos ícones da revisão.
import type { ClassCountsBySide, ClassesIndex, GameItem } from './api/types'
import { API_CLASS_ORDER, classInfo, markClassOf } from './classes'
import { formatCount } from './format'

/** A lista usa as classes de uma partida só quando o servidor as trouxe (nulo: análise rápida, sem análise ou contagem pendente). */
export function gameClasses(game: Pick<GameItem, 'analysis_status' | 'classes'>): ClassCountsBySide | null {
  if (game.analysis_status !== 'done' || !game.classes) return null
  return game.classes.user
}

export interface ClassChip {
  id: string
  label: string
  symbol: string
  count: number
}

/** As classes que levam marca na revisão (`markClassOf`), na ordem da API, com os números do usuário. */
export function classChips(user: ClassCountsBySide): ClassChip[] {
  return API_CLASS_ORDER.flatMap((id) => {
    const mark = markClassOf({ move_class: id, classification: null })
    if (mark === null) return []
    const { label, symbol } = classInfo(mark)
    return [{ id: mark, label, symbol, count: user[id] ?? 0 }]
  })
}

const PLURAL: Record<string, [string, string]> = {
  brilliant: ['brilhante', 'brilhantes'],
  great: ['ótimo', 'ótimos'],
  best: ['melhor', 'melhores'],
  excellent: ['excelente', 'excelentes'],
  good: ['bom', 'bons'],
  inaccuracy: ['imprecisão', 'imprecisões'],
  missed_opportunity: ['oportunidade perdida', 'oportunidades perdidas'],
  mistake: ['erro', 'erros'],
  blunder: ['capivarada', 'capivaradas'],
}

/** Para leitor de tela: todas as classes com lance, por extenso ("14 melhores, 2 imprecisões, 1 capivarada"). */
export function classesSpoken(user: ClassCountsBySide): string {
  return API_CLASS_ORDER.flatMap((id) => {
    const count = user[id] ?? 0
    const [one, many] = PLURAL[id] ?? [classInfo(id).label.toLowerCase(), classInfo(id).label.toLowerCase()]
    return count > 0 ? [formatCount(count, one, many)] : []
  }).join(', ')
}

export interface ClassesNotice {
  kind: 'running' | 'failed'
  text: string
}

/** O aviso discreto da contagem em segundo plano; `idle` (e a ausência do campo) não avisa nada. */
export function classesNotice(index: ClassesIndex | undefined): ClassesNotice | null {
  if (!index) return null
  if (index.state === 'running') {
    const pending = index.pending_games
    return {
      kind: 'running',
      text:
        pending > 0
          ? `Contando as classes dos lances e a precisão: ${formatCount(pending, 'partida falta', 'partidas faltam')}. Até lá, algumas partidas mostram só os erros ou ficam sem precisão.`
          : 'Contando as classes dos lances e a precisão. Até lá, algumas partidas mostram só os erros ou ficam sem precisão.',
    }
  }
  if (index.state === 'failed') {
    return {
      kind: 'failed',
      text: 'A contagem das classes e da precisão parou por erro e é retomada quando o servidor for reiniciado. As partidas que ficaram sem ela mostram só os erros ou nenhuma precisão.',
    }
  }
  return null
}
