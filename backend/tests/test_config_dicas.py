"""Etapa 6: variáveis LLM_* e TIPS_* do .env."""

from pathlib import Path

import pytest

from app.config import load_settings

NAMES = ("LLM_PROVIDER", "LLM_MODEL", "LLM_BASE_URL", "LLM_API_KEY", "LLM_TIMEOUT_SECONDS",
         "LLM_MAX_OUTPUT_TOKENS", "TIPS_MAX", "TIPS_KEY_POSITIONS")


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)


def settings(tmp_path, text: str):
    env = tmp_path / ".env"
    env.write_text(text)
    return load_settings(env)


def test_padrao_e_recurso_desligado(tmp_path):
    s = settings(tmp_path, "")
    assert (s.llm_provider, s.llm_model, s.llm_base_url, s.llm_api_key) == ("none", "", "", "")
    assert (s.llm_timeout_seconds, s.llm_max_output_tokens, s.tips_max, s.tips_key_positions) == (120, 16000, 5, 8)


def test_valores_do_env(tmp_path):
    s = settings(tmp_path, (
        "LLM_PROVIDER=OpenAI_Compat\nLLM_MODEL= llama3 \nLLM_BASE_URL=http://localhost:11434/v1/\nLLM_API_KEY=abc\n"
        "LLM_TIMEOUT_SECONDS=300\nLLM_MAX_OUTPUT_TOKENS=4000\nTIPS_MAX=3\nTIPS_KEY_POSITIONS=0\n"
    ))
    assert (s.llm_provider, s.llm_model, s.llm_base_url, s.llm_api_key) == ("openai_compat", "llama3", "http://localhost:11434/v1", "abc")
    assert (s.llm_timeout_seconds, s.llm_max_output_tokens, s.tips_max, s.tips_key_positions) == (300, 4000, 3, 0)


def test_variavel_de_ambiente_tem_prioridade_sobre_o_arquivo(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "do-ambiente")
    assert settings(tmp_path, "LLM_API_KEY=do-arquivo\n").llm_api_key == "do-ambiente"


@pytest.mark.parametrize("line", [
    "LLM_PROVIDER=gemini", "LLM_TIMEOUT_SECONDS=0", "LLM_TIMEOUT_SECONDS=601", "LLM_TIMEOUT_SECONDS=x",
    "LLM_MAX_OUTPUT_TOKENS=199", "LLM_MAX_OUTPUT_TOKENS=21001", "TIPS_MAX=0", "TIPS_MAX=11",
    "TIPS_KEY_POSITIONS=21", "TIPS_KEY_POSITIONS=-1",
])
def test_valor_invalido_para_a_subida_com_o_nome_da_variavel(tmp_path, line):
    with pytest.raises(ValueError, match=line.split("=")[0]):
        settings(tmp_path, line + "\n")


def test_a_chave_nao_aparece_no_repr_das_settings(tmp_path):
    s = settings(tmp_path, "LLM_API_KEY=sk-segredo\n")
    assert s.llm_api_key == "sk-segredo" and "sk-segredo" not in repr(s)


def test_env_example_traz_as_variaveis_da_etapa_6():
    text = (Path(__file__).resolve().parents[2] / ".env.example").read_text()
    for name in NAMES:
        assert f"\n{name}=" in text or f"\n# {name}=" in text, name
    assert "\nLLM_PROVIDER=none\n" in text  # o padrão é desligado
