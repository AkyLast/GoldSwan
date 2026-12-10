// Texto do relógio de xadrez.

/** "4:32", "0:09.4" (com décimos abaixo de 10 s), "1:02:03". Nunca negativo. */
export function formatClock(ms: number): string {
  const total = Math.max(0, Math.floor(Number.isFinite(ms) ? ms : 0))
  if (total < 10_000) {
    const seconds = Math.floor(total / 1000)
    const tenths = Math.floor((total % 1000) / 100)
    return `0:0${seconds}.${tenths}`
  }
  const seconds = Math.floor(total / 1000)
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  const s = seconds % 60
  const pad = (n: number) => String(n).padStart(2, '0')
  return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`
}

/** "4 minutos e 32 segundos", para o leitor de tela. */
export function spokenClock(ms: number): string {
  const seconds = Math.max(0, Math.floor((Number.isFinite(ms) ? ms : 0) / 1000))
  if (seconds === 0) return 'tempo esgotado'
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  const s = seconds % 60
  const part = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`
  const parts = [
    ...(h ? [part(h, 'hora', 'horas')] : []),
    ...(m ? [part(m, 'minuto', 'minutos')] : []),
    ...(s ? [part(s, 'segundo', 'segundos')] : []),
  ]
  return parts.length > 1 ? `${parts.slice(0, -1).join(', ')} e ${parts.at(-1)}` : parts[0]
}
