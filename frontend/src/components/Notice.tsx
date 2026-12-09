import type { ReactNode, Ref } from 'react'

interface NoticeProps {
  title: string
  /** 'danger' é anunciado na hora pelos leitores de tela. */
  tone?: 'info' | 'danger'
  children?: ReactNode
  /** Com ele o aviso pode receber foco por código (tabIndex -1), ex.: depois de uma ação. */
  focusRef?: Ref<HTMLDivElement>
}

export function Notice({ title, tone = 'info', children, focusRef }: NoticeProps) {
  return (
    <div
      className={`card notice notice-${tone}`}
      role={tone === 'danger' ? 'alert' : 'status'}
      ref={focusRef}
      tabIndex={focusRef ? -1 : undefined}
    >
      <p className="notice-title">{title}</p>
      {children}
    </div>
  )
}
