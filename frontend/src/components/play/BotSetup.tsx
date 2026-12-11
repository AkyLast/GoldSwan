import { useRef } from 'react'
import { useNavigate } from 'react-router'
import { BOTS_UNAVAILABLE, type BotPlayer } from '../../play/bot'
import {
  CLOCK_PRESETS,
  clockKey,
  clockLabel,
  LEVELS,
  levelLabel,
  levelPersonality,
  parseClock,
  playLink,
  type ColorChoice,
  type PlayParams,
} from '../../play/params'
import { Card } from '../Card'
import { Icon } from '../Icon'
import { Notice } from '../Notice'

interface Props {
  params: PlayParams
  bot: BotPlayer
  onStart: () => void
}

const COLOR_OPTIONS: { value: ColorChoice; label: string }[] = [
  { value: 'white', label: 'Brancas' },
  { value: 'random', label: 'Sorteio' },
  { value: 'black', label: 'Pretas' },
]

/** Preparo da partida contra o bot. A configuração fica na URL; o botão Jogar explica quando o bot não está disponível. */
export function BotSetup({ params, bot, onStart }: Props) {
  const navigate = useNavigate()
  const notice = useRef<HTMLDivElement>(null)
  const update = (change: Partial<PlayParams>) => navigate(playLink({ ...params, ...change, mode: 'bot' }), { replace: true })

  function start() {
    if (!bot.available) {
      notice.current?.focus()
      return
    }
    onStart()
  }

  const training = [
    { key: 'undo', label: 'Desfazer lance', help: 'Volta o seu último lance (e a resposta do bot).' },
    { key: 'hint', label: 'Pedir dica', help: 'Mostra um lance sugerido na sua vez.' },
    { key: 'eval', label: 'Mostrar a avaliação', help: 'Barra de avaliação ao lado do tabuleiro.' },
  ] as const

  return (
    <Card title="Preparar a partida">
      <p className="muted">
        Os níveis são aproximados: a escala do motor não é a do Chess.com, por isso cada um aparece como “nível aprox.”.
      </p>
      {!bot.available && (
        <div id="play-blocked">
          <Notice title={BOTS_UNAVAILABLE} focusRef={notice} />
        </div>
      )}
      {bot.id === 'test' && (
        <p className="support" role="note">
          {bot.label}: {bot.note}
        </p>
      )}

      <fieldset className="level-group">
        <legend>Nível do bot</legend>
        <div className="level-cards">
          {LEVELS.map((level) => {
            const id = `level-${level}`
            const selected = params.level === level
            return (
              <label key={level} className={selected ? 'level-card level-card-selected' : 'level-card'}>
                <input
                  type="radio"
                  name="play-level"
                  value={String(level)}
                  checked={selected}
                  aria-labelledby={`${id}-title`}
                  aria-describedby={`${id}-text`}
                  onChange={() => update({ level })}
                />
                <span id={`${id}-title`} className="level-title">
                  {levelLabel(level)}
                  {selected && <Icon name="check" size={16} />}
                </span>
                <span id={`${id}-text`} className="level-text">
                  {levelPersonality(level)}
                </span>
              </label>
            )
          })}
        </div>
      </fieldset>

      <fieldset className="segmented-group">
        <legend>Sua cor</legend>
        <div className="segmented">
          {COLOR_OPTIONS.map((option) => (
            <label key={option.value} className="segment">
              <input
                type="radio"
                name="play-color"
                value={option.value}
                checked={params.color === option.value}
                onChange={() => update({ color: option.value })}
              />
              <span>{option.label}</span>
            </label>
          ))}
        </div>
      </fieldset>

      <div className="filters">
        <label className="field">
          Relógio
          <select
            value={params.clock ? clockKey(params.clock) : 'none'}
            onChange={(event) => update({ clock: event.target.value === 'none' ? null : parseClock(event.target.value) })}
          >
            <option value="none">Sem relógio</option>
            {/* Um relógio fora da lista (vindo de um link) continua selecionável. */}
            {params.clock && !CLOCK_PRESETS.some((preset) => clockKey(preset) === clockKey(params.clock!)) && (
              <option value={clockKey(params.clock)}>{clockLabel(params.clock)}</option>
            )}
            {CLOCK_PRESETS.map((preset) => (
              <option key={clockKey(preset)} value={clockKey(preset)}>
                {clockLabel(preset)}
              </option>
            ))}
          </select>
        </label>
      </div>

      <fieldset className="choice-group">
        <legend>Opções de treino</legend>
        {training.map(({ key, label, help }) => {
          const supported = bot.capabilities[key]
          return (
            <label key={key} className="choice">
              <input
                type="checkbox"
                checked={supported && params[key]}
                aria-disabled={!supported}
                aria-describedby={`train-${key}`}
                onChange={(event) => {
                  if (supported) update({ [key]: event.target.checked })
                }}
              />
              <span>
                {label}
                <span id={`train-${key}`} className="support choice-help">
                  {help}
                </span>
              </span>
            </label>
          )
        })}
        <p className="support">Em modo treino a partida não grava nada nem conta para as estatísticas.</p>
      </fieldset>

      <div className="button-row">
        <button type="button" className="button" aria-disabled={!bot.available} aria-describedby={!bot.available ? 'play-blocked' : undefined} onClick={start}>
          Jogar
        </button>
      </div>
    </Card>
  )
}
