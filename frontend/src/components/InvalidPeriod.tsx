import { Notice } from './Notice'

/** No lugar dos resultados quando os campos "De" e "Até" estão trocados. */
export function InvalidPeriod() {
  return (
    <Notice title="Período inválido">
      <p>A data em “De” é depois da data em “Até”. Ajuste as datas para ver os resultados.</p>
    </Notice>
  )
}
