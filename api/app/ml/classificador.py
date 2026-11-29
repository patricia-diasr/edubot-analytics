"""
Carrega o classificador de intenções treinado no notebook do TP4
(eda/classificacao_edubot_tp4.ipynb) e expõe uma função para classificar um texto
"""

import logging
from functools import lru_cache
from pathlib import Path
import joblib
from sklearn.pipeline import Pipeline

logger = logging.getLogger(__name__)

MODELO_PATH = Path(__file__).resolve().parent / "modelo_intencao.joblib"


@lru_cache(maxsize=1)
def carregar_modelo() -> Pipeline:
    """
    Lê o modelo do disco uma única vez. As chamadas seguintes devolvem o mesmo objeto
    da memória (lru_cache).

    O joblib usa pickle, que executa código ao carregar o arquivo. Por isso o caminho é
    fixo e aponta só para o arquivo versionado no repositório. Nunca deve vir de entrada
    do usuário ou de configuração externa
    """

    modelo = joblib.load(MODELO_PATH)
    logger.info(
        "Classificador de intenções carregado: %d classes", len(modelo.classes_)
    )
    return modelo


def classificar(texto: str) -> tuple[str, float]:
    """
    Devolve a intenção mais provável e a probabilidade dela, entre 0 e 1
    """

    modelo = carregar_modelo()
    probabilidades = modelo.predict_proba([texto])[0]
    indice = int(probabilidades.argmax())
    return str(modelo.classes_[indice]), float(probabilidades[indice])
