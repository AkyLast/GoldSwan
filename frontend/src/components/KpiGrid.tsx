// Props de apresentação: os valores chegam já formatados. Não é o formato da API.
export interface Kpi {
  label: string
  value: string
  note?: string
}

export function KpiCard({ label, value, note }: Kpi) {
  return (
    <li className="kpi">
      <span className="kpi-label">{label}</span>
      <span className="kpi-value">{value}</span>
      {note && <span className="kpi-note">{note}</span>}
    </li>
  )
}

export function KpiGrid({ items }: { items: Kpi[] }) {
  return (
    <ul className="kpi-grid" aria-label="Resumo">
      {items.map((kpi) => (
        <KpiCard key={kpi.label} {...kpi} />
      ))}
    </ul>
  )
}
