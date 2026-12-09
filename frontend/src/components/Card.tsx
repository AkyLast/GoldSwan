import { useId, type ReactNode, type Ref } from 'react'

export function Card({
  title,
  children,
  headingRef,
}: {
  title: string
  children: ReactNode
  /** Com ele o título pode receber foco por código (tabIndex -1), ex.: ao mostrar um resultado. */
  headingRef?: Ref<HTMLHeadingElement>
}) {
  const titleId = useId()
  return (
    <section className="card" aria-labelledby={titleId}>
      <h2 id={titleId} ref={headingRef} tabIndex={headingRef ? -1 : undefined}>
        {title}
      </h2>
      {children}
    </section>
  )
}
