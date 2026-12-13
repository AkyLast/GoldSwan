// Entrega 2: mapa único das classes de lance, barra de avaliação, relógio e faixa de resultado.
import { readFileSync } from 'node:fs'
import { createRef } from 'react'
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { GameMove } from './api/types'
import { ARROW_OPACITY, PLAYED_ARROW_SHARE } from './components/Board'
import { ChartLegend, WinChart } from './components/WinChart'
import { ClassificationMark } from './components/ClassificationMark'
import { Clock } from './components/Clock'
import { EvalBar } from './components/EvalBar'
import { GameResultBanner } from './components/GameResultBanner'
import { MoveList } from './components/MoveList'
import { CLASS_INFO, CLASS_ORDER, classInfo, ERROR_CLASSES, NEUTRAL } from './classes'
import { CLASSIFICATIONS } from './chess'
import { formatClock, spokenClock } from './clock'
import { advantageText, flipEval, formatEval, winChanceFromCp, winPercent } from './evaluation'
import { END_REASON_TEXT, type EndReason } from './gameEnd'

const css = (name: string) => readFileSync(`${process.cwd()}/src/styles/${name}`, 'utf8')

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
  const f = (c: number) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
}
function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}
function token(name: string): string {
  const match = css('tokens.css').match(new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})`))
  if (!match) throw new Error(`token ${name} não encontrado`)
  return match[1]
}

function move(over: Partial<GameMove>): GameMove {
  return {
    ply: 1, move_number: 1, color: 'white', by_user: true, san: 'e4', uci: 'e2e4', fen_before: '', fen_after: '',
    phase: 'opening', eval_before: null, eval_after: null, best: null, win_chance_before: 50, win_chance_after: 50,
    win_chance_loss: 0, classification: null, user_win_chance_after: 50, ...over,
  }
}

describe('Mapa único das classes de lance', () => {
  it('tem as 8 classes, em ordem, com rótulo pt-BR, símbolo e forma próprios', () => {
    expect(CLASS_ORDER).toEqual(['brilliant', 'great', 'best', 'excellent', 'good', 'inaccuracy', 'mistake', 'blunder'])
    expect(CLASS_ORDER.map((id) => CLASS_INFO[id].label)).toEqual([
      'Brilhante', 'Ótimo', 'Melhor', 'Excelente', 'Bom', 'Imprecisão', 'Erro', 'Capivarada',
    ])
    // Nenhuma depende só de cor: símbolo e forma não se repetem.
    const symbols = CLASS_ORDER.map((id) => CLASS_INFO[id].symbol)
    expect(new Set(symbols).size).toBe(8)
    const shapes = CLASS_ORDER.map((id) => CLASS_INFO[id].shape)
    expect(new Set(shapes).size).toBe(8)
    for (const id of CLASS_ORDER) expect(CLASS_INFO[id].id).toBe(id)
  })

  it('as três classes atuais seguem com o mesmo símbolo e rótulo de sempre', () => {
    expect(CLASSIFICATIONS).toEqual({
      inaccuracy: { symbol: '?!', label: 'Imprecisão' },
      mistake: { symbol: '?', label: 'Erro' },
      blunder: { symbol: '??', label: 'Capivarada' },
    })
    expect(ERROR_CLASSES).toEqual(['inaccuracy', 'mistake', 'blunder'])
  })

  it('classe desconhecida, nula ou "toString" cai no neutro', () => {
    for (const value of ['capivara-azul', '', null, undefined, 'toString', '__proto__', 'constructor']) {
      expect(classInfo(value)).toBe(NEUTRAL)
    }
    expect(classInfo('brilliant')).toBe(CLASS_INFO.brilliant)
  })

  it('contraste >= 4,5:1 do texto de cada classe sobre o fundo da marca', () => {
    const surface = token('color-surface')
    const bg: Record<string, string> = { best: '#e6f0ea' }
    for (const id of ['brilliant', 'great', 'best', 'excellent', 'good', 'unknown']) {
      const fg = token(`color-class-${id}`)
      expect(contrast(fg, bg[id] ?? surface), id).toBeGreaterThanOrEqual(4.5)
    }
    expect(contrast(token('color-danger'), surface)).toBeGreaterThanOrEqual(4.5) // erro
    expect(contrast(token('color-on-primary'), token('color-danger'))).toBeGreaterThanOrEqual(4.5) // capivarada
    expect(contrast(token('color-text'), surface)).toBeGreaterThanOrEqual(4.5) // imprecisão
    // O fundo do "melhor" é o do tema, não um valor solto.
    expect(token('color-primary-soft').toLowerCase()).toBe('#e6f0ea')
  })

  it('cada classe do mapa tem CSS de marca e de gráfico', () => {
    const games = css('games.css')
    for (const id of [...CLASS_ORDER, 'unknown']) {
      expect(games, id).toContain(`.mark-${id}`)
      expect(games, id).toContain(`.chart-marker-${id}`)
    }
  })

  it('oportunidade perdida tem rótulo, símbolo, forma, cor e CSS próprios, fora das oito da legenda', () => {
    const info = classInfo('missed_opportunity')
    expect(info).toMatchObject({ id: 'missed_opportunity', label: 'Oportunidade perdida', symbol: '×', shape: 'cross' })
    const others = [...CLASS_ORDER].map((id) => CLASS_INFO[id])
    expect(others.map((other) => other.symbol)).not.toContain(info.symbol)
    expect(others.map((other) => other.shape)).not.toContain(info.shape)
    expect(css('tokens.css')).toMatch(/--color-class-missed_opportunity:/)
    expect(css('games.css')).toContain('.mark-missed_opportunity')
    expect(css('games.css')).toContain('.chart-marker-missed_opportunity')
  })

  it('ClassificationMark mostra a classe nova e uma desconhecida sem quebrar', () => {
    const { rerender } = render(<ClassificationMark classification="brilliant" showLabel />)
    expect(screen.getByText('Brilhante')).toBeInTheDocument()
    expect(document.querySelector('img.mark-seal-brilliant')).toHaveAttribute('title', 'Brilhante')
    expect(screen.queryByText('!!')).toBeNull()
    rerender(<ClassificationMark classification="coisa-nova" showLabel />)
    expect(screen.getByText(NEUTRAL.label)).toBeInTheDocument()
    expect(screen.getByText(NEUTRAL.symbol)).toHaveClass('mark-unknown')
    // A classe CSS nunca vem do texto da API.
    expect(document.querySelector('.mark-coisa-nova')).toBeNull()
  })

  it('MoveList usa a classe da etapa 9 quando existe, no título e na marca', () => {
    const moves = [move({ ply: 1, san: 'e4', classification: 'inaccuracy', move_class: 'missed_opportunity' })]
    render(<MoveList moves={moves} selectedPly={1} onSelect={() => {}} />)
    const button = screen.getByRole('button', { name: /e4/ })
    expect(button).toHaveAttribute('title', 'Oportunidade perdida')
    expect(button.querySelector('.mark-seal-missed_opportunity')).not.toBeNull()
  })

  it('MoveList usa o mapa e aceita classe desconhecida', () => {
    const moves = [
      move({ ply: 1, san: 'e4', classification: 'great' as never }),
      move({ ply: 2, color: 'black', san: 'c5', classification: 'nova-classe' as never }),
      move({ ply: 3, move_number: 2, san: 'Nf3', classification: 'mistake' }),
    ]
    render(<MoveList moves={moves} selectedPly={1} onSelect={() => {}} />)
    expect(screen.getByRole('button', { name: /e4.*Ótimo/ })).toHaveAttribute('title', 'Ótimo')
    expect(screen.getByRole('button', { name: /c5/ })).toHaveAttribute('title', NEUTRAL.label)
    expect(screen.getByRole('button', { name: /Nf3.*Erro/ })).toHaveAttribute('title', 'Erro')
  })

  it('WinChart marca só as classes marcadas, uma forma por classe, e não quebra com classe desconhecida', () => {
    const moves = ['brilliant', 'great', 'best', 'excellent', 'good', 'inaccuracy', 'mistake', 'blunder', 'nova'].map(
      (classification, i) =>
        move({ ply: i + 1, move_number: i + 1, classification: classification as never, user_win_chance_after: 40 + i }),
    )
    const { container } = render(<WinChart moves={moves} selectedPly={0} />)
    for (const id of ['brilliant', 'great', 'inaccuracy', 'mistake', 'blunder', 'unknown']) {
      expect(container.querySelector(`.chart-marker-${id}`), id).not.toBeNull()
    }
    for (const id of ['best', 'excellent', 'good']) expect(container.querySelector(`.chart-marker-${id}`), id).toBeNull()
    expect(container.querySelector('polygon.chart-marker-brilliant')).not.toBeNull() // hexágono
    expect(container.querySelector('rect.chart-marker-blunder')).not.toBeNull()
    expect(container.querySelector('path.chart-marker-mistake')).not.toBeNull()
    expect(container.querySelector('circle.chart-marker-unknown')).toHaveAttribute('r', '3')
  })

  it('a legenda completa desenha a forma de cada uma das oito classes', () => {
    const { container } = render(<ChartLegend classes={CLASS_ORDER} />)
    expect(container.querySelector('polygon.chart-marker-best')).not.toBeNull() // estrela
    expect(container.querySelector('circle.chart-marker-good')).toHaveAttribute('r', '3')
    expect(container.querySelector('circle.chart-marker-excellent')).toHaveAttribute('r', '5')
  })

  it('ChartLegend: por padrão só os erros; aceita a lista completa', () => {
    const { container, rerender } = render(<ChartLegend />)
    expect(container.querySelectorAll('li')).toHaveLength(3)
    rerender(<ChartLegend classes={CLASS_ORDER} />)
    expect(container.querySelectorAll('li')).toHaveLength(8)
    expect(screen.getByText('Brilhante')).toBeInTheDocument()
  })
})

describe('Avaliação (cálculos)', () => {
  it('formata centipeões e mate em pt-BR', () => {
    expect(formatEval({ cp: 60 })).toBe('+0,6')
    expect(formatEval({ cp: -120 })).toBe('-1,2')
    expect(formatEval({ cp: 0 })).toBe('0,0')
    expect(formatEval({ cp: 1034 })).toBe('+10,3')
    expect(formatEval({ mate: 5, cp: 999 })).toBe('M5')
    expect(formatEval({ mate: -3 })).toBe('-M3')
    expect(formatEval({})).toBeNull()
    expect(formatEval({ winPct: 56 })).toBeNull()
  })

  it('chance de vitória: mate decide, depois win_pct, depois cp', () => {
    expect(winPercent({ mate: 2, cp: -500, winPct: 3 })).toBe(100)
    expect(winPercent({ mate: -2 })).toBe(0)
    expect(winPercent({ cp: 60, winPct: 56 })).toBe(56)
    expect(winPercent({ cp: 0 })).toBe(50)
    expect(winPercent({ winPct: 140 })).toBe(100)
    expect(winPercent({})).toBeNull()
    expect(winChanceFromCp(60)).toBeCloseTo(55.5, 1)
  })

  it('o outro ponto de vista inverte sinal e chance', () => {
    expect(flipEval({ cp: 60, mate: null, winPct: 56 })).toEqual({ cp: -60, mate: null, winPct: 44 })
    expect(flipEval({ mate: 4 })).toEqual({ cp: undefined, mate: -4, winPct: undefined })
  })

  it('o texto de vantagem muda nos limites', () => {
    expect(advantageText(70)).toBe('você está bem melhor')
    expect(advantageText(55)).toBe('você está melhor')
    expect(advantageText(50)).toBe('posição equilibrada')
    expect(advantageText(35)).toBe('o adversário está bem melhor')
    expect(advantageText(40)).toBe('o adversário está melhor')
  })
})

describe('EvalBar', () => {
  it('mostra +0,6 e "chance de vitória 56%", com role meter e valores acessíveis', () => {
    render(<EvalBar orientation="white" cp={60} winPct={56} />)
    const meter = screen.getByRole('meter', { name: /Avaliação da posição/ })
    expect(meter).toHaveAttribute('aria-valuemin', '0')
    expect(meter).toHaveAttribute('aria-valuemax', '100')
    expect(meter).toHaveAttribute('aria-valuenow', '56')
    expect(meter.getAttribute('aria-valuetext')).toBe('você está melhor (+0,6), chance de vitória 56%')
    expect(meter.style.getPropertyValue('--eval-pct')).toBe('56%')
    expect(screen.getByText('+0,6')).toBeInTheDocument()
    expect(screen.getByText('chance de vitória 56%')).toBeInTheDocument()
  })

  it('o número fica do lado de quem está melhor (na cor do usuário ou na do adversário)', () => {
    const { rerender } = render(<EvalBar orientation="white" cp={200} />)
    expect(screen.getByText('+2,0')).toHaveClass('eval-bar-value-fill')
    rerender(<EvalBar orientation="white" cp={-200} />)
    expect(screen.getByText('-2,0')).toHaveClass('eval-bar-value-track')
  })

  it('mate a favor mostra M5 e enche a barra; mate contra mostra -M3 e esvazia', () => {
    const { rerender } = render(<EvalBar orientation="white" mate={5} />)
    expect(screen.getByText('M5')).toBeInTheDocument()
    expect(screen.getByRole('meter')).toHaveAttribute('aria-valuenow', '100')
    rerender(<EvalBar orientation="white" mate={-3} />)
    expect(screen.getByText('-M3')).toBeInTheDocument()
    expect(screen.getByRole('meter')).toHaveAttribute('aria-valuenow', '0')
  })

  it('a cor do usuário fica embaixo e o número é o dele (números pelas brancas, usuário de pretas)', () => {
    const { container } = render(<EvalBar orientation="black" cp={60} />)
    // As brancas estão melhor em +0,6; para quem joga de pretas é -0,6 e a chance cai abaixo de 50.
    expect(container.querySelector('.eval-bar')).toHaveClass('eval-bar-black')
    expect(screen.getByText('-0,6')).toBeInTheDocument()
    const now = Number(screen.getByRole('meter').getAttribute('aria-valuenow'))
    expect(now).toBeLessThan(50)
    expect(now).toBe(100 - Math.round(winChanceFromCp(60)))
    expect(screen.getByRole('meter').getAttribute('aria-valuetext')).toMatch(/^o adversário está melhor/)
  })

  it('"pov" diz de quem são os números recebidos', () => {
    render(<EvalBar orientation="black" pov="black" cp={60} winPct={56} />)
    expect(screen.getByText('+0,6')).toBeInTheDocument()
    expect(screen.getByRole('meter')).toHaveAttribute('aria-valuenow', '56')
  })

  it('só win_pct (sem cp) mostra a chance, sem número', () => {
    render(<EvalBar orientation="white" winPct={70} />)
    expect(screen.getByRole('meter')).toHaveAttribute('aria-valuenow', '70')
    expect(screen.queryByText(/^[+-]?\d/)).toBeNull()
    expect(screen.getByText('chance de vitória 70%')).toBeInTheDocument()
  })

  it('pendente: status acessível, sem valor inventado', () => {
    render(<EvalBar orientation="white" status="pending" cp={60} />)
    expect(screen.getByRole('status', { name: 'Avaliação da posição: calculando' })).toBeInTheDocument()
    expect(screen.queryByRole('meter')).toBeNull()
    expect(screen.getByText('Calculando…')).toBeInTheDocument()
    expect(screen.queryByText('+0,6')).toBeNull()
  })

  it('indisponível (status ou sem dados): imagem com rótulo e aviso escrito', () => {
    const { rerender } = render(<EvalBar orientation="white" status="unavailable" />)
    expect(screen.getByRole('img', { name: 'Avaliação da posição: indisponível' })).toBeInTheDocument()
    expect(screen.getByText('Sem avaliação')).toBeInTheDocument()
    rerender(<EvalBar orientation="white" />) // pronta, mas sem nenhum número
    expect(screen.getByRole('img', { name: /indisponível/ })).toBeInTheDocument()
    expect(screen.queryByRole('meter')).toBeNull()
  })

  it('showChance=false esconde o texto, mas o medidor continua dizendo tudo', () => {
    render(<EvalBar orientation="white" cp={0} showChance={false} />)
    expect(screen.queryByText(/chance de vitória/)).toBeNull()
    expect(screen.getByRole('meter').getAttribute('aria-valuetext')).toContain('chance de vitória 50%')
  })

  it('layout automático vira horizontal em tela estreita (regra de CSS) e os tokens do tema são usados', () => {
    const { container } = render(<EvalBar orientation="white" cp={0} layout="auto" />)
    expect(container.firstChild).toHaveClass('eval-bar-auto')
    const play = css('play.css')
    expect(play).toMatch(/@media \(max-width: 640px\)\s*{\s*\.eval-bar-auto/)
    expect(play).toContain('var(--color-eval-white)')
    expect(play).not.toMatch(/#[0-9a-fA-F]{3,6}\b/) // sem cores soltas: só tokens
  })

  it('o contraste do número nas duas cores da barra é >= 4,5:1', () => {
    const white = token('color-eval-white')
    const black = token('color-eval-black')
    expect(contrast(black, white)).toBeGreaterThanOrEqual(4.5)
    expect(contrast(white, black)).toBeGreaterThanOrEqual(4.5)
  })
})

describe('Clock', () => {
  it('formata o tempo', () => {
    expect(formatClock(272_000)).toBe('4:32')
    expect(formatClock(600_000)).toBe('10:00')
    expect(formatClock(3_723_000)).toBe('1:02:03')
    expect(formatClock(9_400)).toBe('0:09.4')
    expect(formatClock(59_999)).toBe('0:59')
    expect(formatClock(0)).toBe('0:00.0')
    expect(formatClock(-500)).toBe('0:00.0')
    expect(formatClock(Number.NaN)).toBe('0:00.0')
  })

  it('fala o tempo por extenso', () => {
    expect(spokenClock(272_000)).toBe('4 minutos e 32 segundos')
    expect(spokenClock(61_000)).toBe('1 minuto e 1 segundo')
    expect(spokenClock(3_600_000)).toBe('1 hora')
    expect(spokenClock(3_725_000)).toBe('1 hora, 2 minutos e 5 segundos')
    expect(spokenClock(0)).toBe('tempo esgotado')
  })

  it('timer com nome acessível, ativo e normal', () => {
    render(<Clock ms={272_000} label="Brancas" active />)
    const clock = screen.getByRole('timer')
    expect(clock).toHaveAttribute('aria-label', 'Brancas: 4 minutos e 32 segundos, correndo')
    expect(clock).toHaveClass('clock-normal', 'clock-active')
    expect(screen.getByText('4:32')).toBeInTheDocument()
    expect(screen.queryByText('pouco tempo')).toBeNull()
  })

  it('pouco tempo e tempo esgotado têm aviso escrito (não só cor)', () => {
    const { rerender } = render(<Clock ms={15_000} label="Você" />)
    expect(screen.getByRole('timer')).toHaveClass('clock-low')
    expect(screen.getByText('pouco tempo')).toBeInTheDocument()
    expect(screen.getByRole('timer')).toHaveAttribute('aria-label', 'Você: 15 segundos')
    rerender(<Clock ms={0} label="Você" active />)
    expect(screen.getByRole('timer')).toHaveClass('clock-expired')
    expect(screen.getByText('tempo esgotado', { selector: '.clock-flag' })).toBeInTheDocument()
    expect(screen.getByRole('timer')).toHaveAttribute('aria-label', 'Você: tempo esgotado')
  })

  it('o limite de pouco tempo é configurável', () => {
    render(<Clock ms={25_000} label="Bot" lowMs={30_000} />)
    expect(screen.getByRole('timer')).toHaveClass('clock-low')
  })
})

describe('GameResultBanner', () => {
  it.each([
    ['win', 'checkmate', 'Você venceu', 'por xeque-mate', '✓'],
    ['loss', 'timeout', 'Você perdeu', 'por tempo esgotado', '✗'],
    ['draw', 'stalemate', 'Empate', 'por afogamento', '='],
    ['draw', 'threefold', 'Empate', 'por repetição tripla', '='],
    ['draw', 'fifty_moves', 'Empate', 'pela regra dos 50 lances', '='],
    ['draw', 'insufficient_material', 'Empate', 'por material insuficiente', '='],
    ['loss', 'resignation', 'Você perdeu', 'por desistência', '✗'],
    ['draw', 'agreement', 'Empate', 'por acordo', '='],
    ['draw', 'timeout_draw', 'Empate', 'por tempo esgotado, sem material de mate do outro lado', '='],
  ] as const)('%s por %s', (outcome, reason, title, text, symbol) => {
    const { container } = render(<GameResultBanner outcome={outcome} reason={reason} />)
    const banner = container.querySelector('.result-banner')!
    expect(banner).not.toHaveAttribute('role')
    expect(screen.queryByRole('status')).toBeNull()
    expect(banner).toHaveClass(`result-banner-${outcome}`)
    expect(screen.getByRole('heading', { name: new RegExp(`${title}.*${text}`) })).toBeInTheDocument()
    expect(banner.querySelector('.result-banner-symbol')).toHaveTextContent(symbol)
    expect(banner.querySelector('.result-banner-symbol')).toHaveAttribute('aria-hidden', 'true')
  })

  it('todos os motivos têm texto', () => {
    const reasons = Object.keys(END_REASON_TEXT) as EndReason[]
    expect(reasons).toHaveLength(9)
    for (const reason of reasons) expect(END_REASON_TEXT[reason]).toMatch(/^p(or|ela)/)
  })

  it('mostra os botões recebidos e deixa levar o foco ao título', () => {
    const ref = createRef<HTMLHeadingElement>()
    const onNew = vi.fn()
    render(
      <GameResultBanner outcome="win" reason="checkmate" headingRef={ref}>
        <button type="button" onClick={onNew}>
          Nova partida
        </button>
      </GameResultBanner>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Nova partida' }))
    expect(onNew).toHaveBeenCalled()
    ref.current!.focus()
    expect(screen.getByRole('heading')).toHaveFocus()
    expect(screen.getByRole('heading')).toHaveAttribute('tabindex', '-1')
  })

  it('sem botões não cria a linha de ações', () => {
    const { container } = render(<GameResultBanner outcome="win" reason="checkmate" />)
    expect(container.querySelector('.button-row')).toBeNull()
  })
})

describe('esqueletos de carregamento', () => {
  it('usam a cor de trilho, param com movimento reduzido e reservam altura', () => {
    const loading = css('loading.css')
    expect(loading).toMatch(/\.skeleton\s*\{[^}]*background:\s*var\(--color-skeleton\)/)
    expect(loading).toMatch(/prefers-reduced-motion:\s*reduce\)\s*\{\s*\.skeleton\s*\{\s*animation:\s*none/)
    expect(loading).toMatch(/\.skeleton-row\s*\{\s*height:\s*\d+px/)
    expect(loading).toMatch(/\.skeleton-board[^{]*\{[^}]*aspect-ratio:\s*1/)
  })
})

describe('Selo de classe no tabuleiro', () => {
  it('o contorno do selo passa de 3:1 sobre as duas cores de casa e o texto passa de 4,5:1 sobre o fundo branco', () => {
    for (const square of ['color-board-light', 'color-board-dark']) {
      expect(contrast(token('color-text'), token(square))).toBeGreaterThanOrEqual(3)
    }
    for (const id of ['brilliant', 'great', 'best', 'excellent', 'good']) {
      expect(contrast(token(`color-class-${id}`), token('color-surface'))).toBeGreaterThanOrEqual(4.5)
    }
    expect(contrast(token('color-danger'), token('color-surface'))).toBeGreaterThanOrEqual(4.5)
    expect(css('games.css')).toMatch(/\.board-badge \.mark\s*\{[^}]*box-shadow:\s*0 0 0 1\.5px var\(--color-text\)/)
  })

  it('o selo não captura o clique da casa e os erros usam a cor de aviso e de perigo', () => {
    expect(css('games.css')).toMatch(/\.board-badge\s*\{[^}]*pointer-events:\s*none/)
    const tokens = css('tokens.css')
    expect(tokens).toMatch(/--color-class-inaccuracy:\s*var\(--color-warning\)/)
    expect(tokens).toMatch(/--color-class-mistake:\s*var\(--color-danger\)/)
    expect(tokens).toMatch(/--color-class-blunder:\s*var\(--color-danger\)/)
    expect(tokens).toMatch(/--color-arrow-best:\s*var\(--color-primary-strong\)/)
    expect(tokens).toMatch(/--color-arrow-bad:\s*var\(--color-danger\)/)
  })

  it('a seta dos lances mais jogados passa de 3:1 sobre casa clara e escura com a opacidade das setas azuis', () => {
    const alpha = (ARROW_OPACITY * PLAYED_ARROW_SHARE) / 100
    expect(alpha).toBeLessThan(0.77)
    const channels = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16))
    const over = (arrow: string, square: string) =>
      '#' + channels(arrow).map((value, i) => Math.round(alpha * value + (1 - alpha) * channels(square)[i]).toString(16).padStart(2, '0')).join('')
    for (const square of ['color-board-light', 'color-board-dark']) {
      expect(contrast(over(token('color-arrow-played'), token(square)), token(square)), square).toBeGreaterThanOrEqual(3)
    }
  })

  it('toda classe tem variável de cor própria', () => {
    const tokens = css('tokens.css')
    for (const id of CLASS_ORDER) expect(tokens).toMatch(new RegExp(`--color-class-${id}:`))
  })
})

describe('Barra de avaliação: estados e contraste', () => {
  it('sem avaliação a barra é neutra, uma cor só, sem a cor escura de um lado', () => {
    const play = css('play.css')
    expect(play).toMatch(/\.eval-bar-neutral\s*\{\s*background-color:\s*var\(--color-track\)/)
    const { container } = render(<EvalBar orientation="white" status="unavailable" />)
    expect(container.querySelector('.eval-bar')).toHaveClass('eval-bar-neutral')
    expect(container.querySelector('.eval-bar-fill')).toBeNull()
  })

  it('a metade clara tem contorno escuro: aparece sobre o fundo claro do tema', () => {
    expect(css('play.css')).toMatch(/\.eval-bar\s*\{[^}]*border:\s*2px solid var\(--color-eval-black\)/)
    expect(contrast(token('color-eval-black'), token('color-bg'))).toBeGreaterThanOrEqual(3)
    expect(contrast(token('color-eval-white'), token('color-eval-black'))).toBeGreaterThanOrEqual(3)
  })
})

describe('Resumo da revisão: estilo', () => {
  it('a tabela de contagem não tem largura mínima (cabe em 320 px) e as setas do gráfico têm área', () => {
    expect(css('games.css')).toMatch(/\.class-counts\s*\{\s*min-width:\s*0/)
    expect(css('games.css')).toMatch(/\.chart-area\s*\{[^}]*fill:\s*color-mix/)
  })
})
