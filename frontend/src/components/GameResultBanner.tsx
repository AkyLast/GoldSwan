import type { ReactNode, Ref } from 'react'
import type { Result } from '../api/types'
import { END_REASON_TEXT, OUTCOME_SYMBOL, OUTCOME_TITLE, type EndReason } from '../gameEnd'

interface Props {
  /** Resultado do ponto de vista do usuário. */
  outcome: Result
  reason: EndReason
  /** Botões (nova partida, revisar...). */
  children?: ReactNode
  /** Para levar o foco ao resultado quando a partida termina. */
  headingRef?: Ref<HTMLHeadingElement>
}

/** Faixa de fim de partida: resultado e motivo por extenso, com o símbolo ao lado da cor. */
export function GameResultBanner({ outcome, reason, children, headingRef }: Props) {
  return (
    <section className={`card result-banner result-banner-${outcome}`} aria-labelledby="result-banner-title">
      <h2 id="result-banner-title" ref={headingRef} tabIndex={-1}>
        <span className="result-banner-symbol" aria-hidden="true">
          {OUTCOME_SYMBOL[outcome]}
        </span>{' '}
        {OUTCOME_TITLE[outcome]}{' '}
        <span className="result-banner-reason">{END_REASON_TEXT[reason]}</span>
      </h2>
      {children && <div className="button-row">{children}</div>}
    </section>
  )
}
