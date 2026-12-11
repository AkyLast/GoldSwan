import { describe, expect, it } from 'vitest'
import { arrowLegendText, arrowSpokenText, moveSentences } from './moveText'
import { gameMove } from './test/revisao'

const M = '−'

describe('frases do lance', () => {
  it('erro: queda da chance e o melhor lance', () => {
    const move = gameMove({
      classification: 'mistake',
      win_chance_before: 32.7,
      win_chance_after: 22.2,
      best: { san: 'Nh6', uci: 'g8h6' },
    })
    expect(moveSentences(move)).toEqual([`Sua chance de vitória caiu de 32,7% para 22,2% (${M}10,5).`, 'O melhor era Nh6.'])
  })

  it('imprecisão e capivarada seguem o mesmo molde, com o número certo', () => {
    const base = { win_chance_before: 60, best: { san: 'd4', uci: 'd2d4' } }
    expect(moveSentences(gameMove({ ...base, classification: 'inaccuracy', win_chance_after: 54.5 }))).toEqual([
      `Sua chance de vitória caiu de 60,0% para 54,5% (${M}5,5).`,
      'O melhor era d4.',
    ])
    expect(moveSentences(gameMove({ ...base, classification: 'blunder', win_chance_after: 9 }))).toEqual([
      `Sua chance de vitória caiu de 60,0% para 9,0% (${M}51,0).`,
      'O melhor era d4.',
    ])
  })

  it('melhor lance: diz que foi o melhor e não repete a sugestão', () => {
    const move = gameMove({
      classification: null,
      uci: 'e2e4',
      best: { san: 'e4', uci: 'e2e4' },
      win_chance_before: 50,
      win_chance_after: 50,
    })
    expect(moveSentences(move)).toEqual(['Sua chance de vitória ficou em 50,0%.', 'Foi o melhor lance segundo o motor.'])
  })

  it('diferença só de arredondamento conta como "ficou em"', () => {
    const move = gameMove({ win_chance_before: 0.1 + 0.2, win_chance_after: 0.3, best: null, eval_after: null })
    expect(moveSentences(move)).toEqual(['Sua chance de vitória ficou em 0,3%.'])
  })

  it('a chance pode subir, e o lance do adversário fala em terceira pessoa', () => {
    const move = gameMove({ by_user: false, color: 'black', win_chance_before: 40, win_chance_after: 47.3 })
    expect(moveSentences(move)[0]).toBe('A chance de vitória do adversário subiu de 40,0% para 47,3% (+7,3).')
  })

  it('mate a favor, mate contra e xeque-mate', () => {
    const forWhite = gameMove({ color: 'white', eval_after: { cp: null, mate: 3 }, best: null })
    expect(moveSentences(forWhite)).toContain('Com este lance, você tem mate em 3.')
    const forOpponent = gameMove({ color: 'black', by_user: false, eval_after: { cp: null, mate: -5 }, best: null })
    expect(moveSentences(forOpponent)).toContain('Com este lance, o adversário tem mate em 5.')
    const against = gameMove({ color: 'white', by_user: true, eval_after: { cp: null, mate: -2 }, best: null })
    expect(moveSentences(against)).toContain('Depois deste lance, o adversário tem mate em 2.')
    const againstYou = gameMove({ color: 'black', by_user: false, eval_after: { cp: null, mate: 4 }, best: null })
    expect(moveSentences(againstYou)).toContain('Depois deste lance, você tem mate em 4.')
    const blackMates = gameMove({ color: 'black', eval_after: { cp: null, mate: -1 }, best: null })
    expect(moveSentences(blackMates)).toContain('Com este lance, você tem mate em 1.')
    const done = gameMove({ color: 'white', eval_after: { cp: null, mate: 0 }, best: null })
    expect(moveSentences(done)).toContain('Este lance dá xeque-mate.')
  })

  it('sem avaliação, sem chance e sem melhor lance não há frase', () => {
    const move = gameMove({
      eval_before: null,
      eval_after: null,
      best: null,
      win_chance_before: null,
      win_chance_after: null,
      win_chance_loss: null,
      classification: null,
    })
    expect(moveSentences(move)).toEqual([])
  })

  it('legenda e texto falado das setas', () => {
    expect(arrowLegendText({ best: true, bad: true })).toBe('Seta verde: melhor lance. Seta vermelha: lance jogado.')
    expect(arrowLegendText({ best: true, bad: false })).toBe('Seta verde: melhor lance.')
    expect(arrowLegendText({ best: false, bad: true })).toBe('Seta vermelha: lance jogado.')
    expect(arrowLegendText({ best: false, bad: false })).toBeNull()
    const move = gameMove({ san: 'Qh5', best: { san: 'Nf3', uci: 'g1f3' } })
    expect(arrowSpokenText(move, { best: true, bad: true })).toBe(
      'Setas no tabuleiro: verde, melhor lance Nf3; vermelha, lance jogado Qh5.',
    )
    expect(arrowSpokenText(move, { best: false, bad: false })).toBeNull()
  })
})

describe('frases do lance: classes da etapa 9', () => {
  const base = { win_chance_before: 50, win_chance_after: 50, best: { uci: 'e2e4', san: 'e4' }, uci: 'e2e4' }

  it('ótimo diz que foi o único lance bom e quanto o segundo perdia', () => {
    const move = gameMove({ ...base, move_class: 'great', second_margin: 41.3, only_move: true })
    expect(moveSentences(move)).toContain('Foi o único lance bom: o segundo melhor perdia 41,3 pontos de chance.')
    expect(moveSentences(move)).not.toContain('Foi o melhor lance segundo o motor.')
  })

  it('melhor sem margem e ótimo sem margem seguem com a frase simples', () => {
    expect(moveSentences(gameMove({ ...base, move_class: 'best' }))).toContain('Foi o melhor lance segundo o motor.')
    expect(moveSentences(gameMove({ ...base, move_class: 'great', second_margin: null }))).toContain('Foi o melhor lance segundo o motor.')
  })

  it('só o ótimo fala em "único lance bom": o melhor com margem grande segue simples', () => {
    expect(moveSentences(gameMove({ ...base, move_class: 'best', second_margin: 41.3 }))).toContain('Foi o melhor lance segundo o motor.')
  })

  it('sacrifício aprovado pelo motor ganha uma frase, e só ele', () => {
    expect(moveSentences(gameMove({ ...base, move_class: 'brilliant', is_sacrifice: true }))).toContain('Foi um sacrifício que o motor aprova.')
    expect(moveSentences(gameMove({ ...base, move_class: 'best', is_sacrifice: false }))).not.toContain('Foi um sacrifício que o motor aprova.')
  })
})

