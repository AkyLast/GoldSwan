import { describe, expect, it } from 'vitest'
import { readdirSync, readFileSync } from 'node:fs'

const dir = `${process.cwd()}/src/styles`
const files = readdirSync(dir).filter((name) => name.endsWith('.css'))
const sources = Object.fromEntries(
  files.map((name) => [name, readFileSync(`${dir}/${name}`, 'utf8').replace(/\/\*[\s\S]*?\*\//g, '')]),
)

interface Rule {
  file: string
  selector: string
  body: string
}

function topLevelRules(file: string, source: string): Rule[] {
  const rules: Rule[] = []
  let depth = 0
  let start = 0
  let head = ''
  for (let i = 0; i < source.length; i++) {
    const char = source[i]
    if (char === '{') {
      if (depth === 0) head = source.slice(start, i).trim()
      depth++
      if (depth === 1) start = i + 1
    } else if (char === '}') {
      depth--
      if (depth === 0) {
        if (!head.startsWith('@')) rules.push({ file, selector: head, body: source.slice(start, i) })
        start = i + 1
      }
    }
  }
  return rules
}

const rules = files.flatMap((file) => topLevelRules(file, sources[file]))
const simpleClass = /^\.[\w-]+$/

describe('CSS: nomes de classe não colidem entre arquivos', () => {
  it('uma classe simples (.nome) só é definida em um arquivo', () => {
    const owners = new Map<string, Set<string>>()
    for (const rule of rules) {
      for (const selector of rule.selector.split(',').map((part) => part.trim())) {
        if (!simpleClass.test(selector)) continue
        owners.set(selector, (owners.get(selector) ?? new Set()).add(rule.file))
      }
    }
    const clashes = [...owners].filter(([, set]) => set.size > 1).map(([selector, set]) => `${selector}: ${[...set].join(', ')}`)
    expect(clashes).toEqual([])
  })

  it('as barras de resultado usam .wdl-*, e nenhuma regra de fundo pega .result-win/.result-draw/.result-loss', () => {
    for (const rule of rules) {
      if (/\.result-(win|draw|loss)\b/.test(rule.selector)) {
        expect(rule.body, rule.selector).not.toMatch(/background/)
      }
    }
    expect(rules.some((rule) => rule.selector === '.wdl-win' && /background/.test(rule.body))).toBe(true)
  })

  it('o texto do resultado na lista (.result) tem só cor de texto, sem fundo', () => {
    for (const rule of rules.filter((r) => /^\.result(-win|-draw|-loss)?$/.test(r.selector))) {
      expect(rule.body, rule.selector).not.toMatch(/background/)
    }
  })
})
