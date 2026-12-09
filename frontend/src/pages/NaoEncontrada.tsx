import { Link } from 'react-router'
import { PageHeader } from '../components/PageHeader'

/** Rota que não existe: avisa em vez de levar calado ao Painel. */
export function NaoEncontrada() {
  return (
    <>
      <title>Página não encontrada · Treinador</title>
      <PageHeader title="Página não encontrada" />
      <div className="card notice notice-info">
        <p>O endereço não existe. Confira se digitou certo ou volte ao início.</p>
        <Link className="button button-secondary" to="/">
          Ir para o Painel
        </Link>
      </div>
    </>
  )
}
