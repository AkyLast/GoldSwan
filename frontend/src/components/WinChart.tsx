import { memo, useEffect, useMemo, useRef, useState, type MouseEvent } from 'react'
import type { GameMove } from '../api/types'
import { notation } from '../chess'
import { classInfo, markClassOf, ERROR_CLASSES, type ClassId } from '../classes'
import { useStableCallback } from '../hooks/useStableCallback'
import { oneDecimal } from '../numbers'

const HEIGHT = 140
// A margem esquerda deixa o marcador do ply 0 (raio 7) fora do rótulo "50%" do eixo.
const PAD = { top: 8, right: 8, bottom: 8, left: 44 }

interface WinChartProps {
  moves: GameMove[]
  /** Lance marcado (0 = posição inicial). */
  selectedPly: number
  /** Com esta função o gráfico é clicável. */
  onSelect?: (ply: number) => void
}

function describe(moves: GameMove[], ply: number): string {
  const move = moves[ply - 1]
  if (!move) return 'Posição inicial'
  const mark = markClassOf(move) ? `, ${classInfo(markClassOf(move)).label}` : ''
  const chance =
    move.user_win_chance_after === null
      ? ''
      : `: sua chance ${oneDecimal(move.user_win_chance_after)}%`
  return `${notation(move)}${mark}${chance}`
}

const plotWidthOf = (width: number) => Math.max(1, width - PAD.left - PAD.right)
const chartX = (ply: number, last: number, width: number) => PAD.left + (last ? (ply / last) * plotWidthOf(width) : 0)
const chartY = (chance: number) => PAD.top + (1 - chance / 100) * (HEIGHT - PAD.top - PAD.bottom)

/** Chance de vitória do usuário depois de cada lance, com os erros dele marcados. */
export function WinChart({ moves, selectedPly, onSelect }: WinChartProps) {
  const ref = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(360)
  const [hover, setHover] = useState<number | null>(null)

  useEffect(() => {
    const element = ref.current
    if (!element || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width || 360))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  const last = moves.length
  const plotWidth = plotWidthOf(width)
  const x = (ply: number) => chartX(ply, last, width)
  const y = chartY

  // O ponto 0 é a posição inicial, desenhada em 50.
  const values = useMemo(() => [50, ...moves.map((m) => m.user_win_chance_after)], [moves])

  const plyAt = (event: MouseEvent<SVGSVGElement>) => {
    const left = event.currentTarget.getBoundingClientRect().left
    const ratio = (event.clientX - left - PAD.left) / plotWidth
    return Math.min(last, Math.max(0, Math.round(ratio * last)))
  }

  const selectedValue = values[selectedPly]
  const hoverValue = hover === null ? null : values[hover]

  const interactive = onSelect
    ? {
        role: 'slider',
        tabIndex: 0,
        'aria-valuemin': 0,
        'aria-valuemax': last,
        'aria-valuenow': selectedPly,
        'aria-valuetext': describe(moves, selectedPly),
        'aria-label': 'Sua chance de vitória ao longo da partida',
      }
    : {
        role: 'img',
        'aria-label': `Sua chance de vitória ao longo da partida. Marcado: ${describe(moves, selectedPly)}`,
      }

  return (
    <div className="chart" ref={ref}>
      <svg
        width="100%"
        height={HEIGHT}
        viewBox={`0 0 ${width} ${HEIGHT}`}
        className={onSelect ? 'chart-clickable' : undefined}
        onClick={onSelect ? (e) => onSelect(plyAt(e)) : undefined}
        onMouseMove={(e) => setHover(plyAt(e))}
        onMouseLeave={() => setHover(null)}
        {...interactive}
      >
        <Grid width={width} />

        {selectedValue !== null && selectedValue !== undefined && (
          <line x1={x(selectedPly)} x2={x(selectedPly)} y1={PAD.top} y2={HEIGHT - PAD.bottom} className="chart-cursor" />
        )}
        {hover !== null && (
          <line x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={HEIGHT - PAD.bottom} className="chart-hover" />
        )}

        <Series moves={moves} width={width} />

        {selectedValue !== null && selectedValue !== undefined && (
          <circle cx={x(selectedPly)} cy={y(selectedValue)} r={7} className="chart-selected" />
        )}
      </svg>

      {hover !== null && hoverValue !== undefined && (
        <div
          className="chart-tooltip"
          aria-hidden="true"
          // Do lado de dentro, para não sair do gráfico.
          style={x(hover) < width / 2 ? { left: x(hover) + 8 } : { right: width - x(hover) + 8 }}
        >
          {describe(moves, hover)}
        </div>
      )}
    </div>
  )
}

const Grid = memo(function Grid({ width }: { width: number }) {
  return [100, 50, 0].map((value) => (
    <g key={value} aria-hidden="true">
      <line
        x1={PAD.left}
        x2={width - PAD.right}
        y1={chartY(value)}
        y2={chartY(value)}
        className={value === 50 ? 'chart-middle' : 'chart-grid'}
      />
      <text x={PAD.left - 10} y={chartY(value) + 4} textAnchor="end" className="chart-axis">
        {value}%
      </text>
    </g>
  ))
})

const Series = memo(function Series({ moves, width }: { moves: GameMove[]; width: number }) {
  const last = moves.length
  const x = (ply: number) => chartX(ply, last, width)
  const points = [50, ...moves.map((m) => m.user_win_chance_after)]
    .flatMap((v, ply) => (v === null ? [] : [`${x(ply)},${chartY(v)}`]))
    .join(' ')
  return (
    <>
      {points && (
        <polygon
          points={`${PAD.left},${chartY(0)} ${points} ${x(last)},${chartY(0)}`}
          className="chart-area"
          aria-hidden="true"
        />
      )}
      <polyline points={points} className="chart-line" />

      {moves.map(
        (move) =>
          move.by_user &&
          markClassOf(move) &&
          move.user_win_chance_after !== null && (
            <Marker
              key={move.ply}
              classification={markClassOf(move)!}
              cx={x(move.ply)}
              cy={chartY(move.user_win_chance_after)}
            />
          ),
      )}
    </>
  )
})

// Cada classe tem uma forma própria (do mapa único): o gráfico não depende só de cor.
function Marker({ classification, cx, cy }: { classification: string; cx: number; cy: number }) {
  const { id, shape } = classInfo(classification)
  const className = `chart-marker chart-marker-${id}`
  switch (shape) {
    case 'ring':
      return <circle cx={cx} cy={cy} r={4} className={className} />
    case 'diamond':
      return <path d={`M${cx} ${cy - 6}l6 6-6 6-6-6z`} className={className} />
    case 'square':
      return <rect x={cx - 5} y={cy - 5} width={10} height={10} className={className} />
    case 'hex':
      return (
        <polygon
          points={`${cx - 6},${cy} ${cx - 3},${cy - 5.2} ${cx + 3},${cy - 5.2} ${cx + 6},${cy} ${cx + 3},${cy + 5.2} ${cx - 3},${cy + 5.2}`}
          className={className}
        />
      )
    case 'triangle':
      return <path d={`M${cx} ${cy - 6}L${cx + 6} ${cy + 5}L${cx - 6} ${cy + 5}z`} className={className} />
    case 'star':
      return <polygon points={starPoints(cx, cy)} className={className} />
    case 'circle':
      return <circle cx={cx} cy={cy} r={5} className={className} />
    case 'cross':
      return <path d={`M${cx - 5} ${cy - 5}l10 10M${cx + 5} ${cy - 5}l-10 10`} className={className} />
    default:
      return <circle cx={cx} cy={cy} r={3} className={className} />
  }
}

function starPoints(cx: number, cy: number): string {
  return Array.from({ length: 10 }, (_, i) => {
    const radius = i % 2 === 0 ? 7 : 3
    const angle = (Math.PI / 5) * i - Math.PI / 2
    return `${(cx + radius * Math.cos(angle)).toFixed(2)},${(cy + radius * Math.sin(angle)).toFixed(2)}`
  }).join(' ')
}

/** Legenda das marcas; por padrão só as três que os dados atuais trazem. */
export const ChartLegend = memo(function ChartLegend({ classes = ERROR_CLASSES }: { classes?: ClassId[] }) {
  return (
    <ul className="chart-legend" aria-label="Marcas dos seus lances no gráfico">
      {classes.map((classification) => (
        <li key={classification}>
          <svg width="14" height="14" aria-hidden="true">
            <Marker classification={classification} cx={7} cy={7} />
          </svg>
          {classInfo(classification).label}
        </li>
      ))}
    </ul>
  )
})

/** O mesmo gráfico em lista: uma linha por lance marcado, para quem não enxerga o desenho. */
export function ChartList({ moves, selectedPly, onSelect }: WinChartProps) {
  const marked = useMemo(() => moves.filter((m) => m.by_user && markClassOf(m)), [moves])
  const select = useStableCallback((ply: number) => onSelect?.(ply))
  if (marked.length === 0) return <p className="support">Nenhum dos seus lances foi marcado.</p>
  return (
    <ul className="chart-items" aria-label="Seus lances marcados">
      {marked.map((move) => (
        <ChartItem key={move.ply} moves={moves} ply={move.ply} current={move.ply === selectedPly} onSelect={select} />
      ))}
    </ul>
  )
}

interface ChartItemProps {
  moves: GameMove[]
  ply: number
  current: boolean
  onSelect: (ply: number) => void
}

const ChartItem = memo(function ChartItem({ moves, ply, current, onSelect }: ChartItemProps) {
  return (
    <li>
      <button
        type="button"
        className="button button-secondary"
        aria-current={current ? 'step' : undefined}
        onClick={() => onSelect(ply)}
      >
        {describe(moves, ply)}
      </button>
    </li>
  )
})
