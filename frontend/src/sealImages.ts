import bestSmall from './assets/icons/seal-best-48.webp'
import bestLarge from './assets/icons/seal-best-96.webp'
import blunderSmall from './assets/icons/seal-blunder-48.webp'
import blunderLarge from './assets/icons/seal-blunder-96.webp'
import bookSmall from './assets/icons/seal-book-48.webp'
import bookLarge from './assets/icons/seal-book-96.webp'
import brilliantSmall from './assets/icons/seal-brilliant-48.webp'
import brilliantLarge from './assets/icons/seal-brilliant-96.webp'
import excellentSmall from './assets/icons/seal-excellent-48.webp'
import excellentLarge from './assets/icons/seal-excellent-96.webp'
import goodSmall from './assets/icons/seal-good-48.webp'
import goodLarge from './assets/icons/seal-good-96.webp'
import inaccuracySmall from './assets/icons/seal-inaccuracy-48.webp'
import inaccuracyLarge from './assets/icons/seal-inaccuracy-96.webp'
import missedSmall from './assets/icons/seal-missed-opportunity-48.webp'
import missedLarge from './assets/icons/seal-missed-opportunity-96.webp'
import mistakeSmall from './assets/icons/seal-mistake-48.webp'
import mistakeLarge from './assets/icons/seal-mistake-96.webp'

export interface SealImage {
  small: string
  large: string
}

export const SEALS = {
  best: { small: bestSmall, large: bestLarge },
  blunder: { small: blunderSmall, large: blunderLarge },
  book: { small: bookSmall, large: bookLarge },
  brilliant: { small: brilliantSmall, large: brilliantLarge },
  excellent: { small: excellentSmall, large: excellentLarge },
  good: { small: goodSmall, large: goodLarge },
  inaccuracy: { small: inaccuracySmall, large: inaccuracyLarge },
  missed_opportunity: { small: missedSmall, large: missedLarge },
  mistake: { small: mistakeSmall, large: mistakeLarge },
} satisfies Record<string, SealImage>
