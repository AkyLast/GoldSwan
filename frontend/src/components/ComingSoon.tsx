import { PageHeader } from './PageHeader'

export function ComingSoon({ title, description }: { title: string; description: string }) {
  return (
    <>
      <title>{`${title} · Treinador`}</title>
      <PageHeader title={title} />
      <div className="card coming-soon">
        <span className="badge">Em breve</span>
        <p>{description}</p>
      </div>
    </>
  )
}
