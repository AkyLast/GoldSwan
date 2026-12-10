"""Etapa 8: variáveis ENGINE_* do .env (padrões, valores válidos e recusa de valores inválidos)."""

import pytest

from app.config import load_settings

VARIABLES = {
    "ENGINE_INTERACTIVE_WORKERS": ("engine_interactive_workers", 1, 1, 4),
    "ENGINE_INTERACTIVE_THREADS": ("engine_interactive_threads", 1, 1, 4),
    "ENGINE_INTERACTIVE_HASH_MB": ("engine_interactive_hash_mb", 128, 16, 1024),
    "ENGINE_INTERACTIVE_QUEUE": ("engine_interactive_queue", 32, 1, 256),
    "ENGINE_INTERACTIVE_TIME_LIMIT": ("engine_interactive_time_limit", 30, 1, 300),
    "ENGINE_BATCH_NICE": ("engine_batch_nice", 10, 0, 19),
    "ENGINE_CACHE_MAX_ROWS": ("engine_cache_max_rows", 200000, 1000, 5000000),
}


def settings(tmp_path, monkeypatch, text: str):
    for name in VARIABLES:
        monkeypatch.delenv(name, raising=False)
    env = tmp_path / ".env"
    env.write_text(text)
    return load_settings(env)


def test_padroes_do_contrato(tmp_path, monkeypatch):
    s = settings(tmp_path, monkeypatch, "")
    assert {field: getattr(s, field) for field, *_ in VARIABLES.values()} == {
        field: default for field, default, *_ in VARIABLES.values()
    }


@pytest.mark.parametrize("name", VARIABLES)
def test_limites_sao_aceitos(tmp_path, monkeypatch, name):
    field, _default, low, high = VARIABLES[name]
    assert getattr(settings(tmp_path, monkeypatch, f"{name}={low}\n"), field) == low
    assert getattr(settings(tmp_path, monkeypatch, f"{name}={high}\n"), field) == high


@pytest.mark.parametrize("name", VARIABLES)
def test_valor_fora_da_faixa_ou_nao_inteiro_impede_subir(tmp_path, monkeypatch, name):
    _field, _default, low, high = VARIABLES[name]
    for bad in (low - 1, high + 1, "abc", "1.5", "-1"):
        with pytest.raises(ValueError, match=name):
            settings(tmp_path, monkeypatch, f"{name}={bad}\n")


def test_variavel_de_ambiente_tem_prioridade_sobre_o_arquivo(tmp_path, monkeypatch):
    s = settings(tmp_path, monkeypatch, "ENGINE_BATCH_NICE=5\n")
    assert s.engine_batch_nice == 5
    monkeypatch.setenv("ENGINE_BATCH_NICE", "0")
    assert load_settings(tmp_path / ".env").engine_batch_nice == 0  # 0 desliga o nice
