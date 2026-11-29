"""
POST /classify: classificador de intenções treinado no TP4. Verifica a autenticação,
a validação de entrada, o rate limit e se o modelo carregado responde como esperado
"""

import json
from pathlib import Path
from fastapi.testclient import TestClient
from app.ml.classificador import MODELO_PATH, carregar_modelo

LIMITE_CLASSIFY = 20
CLASSES = json.loads(
    (Path(MODELO_PATH).with_suffix(".json")).read_text(encoding="utf-8")
)["classes"]


def _classify(client: TestClient, headers: dict, texto: str = "I forgot my password"):
    return client.post("/classify", json={"texto": texto}, headers=headers)


def test_modelo_carrega_com_as_23_classes():
    """O arquivo versionado carrega e tem as mesmas classes registradas no treino"""

    modelo = carregar_modelo()

    assert list(modelo.classes_) == CLASSES
    assert len(CLASSES) == 23


def test_classify_exige_token(client: TestClient):
    """Sem o header Authorization a rota responde 401"""

    response = client.post("/classify", json={"texto": "I forgot my password"})

    assert response.status_code == 401


def test_classify_recusa_token_invalido(client: TestClient):
    """Um token que não foi assinado pela API é recusado"""

    response = _classify(client, {"Authorization": "Bearer token.invalido.qualquer"})

    assert response.status_code == 401


def test_classify_retorna_intencao_e_probabilidade(
    client: TestClient, headers_aluno1: dict
):
    """A resposta traz uma das 23 classes e uma probabilidade entre 0 e 1"""

    response = _classify(client, headers_aluno1)

    assert response.status_code == 200
    corpo = response.json()
    assert set(corpo) == {"intencao", "probabilidade"}
    assert corpo["intencao"] in CLASSES
    assert 0 <= corpo["probabilidade"] <= 1


def test_classify_reconhece_intencoes_claras(client: TestClient, headers_aluno1: dict):
    """
    Mensagens no estilo do dataset de treino caem na intenção certa. Se o modelo for
    trocado por um arquivo errado ou desatualizado, este teste falha
    """

    casos = {
        "I forgot my password and can't log in": "acesso_recuperar_senha",
        "how do I get a copy of my invoice?": "financeiro_emitir_boleto",
        "I want to talk to a real person": "suporte_atendente_humano",
    }

    previstas = {
        texto: _classify(client, headers_aluno1, texto).json()["intencao"]
        for texto in casos
    }

    assert previstas == casos


def test_classify_recusa_texto_vazio(client: TestClient, headers_aluno1: dict):
    """Texto só com espaços vira vazio depois do strip e é recusado com 422"""

    response = _classify(client, headers_aluno1, "   ")

    assert response.status_code == 422


def test_classify_recusa_texto_longo_demais(client: TestClient, headers_aluno1: dict):
    """Textos acima de 2000 caracteres são recusados antes de chegar ao modelo"""

    response = _classify(client, headers_aluno1, "a" * 2001)

    assert response.status_code == 422


def test_classify_recusa_campo_extra(client: TestClient, headers_aluno1: dict):
    """Campos não declarados no schema são recusados (extra="forbid")"""

    response = client.post(
        "/classify",
        json={"texto": "I forgot my password", "intencao": "forjada"},
        headers=headers_aluno1,
    )

    assert response.status_code == 422


def test_classify_retorna_429_apos_exceder_o_limite(
    client: TestClient, headers_aluno1: dict
):
    """A 21ª chamada no mesmo minuto é bloqueada com 429"""

    status_chamadas = [
        _classify(client, headers_aluno1).status_code for _ in range(LIMITE_CLASSIFY)
    ]
    bloqueada = _classify(client, headers_aluno1)

    assert status_chamadas == [200] * LIMITE_CLASSIFY
    assert bloqueada.status_code == 429
