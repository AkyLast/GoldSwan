import type { Color, ErrorStats, MoveErrors, Phase } from '../api/types'
import { formatNumber } from '../format'
import { Card } from './Card'
import { Loading } from './Loading'

const PHASES: { value: Phase; label: string }[] = [
  { value: 'opening', label: 'Abertura' },
  { value: 'middlegame', label: 'Meio de jogo' },
  { value: 'endgame', label: 'Final' },
]

interface PhaseErrorsProps {
  errors: ErrorStats | null
  requestError: string | null
  onReload: () => void
  /** Filtro de cor ativo no Painel: a API não separa as fases por cor. */
  color?: Color
}

export function PhaseErrors({ errors, requestError, onReload, color }: PhaseErrorsProps) {
  return (
    <Card title="Erros por fase">
      {requestError && (
        <>
          <p className="text-danger" role="status">
            {requestError}
          </p>
          <div>
            <button type="button" className="button button-secondary" onClick={onReload}>
              Recarregar erros
            </button>
          </div>
        </>
      )}

      {!errors && !requestError && <Loading label="Carregando os erros por fase…" variant="cards" />}

      {errors && (
        <>
          <p className="muted">
            Analisadas {formatNumber(errors.analyzed_games)} de {formatNumber(errors.total_games)}{' '}
            partidas.
            {errors.failed_games > 0 && ` Com falha na análise: ${errors.failed_games}.`}
            {color && ' As fases e o total consideram as duas cores.'}
          </p>

          {errors.analyzed_games === 0 ? (
            <p className="empty">Analise partidas para ver onde você mais erra.</p>
          ) : (
            <>
              <div className="table-scroll" role="region" aria-label="Tabela de erros" tabIndex={0}>
                <table className="data-table phase-table">
                  <caption className="visually-hidden">
                    Imprecisões, erros e capivaradas por fase da partida
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">Fase</th>
                      <th scope="col">Imprecisões</th>
                      <th scope="col">Erros</th>
                      <th scope="col">Capivaradas</th>
                    </tr>
                  </thead>
                  <tbody>
                    {PHASES.map(({ value, label }) => (
                      <Row key={value} label={label} record={errors.by_phase[value]} />
                    ))}
                  </tbody>
                  <tfoot>
                    <Row label="Total" record={errors.overall} />
                  </tfoot>
                </table>
              </div>
              <p className="support">
                Total e média por partida analisada. Perda de chance de vitória, em pontos:
                imprecisão a partir de {formatNumber(errors.thresholds.inaccuracy)}, erro a partir
                de {formatNumber(errors.thresholds.mistake)}, capivarada a partir de{' '}
                {formatNumber(errors.thresholds.blunder)}.
              </p>
            </>
          )}
        </>
      )}
    </Card>
  )
}

function Row({ label, record }: { label: string; record: MoveErrors }) {
  return (
    <tr>
      <th scope="row">{label}</th>
      {[record.inaccuracies, record.mistakes, record.blunders].map(({ count, per_game }, index) => (
        <td key={index}>
          <span className="cell-count">{formatNumber(count)}</span>
          {per_game !== null && (
            <span className="support cell-rate">{formatNumber(per_game)} por partida</span>
          )}
        </td>
      ))}
    </tr>
  )
}
