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
