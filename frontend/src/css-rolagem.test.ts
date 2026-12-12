import { describe, expect, it } from 'vitest'
import { readdirSync, readFileSync } from 'node:fs'

const dir = `${process.cwd()}/src/styles`
const sources = readdirSync(dir)
  .filter((name) => name.endsWith('.css'))
  .map((name) => ({ name, text: readFileSync(`${dir}/${name}`, 'utf8').replace(/\/\*[\s\S]*?\*\//g, '') }))

const rules = sources.flatMap(({ name, text }) =>
  [...text.matchAll(/(?<=^|\})\s*([^{}@]+)\{([^{}]*)\}/g)].map((match) => ({
    file: name,
    selector: match[1].trim(),
    body: match[2],
  })),
)

describe('CSS: contêiner com rolagem é ancestral de posicionamento dos filhos absolutos', () => {
  // Um .visually-hidden (position: absolute) dentro de um contêiner com overflow que não é "positioned"
  // escapa do recorte e estica a página na horizontal (foi o que quebrou a Árvore entre 768 e 1024 px).
  const scrollers = rules.filter((rule) => /overflow(-x|-y)?:\s*(auto|scroll)/.test(rule.body))

  it('encontra os contêineres com rolagem do projeto (o teste não passa vazio)', () => {
    expect(scrollers.length).toBeGreaterThanOrEqual(6)
    expect(scrollers.map((rule) => rule.selector)).toContain('.tree-table-wrap')
  })

  it.each(scrollers.map((rule) => [`${rule.file} ${rule.selector}`, rule.body]))('%s declara position', (_name, body) => {
    expect(body).toMatch(/position:\s*(relative|absolute|fixed|sticky)/)
  })
})
