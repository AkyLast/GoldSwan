import type { ReactNode } from 'react'

interface NoticeProps {
  title: string
  /** 'danger' é anunciado na hora pelos leitores de tela. */
  tone?: 'info' | 'danger'
  children?: ReactNode
}

export function Notice({ title, tone = 'info', children }: NoticeProps) {
  return (
    <div className={`card notice notice-${tone}`} role={tone === 'danger' ? 'alert' : 'status'}>
      <p className="notice-title">{title}</p>
      {children}
    </div>
  )
}
