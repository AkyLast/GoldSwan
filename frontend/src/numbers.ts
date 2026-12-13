const number = (options?: Intl.NumberFormatOptions) => new Intl.NumberFormat('pt-BR', options)

const plain = number()
const oneDecimalFixed = number({ minimumFractionDigits: 1, maximumFractionDigits: 1 })
const oneDecimalMax = number({ maximumFractionDigits: 1 })
const signed = number({ minimumFractionDigits: 1, maximumFractionDigits: 1, signDisplay: 'exceptZero' })
const dateTime = new Intl.DateTimeFormat('pt-BR', { dateStyle: 'short', timeStyle: 'short' })

export const integerText = (value: number) => plain.format(value)
export const oneDecimal = (value: number) => oneDecimalFixed.format(value)
export const upToOneDecimal = (value: number) => oneDecimalMax.format(value)
export const signedDecimal = (value: number) => signed.format(value)

export function dateTimeText(iso: string): string {
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? String(date) : dateTime.format(date)
}
