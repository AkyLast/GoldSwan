// Linguagem visual das classes de lance (etapa 9): UM mapa com rótulo, símbolo, forma e cor.
// Marca, lista de lances e gráfico leem só daqui; uma classe que o app não conhece cai em `NEUTRAL`.

import { SEALS, type SealImage } from './sealImages'

export type ClassId =
  | 'brilliant'
  | 'great'
  | 'best'
  | 'excellent'
  | 'good'
  | 'inaccuracy'
  | 'missed_opportunity'
  | 'mistake'
  | 'blunder'

/** Formas usadas no gráfico: a classe não depende só de cor para ser reconhecida. */
export type ClassShape = 'hex' | 'triangle' | 'star' | 'circle' | 'dot' | 'ring' | 'diamond' | 'square' | 'cross'

export interface ClassInfo {
  /** Também é o sufixo das classes CSS (`mark-<id>`, `chart-marker-<id>`). */
  id: ClassId | 'unknown'
  /** Rótulo em pt-BR, lido por leitor de tela e mostrado quando há espaço. */
  label: string
  /** Anotação de xadrez ou símbolo curto escrito na marca. */
  symbol: string
  shape: ClassShape
  /** Em uma frase, para legendas e dicas. */
  description: string
  seal: SealImage | null
  smallSeal: boolean
}

export const CLASS_INFO: Record<ClassId, ClassInfo> = {
  brilliant: {
    id: 'brilliant',
    label: 'Brilhante',
    symbol: '!!',
    shape: 'hex',
    description: 'Um sacrifício que o motor aprova, em posição que ainda não estava decidida.',
    seal: SEALS.brilliant,
    smallSeal: true,
  },
  great: {
    id: 'great',
    label: 'Ótimo',
    symbol: '!',
    shape: 'triangle',
    description: 'O único lance bom da posição.',
    seal: null,
    smallSeal: false,
  },
  best: {
    id: 'best',
    label: 'Melhor',
    symbol: '★',
    shape: 'star',
    description: 'O primeiro lance do motor.',
    seal: SEALS.best,
    smallSeal: true,
  },
  excellent: {
    id: 'excellent',
    label: 'Excelente',
    symbol: '✓',
    shape: 'circle',
    description: 'Quase tão bom quanto o melhor.',
    seal: SEALS.excellent,
    smallSeal: true,
  },
  good: {
    id: 'good',
    label: 'Bom',
    symbol: '•',
    shape: 'dot',
    description: 'Uma perda pequena de chance de vitória.',
    seal: SEALS.good,
    smallSeal: true,
  },
  inaccuracy: {
    id: 'inaccuracy',
    label: 'Imprecisão',
    symbol: '?!',
    shape: 'ring',
    description: 'Perdeu um pouco de chance de vitória.',
    seal: SEALS.inaccuracy,
    smallSeal: false,
  },
  missed_opportunity: {
    id: 'missed_opportunity',
    label: 'Oportunidade perdida',
    symbol: '×',
    shape: 'cross',
    description: 'Deixou passar uma vantagem criada por um erro do adversário.',
    seal: SEALS.missed_opportunity,
    smallSeal: true,
  },
  mistake: {
    id: 'mistake',
    label: 'Erro',
    symbol: '?',
    shape: 'diamond',
    description: 'Perdeu bastante chance de vitória.',
    seal: SEALS.mistake,
    smallSeal: true,
  },
  blunder: {
    id: 'blunder',
    label: 'Capivarada',
    symbol: '??',
    shape: 'square',
    description: 'Jogou fora a posição.',
    seal: SEALS.blunder,
    smallSeal: true,
  },
}

/** Da melhor para a pior, a ordem das legendas e dos placares. */
export const CLASS_ORDER: ClassId[] = [
  'brilliant',
  'great',
  'best',
  'excellent',
  'good',
  'inaccuracy',
  'mistake',
  'blunder',
]

/** A ordem das nove classes da API (`class_rules.order`), para quando a resposta não a traz. */
export const API_CLASS_ORDER: ClassId[] = [
  'brilliant',
  'great',
  'best',
  'excellent',
  'good',
  'inaccuracy',
  'missed_opportunity',
  'mistake',
  'blunder',
]


/** As três que os dados atuais já trazem. */
export const ERROR_CLASSES: ClassId[] = ['inaccuracy', 'mistake', 'blunder']

/** Para classe que o app não conhece (a API pode ganhar classes antes da tela). */
export const NEUTRAL: ClassInfo = {
  id: 'unknown',
  label: 'Sem classe conhecida',
  symbol: '·',
  shape: 'dot',
  description: 'Uma classe que esta versão do app ainda não reconhece.',
  seal: null,
  smallSeal: false,
}

/** A classe do lance em toda a revisão: a da etapa 9 (`move_class`) e, sem ela, a de erro (`classification`). */
export function moveClassOf(move: { move_class?: string | null; classification: string | null }): string | null {
  return move.move_class ?? move.classification
}

/** Classes que ganham marca (faixa, lista, gráfico e selo no tabuleiro); melhor, excelente e bom seriam só ruído. */
export const MARKED_CLASSES: ClassId[] = ['brilliant', 'great', 'inaccuracy', 'missed_opportunity', 'mistake', 'blunder']

/** A classe mostrada em marcas e gráfico, ou nulo quando o lance não leva marca. Uma classe que o app não conhece aparece neutra. */
export function markClassOf(move: { move_class?: string | null; classification: string | null }): string | null {
  const id = moveClassOf(move)
  if (id === null) return null
  if ((MARKED_CLASSES as string[]).includes(id)) return id
  return isClassId(id) ? null : id
}

export function isClassId(value: unknown): value is ClassId {
  return typeof value === 'string' && Object.prototype.hasOwnProperty.call(CLASS_INFO, value)
}

/** A classe e seus textos; valor desconhecido (ou nulo) vira o neutro, nunca erro. */
export function classInfo(value: string | null | undefined): ClassInfo {
  return isClassId(value) ? CLASS_INFO[value] : NEUTRAL
}
