import { useEffect, useState } from 'react'
import { useBotLoader } from '../../play/bots'
import type { BotPlayer } from '../../play/bot'
import { unavailableBot } from '../../play/bot'
import { type PlayParams } from '../../play/params'
import { BotGame, type GameConfig } from './BotGame'
import { BotSetup } from './BotSetup'

let games = 0

/** Contra o bot: preparo e partida. O adaptador do bot vem de `loadBots` (produção: indisponível). */
export function BotMode({ params }: { params: PlayParams }) {
  const load = useBotLoader()
  const [bots, setBots] = useState<BotPlayer[] | null>(null)
  const [config, setConfig] = useState<GameConfig | null>(null)

  useEffect(() => {
    let alive = true
    void load().then((list) => alive && setBots(list))
    return () => {
      alive = false
    }
  }, [load])

  if (!bots) return <p role="status">Carregando…</p>
  const bot = bots.find((candidate) => candidate.available) ?? bots[0] ?? unavailableBot

  if (config) {
    return <BotGame key={config.id} config={config} bot={bot} onNewGame={() => setConfig(null)} />
  }

  return (
    <BotSetup
      params={params}
      bot={bot}
      onStart={() => {
        const userColor = params.color === 'random' ? (Math.random() < 0.5 ? 'white' : 'black') : params.color
        setConfig({
          id: ++games,
          userColor,
          level: params.level,
          clock: params.clock,
          training: {
            undo: params.undo && bot.capabilities.undo,
            hint: params.hint && bot.capabilities.hint,
            eval: params.eval && bot.capabilities.eval,
          },
        })
      }}
    />
  )
}
