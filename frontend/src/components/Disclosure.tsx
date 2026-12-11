import { useState, type ReactNode } from 'react'
import { Icon } from './Icon'

interface DisclosureProps {
  summary: string
  className?: string
  children: ReactNode
}

export function Disclosure({ summary, className = '', children }: DisclosureProps) {
  const [open, setOpen] = useState(false)
  return (
    <details
      className={`disclosure ${className}`.trim()}
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary aria-expanded={open}>
        <Icon name="chevron-right" size={16} className="disclosure-icon" />
        {summary}
      </summary>
      {children}
    </details>
  )
}
