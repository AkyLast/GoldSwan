import type { ReactNode } from 'react'

export type IconName =
  | 'dashboard'
  | 'list'
  | 'branch'
  | 'flag'
  | 'lightbulb'
  | 'play'
  | 'chevron-left'
  | 'chevron-right'
  | 'chevrons-left'
  | 'chevrons-right'
  | 'check'
  | 'x'
  | 'theme-mate'
  | 'theme-fork'
  | 'theme-skewer'
  | 'theme-pin'
  | 'theme-hanging'
  | 'theme-other'

const GLYPHS: Record<IconName, ReactNode> = {
  dashboard: (
    <>
      <rect x="3" y="3" width="8" height="8" rx="1.5" />
      <rect x="13" y="3" width="8" height="4" rx="1.5" />
      <rect x="13" y="10" width="8" height="11" rx="1.5" />
      <rect x="3" y="14" width="8" height="7" rx="1.5" />
    </>
  ),
  list: (
    <>
      <circle cx="5" cy="6" r="1.5" />
      <circle cx="5" cy="12" r="1.5" />
      <circle cx="5" cy="18" r="1.5" />
      <path d="M10 6h11M10 12h11M10 18h11" />
    </>
  ),
  branch: (
    <>
      <circle cx="6" cy="5" r="2" />
      <circle cx="6" cy="19" r="2" />
      <circle cx="18" cy="8" r="2" />
      <path d="M6 7v10M18 10c0 4-4 6-10 8" />
    </>
  ),
  flag: <path d="M5 21V4M5 4h12l-2 4 2 4H5" />,
  lightbulb: (
    <>
      <circle cx="12" cy="9" r="6" />
      <path d="M9.5 15.5V18h5v-2.5M10 21h4" />
    </>
  ),
  play: <path d="M7 4l13 8-13 8z" />,
  'chevron-left': <path d="M15 6l-6 6 6 6" />,
  'chevron-right': <path d="M9 6l6 6-6 6" />,
  'chevrons-left': <path d="M11 6l-6 6 6 6M18 6l-6 6 6 6" />,
  'chevrons-right': <path d="M6 6l6 6-6 6M13 6l6 6-6 6" />,
  check: <path d="M5 12l5 5 9-10" />,
  x: <path d="M6 6l12 12M18 6L6 18" />,
  'theme-mate': <path d="M4 19h16M5 19L4 8l5 4 3-6 3 6 5-4-1 11" />,
  'theme-fork': <path d="M6 4v5a6 6 0 0 0 12 0V4M12 4v5M12 15v6" />,
  'theme-skewer': (
    <>
      <path d="M4 20L20 4" />
      <circle cx="9" cy="15" r="2.5" />
      <circle cx="15" cy="9" r="2.5" />
    </>
  ),
  'theme-pin': <path d="M12 21v-7M8 14h8M9 14V6l-1-2h8l-1 2v8" />,
  'theme-hanging': (
    <>
      <circle cx="12" cy="7" r="3" />
      <path d="M12 12v8M8 16l4 4 4-4" />
    </>
  ),
  'theme-other': (
    <>
      <circle cx="12" cy="12" r="8" />
      <path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.4-1 .9-1 1.7M12 17h.01" />
    </>
  ),
}

interface IconProps {
  name: IconName
  size?: 16 | 18 | 20 | 24
  className?: string
}

export function Icon({ name, size = 18, className }: IconProps) {
  return (
    <svg
      className={className}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {GLYPHS[name]}
    </svg>
  )
}

export const ICON_NAMES = Object.keys(GLYPHS) as IconName[]
