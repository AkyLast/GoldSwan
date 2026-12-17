from app.services import diagnostico, robo


def test_limites_do_robo_seguem_a_tabela_publicada():
    assert (robo.MIN_LEVEL, robo.MAX_LEVEL, robo.ENGINE_ELO_FROM, robo.MAX_DEPTH) == (400, 3190, 1320, 18)
    assert robo.LIMITED_SECONDS == 0.5


def test_limiares_do_diagnostico_seguem_a_regra_publicada():
    assert (diagnostico.HANGING_VALUE, diagnostico.FORK_MIN_MISSED, diagnostico.ADVANTAGE_CHANCE) == (3, 3, 80.0)
    assert (diagnostico.LOW_TIME_SECONDS, diagnostico.LOW_TIME_MIN_MOVES) == (30, 20)


def test_cache_do_diagnostico_guarda_oito_chaves():
    assert diagnostico.DiagnosisCache.MAX_ENTRIES == 8
