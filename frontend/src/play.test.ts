// Tela Jogar: regras da partida, URL, relógio e adaptadores de bot (sem tela).
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  BotAbortError,
  BotUnavailableError,
  isAbort,
  unavailableBot,
  waitOrAbort,
  type BotRequest,
} from './play/bot'
import { loadBots } from './play/bots'
import { afterMove, flagged, remaining, startClock, stopClock } from './play/gameClock'
import {
  CLOCK_PRESETS,
  clockKey,
  clockLabel,
  DEFAULT_LEVEL,
  LEVELS,
  levelLabel,
  parseClock,
  playLink,
  readPlayParams,
} from './play/params'
import { canMate, fenProblem, replay, ruleEnd, START_FEN, timeoutEnd, toPgn, validFen } from './play/rules'
import { Chess } from 'chess.js'

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllEnvs()
})

const FOOLS_MATE = ['f2f3', 'e7e5', 'g2g4', 'd8h4']
const KNIGHTS = ['g1f3', 'g8f6', 'f3g1', 'f6g8']

describe('regras: fim de partida', () => {
  it('a posição inicial segue', () => {
    const game = replay(START_FEN, [])
    expect(game.end).toBeNull()
    expect(game.turn).toBe('white')
    expect(game.plies).toEqual([])
  })

  it('xeque-mate: vence quem deu o mate', () => {
    const game = replay(START_FEN, FOOLS_MATE)
    expect(game.end).toEqual({ reason: 'checkmate', winner: 'black' })
    expect(game.plies.at(-1)?.san).toBe('Qh4#')
    expect(replay(START_FEN, ['e2e4', 'f7f6', 'd2d4', 'g7g5', 'd1h5']).end).toEqual({ reason: 'checkmate', winner: 'white' })
  })

  it('afogamento, material insuficiente', () => {
    expect(ruleEnd(new Chess('7k/5Q2/6K1/8/8/8/8/8 b - - 0 1'))).toEqual({ reason: 'stalemate', winner: null })
    expect(replay('k7/8/8/8/8/8/8/K7 w - - 0 1', []).end).toEqual({ reason: 'insufficient_material', winner: null })
    expect(replay('k7/8/8/8/8/8/8/KN6 w - - 0 1', []).end?.reason).toBe('insufficient_material')
    expect(replay('k7/8/8/8/8/8/8/KR6 w - - 0 1', []).end).toBeNull()
  })

  it('repetição tripla só na terceira vez', () => {
    expect(replay(START_FEN, [...KNIGHTS]).end).toBeNull() // 2ª vez da posição inicial
    expect(replay(START_FEN, [...KNIGHTS, ...KNIGHTS.slice(0, 3)]).end).toBeNull()
    expect(replay(START_FEN, [...KNIGHTS, ...KNIGHTS]).end).toEqual({ reason: 'threefold', winner: null })
  })

  it('regra dos 50 lances: no centésimo meio-lance sem peão nem captura', () => {
    const fen = (half: number) => `4k3/8/8/8/8/8/8/R3K3 w - - ${half} 80`
    expect(replay(fen(98), ['a1a2']).end).toBeNull() // 99 meio-lances
    expect(replay(fen(99), ['a1a2']).end).toEqual({ reason: 'fifty_moves', winner: null })
    // Mate no centésimo lance vale mais do que a regra dos 50: o chess.js não conta como empate.
    expect(replay('7k/8/6K1/8/8/8/8/Q7 w - - 99 90', ['a1a8']).end?.reason).toBe('checkmate')
  })

  it('para no primeiro lance ilegal ou mal escrito', () => {
    const game = replay(START_FEN, ['e2e4', 'e2e4', 'e7e5'])
    expect(game.plies.map((p) => p.uci)).toEqual(['e2e4'])
    expect(game.invalidAt).toBe(1)
    expect(replay(START_FEN, ['xx', 'e2e4']).invalidAt).toBe(0)
    expect(replay(START_FEN, ['e7e8q']).invalidAt).toBe(0)
    expect(replay(START_FEN, ['e2e4']).invalidAt).toBeNull()
  })

  it('promoção: cada peça é um lance diferente', () => {
    const fen = '8/P7/8/8/8/8/k1K5/8 w - - 0 1'
    for (const [piece, san] of [['q', 'a8=Q'], ['r', 'a8=R'], ['b', 'a8=B'], ['n', 'a8=N']]) {
      expect(replay(fen, [`a7a8${piece}`]).plies[0].san.startsWith(san)).toBe(true)
    }
    expect(replay(fen, ['a7a8']).invalidAt).toBe(0) // sem a peça, ilegal
  })

  it('validFen', () => {
    expect(validFen(START_FEN)).toBe(true)
    expect(validFen('isto não é fen')).toBe(false)
    expect(validFen('8/8/8/8/8/8/8/8 w - - 0 1')).toBe(false) // sem reis
  })

  it.each([
    ['reis demais', 'k3k3/8/8/8/8/8/8/4K3 w - - 0 1'],
    ['rei branco ausente', '4k3/8/8/8/8/8/8/R7 w - - 0 1'],
    ['rei preto ausente', 'R7/8/8/8/8/8/8/4K3 w - - 0 1'],
    ['lado que não joga em xeque (torre)', '4k3/8/8/8/8/8/4R3/4K3 w - - 0 1'],
    ['lado que não joga em xeque (dama)', '4k3/4Q3/8/8/8/8/8/4K3 w - - 0 1'],
    ['lado que não joga em xeque, pretas jogando', '4k3/8/8/8/8/8/4r3/4K3 b - - 0 1'],
    ['reis colados', '8/8/8/8/8/3k4/3K4/8 w - - 0 1'],
    ['peão branco na fileira 8', 'P3k3/8/8/8/8/8/8/4K3 w - - 0 1'],
    ['peão preto na fileira 1', '4k3/8/8/8/8/8/8/p3K3 w - - 0 1'],
    ['peão branco na fileira 1', '4k3/8/8/8/8/8/8/P3K3 w - - 0 1'],
    ['roque branco sem torre', '4k3/8/8/8/8/8/8/4K3 w K - 0 1'],
    ['roque branco longo sem torre', '4k3/8/8/8/8/8/8/4K2R w KQ - 0 1'],
    ['roque preto sem torre', '4k3/8/8/8/8/8/8/4K3 w k - 0 1'],
    ['roque preto curto só com a torre do lado longo', 'r3k3/8/8/8/8/8/8/4K3 w k - 0 1'],
    ['roque branco longo só com a torre do lado curto', '4k3/8/8/8/8/8/8/4K2R w Q - 0 1'],
    ['roque preto longo sem torre', '4k2r/8/8/8/8/8/8/4K3 w kq - 0 1'],
    ['roque com o rei fora de casa', '8/4k3/8/8/8/8/8/R3K3 w Qq - 0 1'],
    ['roque com torre da cor errada', '4k3/8/8/8/8/8/8/4K2r w K - 0 1'],
    ['en passant sem o peão que andou', '4k3/8/8/8/8/8/8/4K3 w - e6 0 1'],
    ['en passant na fileira errada', 'rnbqkbnr/pppp1ppp/8/4pP2/8/8/PPPPP1PP/RNBQKBNR w KQkq e5 0 3'],
    ['en passant com casa ocupada', 'rnbqkb1r/ppp1pppp/3n4/3pP3/8/8/PPPP1PPP/RNBQKBNR w KQkq d6 0 3'],
    ['en passant com a casa de origem ocupada', 'rnbqkb1r/pppnpppp/8/3pP3/8/8/PPPP1PPP/RNBQKBNR w KQkq d6 0 3'],
    ['en passant com a vez trocada', 'rnbqkbnr/pppp1ppp/8/4pP2/8/8/PPPPP1PP/RNBQKBNR b KQkq e6 0 3'],
    ['mais de 8 peões', '4k3/pppppppp/p7/8/8/8/8/4K3 w - - 0 1'],
    ['9 damas com um peão', 'QQQQQQQQ/Q7/8/8/8/8/P7/k1K5 b - - 0 1'],
    ['11 damas sem peões', 'QQQQQQQQ/QQQ5/8/8/8/8/8/k1K5 b - - 0 1'],
    ['texto qualquer', 'rei na casa e1'],
    ['vazio', ''],
  ])('posição ilegal: %s', (_name, fen) => {
    expect(validFen(fen)).toBe(false)
    expect(fenProblem(fen)).not.toBeNull()
  })

  it.each([
    ['xyz', 'xyz', 'a FEN precisa de seis campos separados por espaço'],
    ['vazio', '', 'a FEN precisa de seis campos separados por espaço'],
    ['sem reis', '8/8/8/8/8/8/8/8 w - - 0 1', 'falta o rei das brancas'],
    ['sem o rei preto', '8/8/8/8/8/8/8/4K3 w - - 0 1', 'falta o rei das pretas'],
    ['dois reis brancos', '4k3/8/8/8/8/8/8/3KK3 w - - 0 1', 'mais de um rei das brancas'],
    ['dois reis pretos', '3kk3/8/8/8/8/8/8/4K3 w - - 0 1', 'mais de um rei das pretas'],
    ['sete fileiras', '4k3/8/8/8/8/8/4K3 w - - 0 1', "o tabuleiro precisa de 8 fileiras separadas por /"],
    ['fileira curta', '4k2/8/8/8/8/8/8/4K3 w - - 0 1', 'cada fileira precisa somar 8 casas'],
    ['números seguidos', '44/8/8/8/8/8/8/4K2k w - - 0 1', 'dois números seguidos na mesma fileira'],
    ['peça desconhecida', '4k3/8/8/8/8/8/8/4K2x w - - 0 1', 'letra de peça desconhecida'],
    ['vez inválida', '4k3/8/8/8/8/8/8/4K3 x - - 0 1', 'a vez precisa ser w ou b'],
    ['roque inválido', '4k3/8/8/8/8/8/8/4K3 w Z - 0 1', 'o campo de roque só aceita K, Q, k, q ou -'],
    ['en passant inválido', '4k3/8/8/8/8/8/8/4K3 w - z9 0 1', 'en passant impossível'],
    ['lance inválido', '4k3/8/8/8/8/8/8/4K3 w - - 0 0', 'o número do lance precisa ser um inteiro positivo'],
    ['meio-lances inválidos', '4k3/8/8/8/8/8/8/4K3 w - - -1 1', 'o contador de meio-lances precisa ser um inteiro, zero ou mais'],
    ['peão na primeira fileira', 'P3k3/8/8/8/8/8/8/4K3 w - - 0 1', 'peão na primeira ou na última fileira'],
    ['vez errada (rei adversário em xeque)', '4k3/8/8/8/8/8/4R3/4K3 w - - 0 1', 'o lado que não joga está em xeque'],
  ])('o motivo em português: %s', (_name, fen, reason) => {
    expect(fenProblem(fen)).toBe(reason)
  })

  it.each([
    ['rei e torre, roque curto', '4k3/8/8/8/8/8/8/4K2R w K - 0 1'],
    ['roque dos dois lados', 'r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1'],
    ['en passant possível', 'rnbqkbnr/pppp1ppp/8/4pP2/8/8/PPPPP1PP/RNBQKBNR w KQkq e6 0 3'],
    ['en passant das pretas', 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1'],
    ['9 damas e nenhum peão (todos promovidos)', 'QQQQQQQQ/Q7/8/8/8/8/8/k1K5 b - - 0 1'],
    ['xeque a quem joga', '4k3/8/8/8/8/8/4r3/4K3 w - - 0 1'],
    ['mate', '7k/5Q2/6K1/8/8/8/8/8 b - - 0 1'],
  ])('posição válida: %s', (_name, fen) => {
    expect(fenProblem(fen)).toBeNull()
    expect(validFen(fen)).toBe(true)
  })
})

describe('regras: tempo esgotado (FIDE)', () => {
  const draw = { reason: 'timeout_draw', winner: null }

  it('quem estoura perde, se o outro lado pode dar mate', () => {
    expect(timeoutEnd(START_FEN, 'black')).toEqual({ reason: 'timeout', winner: 'white' })
    expect(timeoutEnd(START_FEN, 'white')).toEqual({ reason: 'timeout', winner: 'black' })
  })

  it('é empate só se quem tem tempo não consegue dar mate de forma alguma', () => {
    expect(timeoutEnd('k7/8/8/8/8/8/8/K7 w - - 0 1', 'white')).toEqual(draw)
    expect(timeoutEnd('k7/8/8/8/8/8/8/K7 w - - 0 1', 'black')).toEqual(draw)
    expect(timeoutEnd('k7/8/8/8/8/8/8/KN6 w - - 0 1', 'black')).toEqual(draw)
    expect(timeoutEnd('k7/8/8/8/8/8/8/KB6 w - - 0 1', 'black')).toEqual(draw)
    expect(timeoutEnd('kb6/8/8/8/8/8/8/KB6 w - - 0 1', 'black')).not.toEqual(draw)
    expect(timeoutEnd('k2b4/8/8/8/8/8/8/K1B5 w - - 0 1', 'black')).toEqual(draw)
  })

  it('cavalo ou bispo contra rei e dama (ou peões) ainda é vitória por tempo', () => {
    expect(timeoutEnd('kq6/8/8/8/8/8/8/KN6 w - - 0 1', 'black')).toEqual({ reason: 'timeout', winner: 'white' })
    expect(timeoutEnd('kq6/8/8/8/8/8/8/KN6 w - - 0 1', 'white')).toEqual({ reason: 'timeout', winner: 'black' })
    expect(timeoutEnd('k7/1p6/8/8/8/8/8/KB6 w - - 0 1', 'black')).toEqual({ reason: 'timeout', winner: 'white' })
    expect(timeoutEnd('k7/8/8/8/8/8/8/KR1n4 w - - 0 1', 'white')).toEqual({ reason: 'timeout', winner: 'black' })
    expect(timeoutEnd('k7/8/8/8/8/8/8/KR1n4 w - - 0 1', 'black')).toEqual({ reason: 'timeout', winner: 'white' })
  })

  it('canMate', () => {
    expect(canMate('k7/8/8/8/8/8/8/K7 w - - 0 1', 'white')).toBe(false)
    expect(canMate('k7/8/8/8/8/8/8/KB6 w - - 0 1', 'white')).toBe(false)
    expect(canMate('k7/8/8/8/8/8/8/KN6 w - - 0 1', 'white')).toBe(false)
    expect(canMate('kn6/8/8/8/8/8/8/KN6 w - - 0 1', 'white')).toBe(true)
    expect(canMate('k7/8/8/8/8/8/8/KNN5 w - - 0 1', 'white')).toBe(true)
    expect(canMate('k7/8/8/8/8/8/P7/K7 w - - 0 1', 'white')).toBe(true)
    expect(canMate('k7/8/8/8/8/8/8/KQ6 w - - 0 1', 'white')).toBe(true)
    expect(canMate('kq6/8/8/8/8/8/8/K7 w - - 0 1', 'white')).toBe(false)
    expect(canMate('kq6/8/8/8/8/8/8/K7 w - - 0 1', 'black')).toBe(true)
  })
})

describe('PGN', () => {
  it('lances, resultado e cabeçalhos', () => {
    const end = replay(START_FEN, FOOLS_MATE).end
    const pgn = toPgn(START_FEN, FOOLS_MATE, { end, date: new Date(2026, 11, 10), white: 'Você', black: 'Bot' })
    expect(pgn).toContain('[Date "2026.12.10"]')
    expect(pgn).toContain('[White "Você"]')
    expect(pgn).toContain('[Result "0-1"]')
    expect(pgn).toMatch(/1\. f3 e5 2\. g4 Qh4# 0-1$/)
    expect(pgn).not.toContain('[FEN')
  })

  it('partida em andamento termina em "*"; empate em 1/2-1/2', () => {
    expect(toPgn(START_FEN, ['e2e4', 'e7e5'])).toMatch(/1\. e4 e5 \*$/)
    expect(toPgn(START_FEN, [], { end: { reason: 'agreement', winner: null } })).toContain('[Result "1/2-1/2"]')
    expect(toPgn(START_FEN, ['e2e4'], { end: { reason: 'resignation', winner: 'white' } })).toMatch(/1-0$/)
  })

  it('posição inicial própria leva SetUp e FEN', () => {
    const fen = '8/P7/8/8/8/8/k1K5/8 w - - 0 1'
    const pgn = toPgn(fen, ['a7a8n'])
    expect(pgn).toContain('[SetUp "1"]')
    expect(pgn).toContain(`[FEN "${fen}"]`)
    expect(pgn).toContain('1. a8=N')
  })
})

describe('URL da tela Jogar', () => {
  const read = (query: string) => readPlayParams(new URLSearchParams(query))

  it('padrões', () => {
    expect(read('')).toEqual({
      mode: 'free', level: DEFAULT_LEVEL, color: 'white', clock: null, undo: false, hint: false, eval: false,
      fen: START_FEN, fenInvalid: false, line: [], ply: 0, flip: false,
    })
  })

  it('configuração do bot: nível, cor, relógio e treino', () => {
    const params = read('mode=bot&level=1320&color=random&clock=5%2B3&undo=1&hint=1&eval=1')
    expect(params).toMatchObject({ mode: 'bot', level: 1320, color: 'random', clock: { minutes: 5, increment: 3 }, undo: true, hint: true, eval: true })
    expect(read('level=max').level).toBe('max')
    expect(read('color=black').color).toBe('black')
  })

  it('valor inválido volta ao padrão', () => {
    expect(read('level=abc').level).toBe(DEFAULT_LEVEL)
    expect(read('level=777').level).toBe(DEFAULT_LEVEL)
    expect(read('level=').level).toBe(DEFAULT_LEVEL)
    expect(read('color=verde').color).toBe('white')
    expect(read('mode=xx').mode).toBe('free')
    expect(read('clock=0%2B0').clock).toBeNull()
    expect(read('clock=999%2B1').clock).toBeNull()
    expect(read('clock=5%2B99').clock).toBeNull()
    expect(read('clock=5').clock).toBeNull()
    expect(read('undo=2').undo).toBe(false)
  })

  it('tabuleiro livre: só os lances legais valem, o ply é limitado', () => {
    expect(read('line=e2e4,e7e5').line).toEqual(['e2e4', 'e7e5'])
    expect(read('line=e2e4,e2e4,e7e5').line).toEqual(['e2e4'])
    expect(read('line=zz').line).toEqual([])
    expect(read('line=e2e4,e7e5&ply=1').ply).toBe(1)
    expect(read('line=e2e4,e7e5&ply=9').ply).toBe(2)
    expect(read('line=e2e4,e7e5&ply=abc').ply).toBe(2)
    expect(read('line=e2e4&ply=0').ply).toBe(0)
  })

  it('fen próprio só se for válido', () => {
    const fen = '8/P7/8/8/8/8/k1K5/8 w - - 0 1'
    expect(read(`fen=${encodeURIComponent(fen)}&line=a7a8n`).line).toEqual(['a7a8n'])
    expect(read('fen=lixo&line=e2e4').fen).toBe(START_FEN)
    expect(read(`fen=${'x'.repeat(200)}`).fen).toBe(START_FEN)
  })

  it('o link só leva o que difere do padrão e volta igual', () => {
    expect(playLink({})).toBe('/jogar')
    expect(playLink({ mode: 'free', line: [], ply: 0, fen: START_FEN })).toBe('/jogar')
    expect(playLink({ mode: 'bot', level: DEFAULT_LEVEL, color: 'white', clock: null })).toBe('/jogar?mode=bot')
    const link = playLink({ mode: 'bot', level: 'max', color: 'random', clock: { minutes: 3, increment: 2 }, undo: true, hint: true, eval: true })
    expect(link).toBe('/jogar?mode=bot&level=max&color=random&clock=3%2B2&undo=1&hint=1&eval=1')
    expect(read(link.split('?')[1])).toMatchObject({ mode: 'bot', level: 'max', color: 'random', clock: { minutes: 3, increment: 2 }, undo: true, hint: true, eval: true })
    const free = playLink({ mode: 'free', line: ['e2e4', 'e7e5'], ply: 1, flip: true })
    expect(free).toBe('/jogar?line=e2e4%2Ce7e5&ply=1&flip=1')
    expect(playLink({ mode: 'free', line: ['e2e4'], ply: 1 })).toBe('/jogar?line=e2e4')
    // A configuração do bot não vaza para o tabuleiro livre, nem o contrário.
    expect(playLink({ mode: 'free', level: 1200, line: ['e2e4'], ply: 1 })).not.toContain('level')
    expect(playLink({ mode: 'bot', line: ['e2e4'], ply: 1, flip: true })).toBe('/jogar?mode=bot')
  })

  it('níveis e relógios têm rótulos "aprox.", nunca "rating"', () => {
    expect(LEVELS[0]).toBe(400)
    expect(LEVELS.at(-2)).toBe(3190)
    expect(LEVELS.at(-1)).toBe('max')
    expect(levelLabel(400)).toBe('Nível aprox. 400')
    expect(levelLabel('max')).toBe('Máximo')
    for (const level of LEVELS) expect(levelLabel(level)).not.toMatch(/rating/i)
    expect(LEVELS.filter((l) => l === 1320)).toHaveLength(1)
    expect(clockLabel(null)).toBe('Sem relógio')
    expect(clockLabel({ minutes: 5, increment: 0 })).toBe('5 min')
    expect(clockLabel({ minutes: 3, increment: 2 })).toBe('3 min + 2 s')
    expect(CLOCK_PRESETS.map(clockKey)).toContain('15+10')
    expect(parseClock('15+10')).toEqual({ minutes: 15, increment: 10 })
  })
})

describe('relógio', () => {
  const running = (minutes: number, increment: number, now: number) =>
    afterMove(afterMove(startClock(minutes, increment, now), 'white', now, 1), 'black', now, 2)

  it('começa parado e só corre depois do primeiro lance de cada lado, sem incremento nesses dois', () => {
    const waiting = startClock(5, 3, 1000)
    expect(waiting.running).toBeNull()
    expect(remaining(waiting, 999_000)).toEqual({ white: 300_000, black: 300_000 })
    expect(flagged(waiting, 999_000_000)).toBeNull()
    const afterWhite = afterMove(waiting, 'white', 50_000, 1)
    expect(afterWhite.running).toBeNull()
    expect(remaining(afterWhite, 90_000_000)).toEqual({ white: 300_000, black: 300_000 })
    const started = afterMove(afterWhite, 'black', 70_000, 2)
    expect(started.running).toBe('white')
    expect(remaining(started, 70_000)).toEqual({ white: 300_000, black: 300_000 })
    expect(remaining(started, 80_000)).toEqual({ white: 290_000, black: 300_000 })
  })

  it('desconta só de quem joga e soma o incremento ao lance', () => {
    let clock = running(5, 3, 1000)
    expect(remaining(clock, 1000)).toEqual({ white: 300_000, black: 300_000 })
    expect(remaining(clock, 11_000)).toEqual({ white: 290_000, black: 300_000 })
    clock = afterMove(clock, 'white', 11_000, 3)
    expect(clock.running).toBe('black')
    expect(remaining(clock, 11_000)).toEqual({ white: 293_000, black: 300_000 }) // 290 s + 3 s de incremento
    expect(remaining(clock, 16_000)).toEqual({ white: 293_000, black: 295_000 })
    clock = afterMove(clock, 'black', 16_000, 4)
    expect(remaining(clock, 16_000)).toEqual({ white: 293_000, black: 298_000 })
  })

  it('lance de quem não está com a vez do relógio não muda nada', () => {
    const clock = running(1, 0, 0)
    expect(afterMove(clock, 'black', 5000, 3)).toBe(clock)
  })

  it('estoura em zero e nunca fica negativo; parar guarda o que restava', () => {
    const clock = afterMove(running(1, 0, 0), 'white', 0, 3)
    expect(clock.running).toBe('black')
    expect(flagged(clock, 59_999)).toBeNull()
    expect(flagged(clock, 60_000)).toBe('black')
    expect(remaining(clock, 999_999).black).toBe(0)
    const stopped = stopClock(clock, 20_000)
    expect(stopped.running).toBeNull()
    expect(remaining(stopped, 999_999)).toEqual({ white: 60_000, black: 40_000 })
    expect(flagged(stopped, 999_999)).toBeNull()
  })

  it('relógio com relógio do sistema andando para trás não gera tempo extra', () => {
    const clock = running(1, 0, 10_000)
    expect(remaining(clock, 5000).white).toBe(60_000)
  })
})

describe('adaptadores de bot', () => {
  const request: BotRequest = { moves: [], startFen: START_FEN, level: 800, color: 'black' }

  it('waitOrAbort espera e rejeita ao abortar', async () => {
    vi.useFakeTimers()
    const controller = new AbortController()
    let done = false
    const waiting = waitOrAbort(1000, controller.signal).then(() => (done = true))
    await vi.advanceTimersByTimeAsync(999)
    expect(done).toBe(false)
    await vi.advanceTimersByTimeAsync(1)
    await waiting
    expect(done).toBe(true)

    const second = new AbortController()
    const aborted = waitOrAbort(1000, second.signal)
    second.abort()
    await expect(aborted).rejects.toBeInstanceOf(BotAbortError)
    await expect(waitOrAbort(1, second.signal)).rejects.toBeInstanceOf(BotAbortError)
    expect(isAbort(new BotAbortError())).toBe(true)
    expect(isAbort(new DOMException('x', 'AbortError'))).toBe(true)
    expect(isAbort(new Error('x'))).toBe(false)
  })

  it('o adaptador de produção está indisponível e não promete nada', async () => {
    expect(unavailableBot.available).toBe(false)
    expect(unavailableBot.capabilities).toEqual({ undo: false, hint: false, eval: false })
    await expect(unavailableBot.requestMove(request, new AbortController().signal)).rejects.toBeInstanceOf(BotUnavailableError)
    await expect(unavailableBot.offerDraw(request, new AbortController().signal)).rejects.toBeInstanceOf(BotUnavailableError)
  })

  it('em desenvolvimento há o bot de teste rotulado; em produção só o indisponível', async () => {
    const dev = await loadBots()
    expect(dev.map((b) => b.id)).toEqual(['test', 'unavailable'])
    expect(dev[0].label).toBe('Bot de teste (só em desenvolvimento)')
    vi.stubEnv('DEV', false)
    const production = await loadBots()
    expect(production.map((b) => b.id)).toEqual(['unavailable'])
  })

  it('o bot de teste joga lance legal, com atraso, e é cancelável', async () => {
    const [test] = await loadBots()
    vi.useFakeTimers()
    const controller = new AbortController()
    const pending = test.requestMove({ ...request, moves: ['e2e4'] }, controller.signal)
    await vi.advanceTimersByTimeAsync(1100)
    const move = await pending
    expect(move.thinkingMs).toBeGreaterThanOrEqual(400)
    expect(move.thinkingMs).toBeLessThan(1000)
    expect(replay(START_FEN, ['e2e4', move.uci]).invalidAt).toBeNull()

    const cancelled = new AbortController()
    const slow = test.requestMove(request, cancelled.signal)
    cancelled.abort()
    await expect(slow).rejects.toBeInstanceOf(BotAbortError)
    const draw = await (async () => {
      const answer = test.offerDraw(request, new AbortController().signal)
      await vi.advanceTimersByTimeAsync(700)
      return answer
    })()
    expect(draw.accepted).toBe(false)
  })

  it('o bot de teste não inventa lance quando a partida já acabou', async () => {
    const [test] = await loadBots()
    vi.useFakeTimers()
    const lost = test.requestMove({ ...request, moves: FOOLS_MATE }, new AbortController().signal)
    lost.catch(() => {})
    await vi.advanceTimersByTimeAsync(1100)
    await expect(lost).rejects.toThrow('Sem lances legais')
  })
})
