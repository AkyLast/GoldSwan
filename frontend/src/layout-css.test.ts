import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'

const css = readFileSync(`${process.cwd()}/src/styles/global.css`, 'utf8')

/** Corpo da primeira regra com este seletor, fora de @media. */
function rule(selector: string): string {
  const match = css.match(new RegExp(`(?:^|\\n)${selector.replace('.', '\\.')} \\{([^}]*)\\}`))
  if (!match) throw new Error(`regra ${selector} não encontrada`)
  return match[1].replace(/\/\*[\s\S]*?\*\//g, '') // sem comentários
}

describe('layout: .content centralizado com largura máxima', () => {
  // Abaixo de 900px o .app é uma coluna. Lá, margem automática no eixo cruzado desliga o
  // esticamento: sem width: 100%, o main mede o conteúdo e a página rola na horizontal em 320px.
  it('com margin-inline: auto, declara width: 100% (senão estoura em telas estreitas)', () => {
    const content = rule('.content')
    expect(content).toMatch(/max-width:\s*var\(--size-content-max\)/)
    expect(content).toMatch(/margin-inline:\s*auto/)
    expect(content).toMatch(/(^|[\s;])width:\s*100%/)
    expect(content).toMatch(/min-width:\s*0/)
  })
})

describe('layout: barra de navegação inferior no celular', () => {
  const phone = css.slice(css.indexOf('@media (max-width: 640px)'))
  const block = (selector: string) => {
    const match = phone.match(new RegExp(`\\n  ${selector.replace('.', '\\.')} \\{([^}]*)\\}`))
    if (!match) throw new Error(`regra ${selector} não encontrada no bloco do celular`)
    return match[1]
  }

  it('o foco por Tab não fica atrás da barra: scroll-padding-bottom do tamanho da barra mais folga', () => {
    const html = block('html')
    expect(html).toMatch(/scroll-padding-bottom:\s*calc\(var\(--size-bottom-nav\) \+ env\(safe-area-inset-bottom, 0px\) \+ 16px\)/)
  })

  it('o nav fica fixo embaixo, com 5 colunas, 56 px e a área segura do aparelho', () => {
    const nav = block('.nav')
    expect(nav).toMatch(/position:\s*fixed/)
    expect(nav).toMatch(/inset:\s*auto 0 0 0/)
    expect(nav).toMatch(/grid-template-columns:\s*repeat\(5,/)
    expect(nav).toMatch(/height:\s*calc\(var\(--size-bottom-nav\) \+ env\(safe-area-inset-bottom/)
    expect(nav).toMatch(/padding:[^;]*env\(safe-area-inset-bottom/)
    expect(readFileSync(`${process.cwd()}/src/styles/tokens.css`, 'utf8')).toMatch(/--size-bottom-nav:\s*56px/)
  })

  it('o conteúdo reserva o espaço da barra para nada ficar escondido atrás dela', () => {
    expect(block('.content')).toMatch(
      /padding-bottom:\s*calc\(var\(--size-bottom-nav\) \+ env\(safe-area-inset-bottom, 0px\) \+ \d+px\)/,
    )
  })

  it('rótulos de 12 px, alvo de 44 px e o item ativo marcado por mais que a cor', () => {
    const link = block('.nav-link')
    expect(link).toMatch(/font-size:\s*var\(--font-size-small\)/)
    expect(link).toMatch(/min-height:\s*var\(--size-target\)/)
    expect(block('.nav-link.active')).toMatch(/box-shadow:\s*inset 0 3px 0/)
    const tokens = readFileSync(`${process.cwd()}/src/styles/tokens.css`, 'utf8')
    expect(tokens).toMatch(/--font-size-small:\s*12px/)
    expect(tokens).toMatch(/--size-target:\s*44px/)
  })

  it('o topo não corta a lista do menu do usuário (overflow visível)', () => {
    expect(block('.sidebar')).toMatch(/overflow:\s*visible/)
    expect(block('.user-button-active')).toMatch(/background:\s*var\(--color-primary-soft\)/)
    expect(block('.user-menu-list')).toMatch(/position:\s*absolute/)
    expect(block('.user-menu-list .nav-link')).toMatch(/flex-direction:\s*row/)
  })

  it('a grade antiga de seis ou três colunas no topo saiu', () => {
    expect(css).not.toMatch(/repeat\(6,/)
    expect(css).not.toMatch(/repeat\(3, minmax\(0, 1fr\)\);\s*\}\s*\}\s*$/)
  })
})

describe('layout: menu recolhível no computador', () => {
  const tokens = readFileSync(`${process.cwd()}/src/styles/tokens.css`, 'utf8')
  const wide = css.slice(css.indexOf('@media (min-width: 901px)'), css.indexOf('/* Telas estreitas'))

  it('recolhido ocupa 64 px, só com ícones, e os rótulos seguem para leitor de tela', () => {
    expect(tokens).toMatch(/--size-sidebar-collapsed:\s*64px/)
    expect(wide).toMatch(/\.sidebar-collapsed\s*\{[^}]*flex-basis:\s*var\(--size-sidebar-collapsed\)/)
    expect(wide).toMatch(/\.sidebar-collapsed \.nav-label,[^{]*\{[^}]*clip-path:\s*inset\(50%\)/)
    expect(wide).toMatch(/\.sidebar-collapsed \.user-info,/)
  })

  it('o botão e a sequência somem na barra do topo (até 900 px) e a animação respeita movimento reduzido', () => {
    expect(css).toMatch(/@media \(max-width: 900px\) \{[\s\S]*?\.menu-toggle,\s*\.menu-streak\s*\{\s*display:\s*none/)
    expect(css).toMatch(/prefers-reduced-motion: reduce\) \{\s*\.sidebar\s*\{\s*transition:\s*none/)
  })
})

describe('layout: menu do topo entre 641 e 900 px', () => {
  const tablet = css.slice(css.indexOf('@media (max-width: 900px)'), css.indexOf('@media (max-width: 560px)'))

  it('o rótulo de cada item não quebra em duas linhas: o que não cabe passa para a linha de baixo', () => {
    const match = tablet.match(/\n  \.nav-link \{([^}]*)\}/)
    expect(match?.[1]).toMatch(/white-space:\s*nowrap/)
    expect(match?.[1]).toMatch(/flex:\s*none/)
  })
})

describe('layout: menu recolhido', () => {
  it('o conteúdo de cada item tem pelo menos 44 px de largura (64 px menos borda e margens)', () => {
    const tokens = readFileSync(`${process.cwd()}/src/styles/tokens.css`, 'utf8')
    const total = Number(tokens.match(/--size-sidebar-collapsed:\s*(\d+)px/)![1])
    const target = Number(tokens.match(/--size-target:\s*(\d+)px/)![1])
    const padding = Number(css.match(/\.sidebar-collapsed \{[^}]*padding-inline:\s*(\d+)px/)![1])
    const border = 1
    expect(total - 2 * padding - border).toBeGreaterThanOrEqual(target)
  })
})

describe('layout: nome de usuário comprido', () => {
  it('termina em reticências, sem quebrar no meio da palavra', () => {
    const name = rule('.user-name')
    const shared = css.match(/\.user-name,\s*\.user-info \.support \{([^}]*)\}/)?.[1] ?? ''
    expect(name + shared).toMatch(/text-overflow:\s*ellipsis/)
    expect(shared).toMatch(/white-space:\s*nowrap/)
    expect(rule('.user-info')).not.toMatch(/overflow-wrap:\s*anywhere/)
  })
})
