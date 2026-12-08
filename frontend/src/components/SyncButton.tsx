interface SyncButtonProps {
  /** Sem esta função o botão fica desabilitado. */
  onSync?: () => void
  syncing?: boolean
}

export function SyncButton({ onSync, syncing = false }: SyncButtonProps) {
  return (
    <button type="button" className="button" onClick={onSync} disabled={!onSync || syncing}>
      {syncing ? 'Sincronizando…' : 'Sincronizar partidas'}
    </button>
  )
}
