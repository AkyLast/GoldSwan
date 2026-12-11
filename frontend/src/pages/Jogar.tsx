import { useEffect, useRef } from 'react'
import { Link, useSearchParams } from 'react-router'
import { BotMode } from '../components/play/BotMode'
import { FreeBoard } from '../components/play/FreeBoard'
import { PageHeader } from '../components/PageHeader'
import { DEFAULT_LEVEL, playLink, readPlayParams, type PlayMode } from '../play/params'

const TABS: [PlayMode, string][] = [
  ['free', 'Tabuleiro livre'],
  ['bot', 'Contra o bot'],
]

export function Jogar() {
  const [search, setSearch] = useSearchParams()
  const params = readPlayParams(search)
  const canonical: Record<string, string | null> = {
    mode: params.mode === 'bot' ? 'bot' : null,
    level: params.level !== DEFAULT_LEVEL ? String(params.level) : null,
    color: params.color !== 'white' ? params.color : null,
  }
  const isClean = (key: string, value: string | null) => {
    const asked = search.getAll(key)
    return value === null ? asked.length === 0 : asked.length === 1 && asked[0] === value
  }
  const clean = Object.entries(canonical).every(([key, value]) => isClean(key, value))
  useEffect(() => {
    if (clean) return
    setSearch(
      (current) => {
        const next = new URLSearchParams(current)
        for (const [key, value] of Object.entries(canonical)) {
          if (isClean(key, value)) continue
          next.delete(key)
          if (value !== null) next.set(key, value)
        }
        return next
      },
      { replace: true },
    )
  }, [clean, params.mode, params.level, params.color, setSearch])

  // Cada aba guarda o último endereço: alternar entre elas não perde a linha nem a configuração.
  const last = useRef<Record<PlayMode, string>>({ free: playLink({ mode: 'free' }), bot: playLink({ mode: 'bot' }) })
  last.current[params.mode] = playLink(params)

  return (
    <>
      <title>Jogar · Treinador</title>
      <PageHeader title="Jogar" subtitle="Mova as duas cores no tabuleiro livre ou jogue uma partida de treino contra o bot." />
      <nav className="view-tabs" aria-label="Modos de jogo">
        {TABS.map(([mode, label]) => (
          <Link
            key={mode}
            to={last.current[mode]}
            aria-current={params.mode === mode ? 'page' : undefined}
          >
            {label}
          </Link>
        ))}
      </nav>
      {params.mode === 'free' ? <FreeBoard params={params} /> : <BotMode params={params} />}
    </>
  )
}
