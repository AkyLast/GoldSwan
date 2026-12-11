import { useRef, type KeyboardEvent } from 'react'

export type ReviewTab = 'lance' | 'resumo'

export const REVIEW_TABS: { id: ReviewTab; label: string }[] = [
  { id: 'lance', label: 'Lance' },
  { id: 'resumo', label: 'Resumo' },
]

export function parseReviewTab(value: string | null): ReviewTab {
  return value === 'resumo' ? 'resumo' : 'lance'
}

interface ReviewTabsProps {
  tab: ReviewTab
  onChange: (tab: ReviewTab) => void
}

export function ReviewTabs({ tab, onChange }: ReviewTabsProps) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({})

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const index = REVIEW_TABS.findIndex((item) => item.id === tab)
    let next = index
    if (event.key === 'ArrowRight') next = (index + 1) % REVIEW_TABS.length
    else if (event.key === 'ArrowLeft') next = (index - 1 + REVIEW_TABS.length) % REVIEW_TABS.length
    else if (event.key === 'Home') next = 0
    else if (event.key === 'End') next = REVIEW_TABS.length - 1
    else return
    event.preventDefault()
    const target = REVIEW_TABS[next]
    onChange(target.id)
    refs.current[target.id]?.focus()
  }

  return (
    <>
      <div className="review-tabs" role="tablist" aria-label="Painel da revisão" onKeyDown={onKeyDown}>
        {REVIEW_TABS.map((item) => (
          <button
            key={item.id}
            ref={(element) => {
              refs.current[item.id] = element
            }}
            type="button"
            role="tab"
            id={`review-tab-${item.id}`}
            aria-selected={item.id === tab}
            aria-controls={`review-panel-${item.id}`}
            tabIndex={item.id === tab ? 0 : -1}
            className="review-tab"
            onClick={() => onChange(item.id)}
          >
            {item.label}
          </button>
        ))}
        <button
          type="button"
          role="tab"
          id="review-tab-linhas"
          className="review-tab"
          aria-selected="false"
          aria-disabled="true"
          aria-describedby="review-tab-linhas-note"
          tabIndex={-1}
          title="Disponível com a análise profunda das linhas."
          onClick={(event) => event.preventDefault()}
        >
          Linhas
        </button>
      </div>
      <span id="review-tab-linhas-note" className="visually-hidden">
        Disponível com a análise profunda das linhas.
      </span>
    </>
  )
}
