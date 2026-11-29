from fastapi import APIRouter, Depends, Request
from app.core.config import settings
from app.core.docs import RESPOSTA_401, RESPOSTA_422, resposta_429
from app.core.rate_limit import limiter
from app.core.security import get_current_user
from app.ml.classificador import classificar
from app.models.db_models import User
from app.models.schemas import ClassifyRequest, ClassifyResponse

router = APIRouter(tags=["classify"])


@router.post(
    "/classify",
    response_model=ClassifyResponse,
    summary="Classificar a intenção de uma mensagem",
    responses={
        **RESPOSTA_401,
        **RESPOSTA_422,
        **resposta_429(settings.RATE_LIMIT_CLASSIFY),
    },
)
@limiter.limit(settings.RATE_LIMIT_CLASSIFY)
def classify(
    request: Request,
    payload: ClassifyRequest,
    current_user: User = Depends(get_current_user),
):
    """
    Passa o texto pelo classificador treinado no TP4 (TF-IDF + LogisticRegression) e
    devolve a intenção mais provável com a probabilidade.

    Não grava nada no banco: serve para consultar o modelo, por exemplo a partir do
    agente. A função é síncrona (`def`), então o FastAPI a executa numa thread
    separada e a predição não trava as outras requisições
    """

    intencao, probabilidade = classificar(payload.texto)
    return ClassifyResponse(intencao=intencao, probabilidade=probabilidade)
