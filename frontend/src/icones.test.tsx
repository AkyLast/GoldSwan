import { readFileSync, readdirSync } from 'node:fs'
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { API_CLASS_ORDER, CLASS_INFO, NEUTRAL, classInfo } from './classes'
import { ClassGlyph } from './components/ClassGlyph'
import { ClassificationMark } from './components/ClassificationMark'
import { TheoryBadge } from './components/openings/shared'
import { MENU_ICONS } from './menuIcons'
import { SEALS } from './sealImages'

const SEMANTIC_WITHOUT_SEAL = ['great']

describe('Ícones das classes e do menu', () => {
  it('toda classe tem rótulo e resolve um selo, exceto "Ótimo", que mantém o símbolo desenhado', () => {
    for (const id of API_CLASS_ORDER) {
      const info = classInfo(id)
      expect(info.label, id).not.toBe('')
      if (SEMANTIC_WITHOUT_SEAL.includes(id)) {
        expect(info.seal, id).toBeNull()
        continue
      }
      expect(info.seal?.small, id).toMatch(/\.webp$/)
      expect(info.seal?.large, id).toMatch(/\.webp$/)
      expect(info.seal?.small).not.toBe(info.seal?.large)
    }
    expect(NEUTRAL.seal).toBeNull()
    expect(Object.keys(CLASS_INFO).sort()).toEqual([...API_CLASS_ORDER].sort())
  })

  it('o selo é decorativo e o nome da classe continua em texto', () => {
    render(<ClassificationMark classification="blunder" />)
    expect(document.querySelector('img')).toHaveAttribute('aria-hidden', 'true')
    expect(document.querySelector('img')).toHaveAttribute('alt', '')
    expect(screen.getByText('Capivarada')).toHaveClass('visually-hidden')
  })

  it('a imprecisão só usa o selo em tamanho grande: pequeno, o símbolo desenhado se lê melhor', () => {
    const { container, rerender } = render(<ClassGlyph classification="inaccuracy" />)
    expect(container.querySelector('img')).toBeNull()
    expect(container.querySelector('.mark-inaccuracy')).toHaveTextContent('?!')
    rerender(<ClassGlyph classification="inaccuracy" large />)
    expect(container.querySelector('img.mark-seal-inaccuracy')).not.toBeNull()
    rerender(<ClassGlyph classification="blunder" />)
    expect(container.querySelector('img.mark-seal-blunder')).not.toBeNull()
  })

  it('o selo vem em duas escalas (1x e 2x) e "ótimo" cai no símbolo', () => {
    const { container, rerender } = render(<ClassGlyph classification="mistake" />)
    expect(container.querySelector('img')?.getAttribute('srcset')).toMatch(/ 1x, .* 2x$/)
    rerender(<ClassGlyph classification="great" />)
    expect(container.querySelector('img')).toBeNull()
    expect(container.querySelector('.mark-great')).toHaveTextContent('!')
  })

  it('"Na base" leva o selo de livro, decorativo; "Fora da base" não leva selo', () => {
    const { container, rerender } = render(<TheoryBadge inTheory />)
    expect(screen.getByText('Na base')).toBeInTheDocument()
    const seal = container.querySelector('img.badge-seal')
    expect(seal).toHaveAttribute('src', SEALS.book.small)
    expect(seal).toHaveAttribute('srcset', `${SEALS.book.small} 1x, ${SEALS.book.large} 2x`)
    expect(seal).toHaveAttribute('aria-hidden', 'true')
    expect(seal).toHaveAttribute('alt', '')
    rerender(<TheoryBadge inTheory={false} />)
    expect(screen.getByText('Fora da base')).toBeInTheDocument()
    expect(container.querySelector('img')).toBeNull()
  })

  it('todos os arquivos usados existem na pasta de ícones e não há endereço externo nos módulos', () => {
    const folder = `${process.cwd()}/src/assets/icons`
    const files = new Set(readdirSync(folder))
    for (const seal of Object.values(SEALS)) {
      for (const url of [seal.small, seal.large]) expect(files.has(url.split('/').pop()!), url).toBe(true)
    }
    for (const url of Object.values(MENU_ICONS)) expect(files.has(url.split('/').pop()!), url).toBe(true)
    for (const module of ['sealImages.ts', 'menuIcons.ts', 'components/ClassGlyph.tsx']) {
      expect(readFileSync(`${process.cwd()}/src/${module}`, 'utf8'), module).not.toMatch(/https?:/)
    }
  })
})
