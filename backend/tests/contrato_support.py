import json
import re

from tests.test_contrato_campos import _anulaveis, _diferencas, _juntar, _resolver, _secao


def _embrulhar(bloco, destino):
    for parte in reversed([p for p in re.split(r"\.", destino) if p]):
        if parte.endswith("[]"):
            bloco = {parte[:-2]: [bloco]}
        else:
            bloco = {parte: bloco}
    return bloco


def exemplo_de(*blocos):
    exemplo = {}
    for titulo, indice, destino in blocos:
        encontrados = re.findall(r"^```json\n(.*?)\n```", _secao(titulo), re.S | re.M)
        assert len(encontrados) > indice, f"seção sem o bloco {indice} de json: {titulo}"
        bloco = json.loads(encontrados[indice])
        exemplo = _juntar(exemplo, _embrulhar(bloco, destino) if destino else bloco)
    return exemplo


def esquema_da_resposta(openapi, rota, metodo="get", status="200"):
    return openapi["paths"][rota][metodo]["responses"][status]["content"]["application/json"]["schema"]


def esquema_do_corpo(openapi, rota, metodo="post"):
    return openapi["paths"][rota][metodo]["requestBody"]["content"]["application/json"]["schema"]


def diferencas_de(openapi, esquema, exemplo):
    return _diferencas(exemplo, esquema, openapi["components"]["schemas"])


def anulaveis_de(openapi, esquema):
    return _anulaveis(esquema, openapi["components"]["schemas"])


def propriedades_de(openapi, esquema):
    return _resolver(esquema, openapi["components"]["schemas"]).get("properties", {})
