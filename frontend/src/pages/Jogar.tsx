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
  const asked = search.getAll('level')
  const levelIsClean = asked.length === 0 || (asked.length === 1 && asked[0] === String(params.level))
  useEffect(() => {
    if (levelIsClean) return
    setSearch(
      (current) => {
        const next = new URLSearchParams(current)
        next.delete('level')
        if (params.level !== DEFAULT_LEVEL) next.set('level', String(params.level))
        return next
      },
      { replace: true },
    )
  }, [levelIsClean, params.level, setSearch])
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
