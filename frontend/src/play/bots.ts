import { createContext, useContext } from 'react'
import { unavailableBot, type BotPlayer } from './bot'

/** Adaptadores disponíveis; o de teste só existe em desenvolvimento (e some do build). */
export async function loadBots(): Promise<BotPlayer[]> {
  const bots: BotPlayer[] = []
  if (import.meta.env.DEV) bots.push((await import('./testBot')).testBot)
  bots.push(unavailableBot)
  return bots
}

/** Quem monta a árvore pode trocar os adaptadores (testes); em produção não há provedor. */
export const BotsContext = createContext<(() => Promise<BotPlayer[]>) | null>(null)

export function useBotLoader(): () => Promise<BotPlayer[]> {
  return useContext(BotsContext) ?? loadBots
}
