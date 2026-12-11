"""
Agente de atendimento do EduBot (TP5), feito com o OpenAI Agents SDK.

O agente classifica as mensagens, consulta solicitações do aluno pela API e mantém
memória persistente entre processos usando SQLite.

Como rodar (com a API já no ar):
    python agente_edubot.py               # demo TP4 com 3 turnos, salva a conversa
    python agente_edubot.py --status      # demonstra os 3 casos da tool de status
    python agente_edubot.py --interativo  # conversa livre com memória persistente
    python agente_edubot.py --comparar   # compara as 3 configurações do agente
"""

import argparse
import asyncio
import json
import os
from datetime import datetime
from pathlib import Path
import httpx
from pydantic import BaseModel, Field
from agents import Agent, ModelSettings, Runner, SQLiteSession, function_tool
from agents.items import ToolCallItem, ToolCallOutputItem
from dotenv import load_dotenv

AGENTE_DIR = Path(__file__).resolve().parent
load_dotenv(AGENTE_DIR / ".env")

API_URL = os.getenv("EDUBOT_API_URL", "http://127.0.0.1:8000").rstrip("/")
API_USUARIO = os.getenv("EDUBOT_API_USUARIO", "aluno.teste")
API_SENHA = os.getenv("EDUBOT_API_SENHA")
MODELO_LLM = os.getenv("OPENAI_MODEL") or None  # None = modelo padrão do SDK

LIMIAR_CONFIANCA = 0.5

CAMINHO_MEMORIA = AGENTE_DIR / "memoria_edubot.db"

# --------------------------------------------------------------------------------------
# Acesso à API
# --------------------------------------------------------------------------------------

_token_cache: dict[str, str] = {}


class ConsultaSolicitacao(BaseModel):
    """Parâmetros para consultar uma solicitação do aluno."""
    solicitacao_id: int = Field(ge=1, description="ID da solicitação, informado quando ela foi aberta")

@function_tool
async def consultar_status_solicitacao(consulta: ConsultaSolicitacao) -> dict:
    """Consulta a situação de uma solicitação já aberta pelo aluno, pelo ID."""
    async with httpx.AsyncClient(timeout=10) as cliente:
        try:
            token = await _obter_token(cliente)
            url = f"{API_URL}/solicitacoes/{consulta.solicitacao_id}"
            resposta = await cliente.get(url, headers={"Authorization": f"Bearer {token}"})
            if resposta.status_code == 401:
                token = await _obter_token(cliente, renovar=True)
                resposta = await cliente.get(url, headers={"Authorization": f"Bearer {token}"})
            if resposta.status_code == 404:
                return {"erro": "Solicitação não encontrada para este aluno."}
            resposta.raise_for_status()
        except (httpx.HTTPError, RuntimeError) as erro:
            return {"erro": f"Consulta indisponível: {erro}"}
    return resposta.json()

async def _obter_token(cliente: httpx.AsyncClient, renovar: bool = False) -> str:
    """
    Faz login em POST /auth/token e guarda o JWT. O token vale 30 minutos: quando a API
    responde 401, a ferramenta pede um novo com renovar=True
    """

    if "jwt" in _token_cache and not renovar:
        return _token_cache["jwt"]
    if not API_SENHA:
        raise RuntimeError("EDUBOT_API_SENHA não definida no agente/.env")

    resposta = await cliente.post(
        f"{API_URL}/auth/token",
        data={"username": API_USUARIO, "password": API_SENHA},
    )
    resposta.raise_for_status()
    _token_cache["jwt"] = resposta.json()["access_token"]
    return _token_cache["jwt"]


@function_tool
async def classificar_intencao(texto: str) -> dict:
    """Classifica a intenção de uma mensagem do aluno usando o modelo treinado do EduBot.

    Args:
        texto: A mensagem do aluno, traduzida para o inglês.
    """

    # O decorator @function_tool lê a assinatura (texto: str) e a docstring acima para
    # montar a descrição da ferramenta que o LLM recebe. É esse texto que o modelo lê
    # para decidir quando chamar a ferramenta e o que enviar no parâmetro

    async with httpx.AsyncClient(timeout=10) as cliente:
        try:
            token = await _obter_token(cliente)
            resposta = await cliente.post(
                f"{API_URL}/classify",
                json={"texto": texto},
                headers={"Authorization": f"Bearer {token}"},
            )
            if resposta.status_code == 401:
                token = await _obter_token(cliente, renovar=True)
                resposta = await cliente.post(
                    f"{API_URL}/classify",
                    json={"texto": texto},
                    headers={"Authorization": f"Bearer {token}"},
                )
            resposta.raise_for_status()
        except (httpx.HTTPError, RuntimeError) as erro:
            # Devolver o erro como resultado (em vez de levantar a exceção) deixa o
            # agente avisar o aluno e seguir a conversa
            return {"erro": f"Classificador indisponível: {erro}"}

    resultado = resposta.json()
    resultado["confianca_baixa"] = resultado["probabilidade"] < LIMIAR_CONFIANCA
    return resultado


# --------------------------------------------------------------------------------------
# Agente
# --------------------------------------------------------------------------------------

INSTRUCOES = f"""
Você é o EduBot, assistente virtual da secretaria acadêmica de uma universidade.
Você atende alunos com dúvidas sobre matrícula, disciplinas, trancamento, boletos,
reembolsos, cadastro e acesso ao portal. Quando o aluno perguntar sobre o andamento/situação 
de uma solicitação e informar o número (ID), chame consultar_status_solicitacao com esse ID antes de responder.


Como trabalhar:
1. A cada mensagem nova do aluno, chame a ferramenta `classificar_intencao` antes de
   responder. O classificador foi treinado com mensagens em inglês, então envie
   sempre uma tradução fiel da mensagem para o inglês, mesmo que o aluno escreva em
   português.
2. Use a intenção retornada para decidir o próximo passo:
   - acesso_recuperar_senha: explique que a senha é redefinida pelo link "Esqueci
     minha senha" no portal do aluno.
   - financeiro_*: oriente pelo menu Financeiro do portal e peça o número da matrícula
     se precisar abrir uma solicitação.
   - disciplina_*, matricula_*, trancamento_*: oriente pelo menu Acadêmico e lembre
     que prazos seguem o calendário acadêmico.
   - suporte_atendente_humano ou feedback_reclamacao: acolha o aluno e diga que o
     pedido será encaminhado a um atendente humano da secretaria.
   - Outras intenções: responda de forma objetiva, com base no nome da intenção.
3. Se `confianca_baixa` for verdadeiro (probabilidade abaixo de {LIMIAR_CONFIANCA}),
   não presuma a intenção: faça uma pergunta curta para esclarecer o que o aluno
   precisa.
4. Se a ferramenta devolver `erro`, peça desculpas e diga que o atendimento
   automático está indisponível no momento.

Regras:
- Responda sempre no idioma do aluno, em no máximo 4 frases.
- Nunca invente prazos, valores, datas ou nomes de pessoas. Se o aluno pedir algo
  que você não sabe, diga que vai encaminhar para a secretaria.
- Não mostre ao aluno o nome técnico da intenção nem a probabilidade.
"""

agente = Agent(
    name="EduBot",
    instructions=INSTRUCOES,
    tools=[classificar_intencao, consultar_status_solicitacao],
    model=MODELO_LLM,
)

# Clone que encerra a execução na primeira ferramenta chamada. Com
# tool_use_behavior="stop_on_first_tool", o final_output passa a ser a saída da tool
# convertida em texto (o dict do classificador como string) e o LLM não escreve a
# resposta para o aluno. O tipo continua str, como nas outras configs; o que muda
# é o conteúdo: resultado técnico cru, não uma resposta redigida.
agente_parar_na_tool = agente.clone(
    name="EduBot (parar na tool)",
    tools=[classificar_intencao],
    tool_use_behavior="stop_on_first_tool",
)

# Clone que obriga o modelo a chamar consultar_status_solicitacao. As duas tools
# continuam disponíveis, porque o tool_choice só pode apontar para uma tool da lista.
# O reset_tool_choice fica no padrão (True): depois da chamada o tool_choice volta a
# "auto", o que evita um loop infinito de chamadas
agente_tool_forcada = agente.clone(
    name="EduBot (tool forçada)",
    model_settings=ModelSettings(tool_choice="consultar_status_solicitacao"),
)


# --------------------------------------------------------------------------------------
# Execução
# --------------------------------------------------------------------------------------

MENSAGENS_DEMO = [
    "Oi! Esqueci minha senha e não consigo entrar no portal do aluno.",
    "Consegui, obrigada! Agora preciso emitir a segunda via do boleto deste mês.",
    "O boleto veio com o valor errado e já é a terceira vez. Quero falar com uma "
    "pessoa de verdade.",
]

MENSAGENS_STATUS = [
    "Qual a situação da minha solicitação 1?",
    "E a solicitação 999?",
    "E a solicitação 3?",
]


def _chamadas_da_ferramenta(resultado) -> list[dict]:
    """Extrai do resultado do Runner o que o agente enviou e recebeu da ferramenta"""

    chamadas = []
    chamadas_por_id = {}
    for item in resultado.new_items:
        if isinstance(item, ToolCallItem):
            chamada = {
                "call_id": item.raw_item.call_id,
                "tool": item.raw_item.name,
                "entrada": json.loads(item.raw_item.arguments),
            }
            chamadas.append(chamada)
            chamadas_por_id[chamada["call_id"]] = chamada
        elif isinstance(item, ToolCallOutputItem) and chamadas:
            call_id = item.raw_item["call_id"]
            if call_id in chamadas_por_id:
                chamadas_por_id[call_id]["saida"] = item.output
    return chamadas


async def conversar(
    mensagens: list[str], session_id: str = "demo-tp4"
) -> list[dict]:
    """
    Executa um turno do agente para cada mensagem. A SQLiteSession guarda o histórico
    entre os turnos, então o agente lembra o que já foi dito
    """

    sessao = SQLiteSession(session_id, CAMINHO_MEMORIA)
    turnos = []
    for numero, mensagem in enumerate(mensagens, start=1):
        resultado = await Runner.run(agente, mensagem, session=sessao)
        turno = {
            "numero": numero,
            "aluno": mensagem,
            "ferramenta": _chamadas_da_ferramenta(resultado),
            "edubot": resultado.final_output,
        }
        _imprimir_turno(turno)
        turnos.append(turno)
    return turnos


def _imprimir_turno(turno: dict) -> None:
    print(f"\n--- Turno {turno['numero']} ---")
    print(f"Aluno:  {turno['aluno']}")
    for chamada in turno["ferramenta"]:
        print(f"  [{chamada['tool']}] {chamada['entrada']} -> {chamada.get('saida')}")
    print(f"EduBot: {turno['edubot']}")


def salvar_conversa(turnos: list[dict], caminho: Path, titulo: str) -> None:
    """Grava a conversa em Markdown, para usar como evidência no relatório"""

    linhas = [
        f"# {titulo}",
        "",
        f"Gerada em {datetime.now():%d/%m/%Y %H:%M} por `agente/agente_edubot.py`.",
        f"Modelo do agente: `{agente.model or 'padrão do OpenAI Agents SDK'}`.",
        "",
    ]
    for turno in turnos:
        linhas += [f"## Turno {turno['numero']}", "", f"**Aluno:** {turno['aluno']}", ""]
        for chamada in turno["ferramenta"]:
            linhas += [
                f"Chamada da ferramenta `{chamada['tool']}`:",
                "",
                "```json",
                json.dumps(
                    {"entrada": chamada["entrada"], "saida": chamada.get("saida")},
                    indent=2,
                    ensure_ascii=False,
                ),
                "```",
                "",
            ]
        linhas += [f"**EduBot:** {turno['edubot']}", ""]
    caminho.write_text("\n".join(linhas), encoding="utf-8")
    print(f"\nConversa salva em {caminho}")


CONFIGURACOES = [
    ("Padrão", agente),
    ("stop_on_first_tool", agente_parar_na_tool),
    ("tool_choice forçado", agente_tool_forcada),
]

MENSAGENS_COMPARACAO = [
    "Qual a situação da minha solicitação 1?",  # tem ID
    "Esqueci minha senha do portal.",  # sem ID: na config forçada o modelo inventa um
]


def _resumir(valor, limite: int = 80) -> str:
    """Texto de uma linha, cortado no limite, seguro para célula de tabela Markdown"""

    texto = valor if isinstance(valor, str) else json.dumps(valor, ensure_ascii=False)
    texto = " ".join(texto.split()).replace("|", "\\|")
    return texto if len(texto) <= limite else texto[: limite - 3] + "..."


async def comparar_configuracoes() -> list[dict]:
    """
    Roda cada mensagem de teste nas 3 configurações e monta uma tabela em Markdown.
    Cada execução usa uma SQLiteSession em memória só dela, para que o histórico de
    uma configuração não contamine a outra nem encha o memoria_edubot.db
    """

    linhas_tabela = [
        "| Config | Mensagem | Tools chamadas | Tipo da saída | Saída final |",
        "|---|---|---|---|---|",
    ]
    resultados = []
    for nome, ag in CONFIGURACOES:
        for numero, mensagem in enumerate(MENSAGENS_COMPARACAO, start=1):
            sessao = SQLiteSession(f"comparacao-{nome}-{numero}")  # banco em memória
            resultado = await Runner.run(ag, mensagem, session=sessao)
            chamadas = _chamadas_da_ferramenta(resultado)
            execucao = {
                "config": nome,
                "mensagem": mensagem,
                "tools": [
                    f"{c['tool']}({json.dumps(c['entrada'], ensure_ascii=False)})"
                    for c in chamadas
                ],
                "tipo": type(resultado.final_output).__name__,
                "saida": _resumir(resultado.final_output),
            }
            resultados.append(execucao)
            tools = "<br>".join(_resumir(t) for t in execucao["tools"]) or "nenhuma"
            linhas_tabela.append(
                f"| {nome} | {mensagem} | {tools} | `{execucao['tipo']}` | {execucao['saida']} |"
            )

    tabela = "\n".join(linhas_tabela)
    print(tabela)

    caminho = AGENTE_DIR / "comparacao_configuracoes.md"
    caminho.write_text(
        "\n".join([
            "# Comparação de configurações do agente EduBot (TP5)",
            "",
            f"Gerada em {datetime.now():%d/%m/%Y %H:%M} por "
            "`python agente_edubot.py --comparar`.",
            f"Modelo do agente: `{agente.model or 'padrão do OpenAI Agents SDK'}`.",
            "",
            tabela,
            "",
        ]),
        encoding="utf-8",
    )
    print(f"\nComparação salva em {caminho}")
    return resultados


async def modo_interativo() -> None:
    sessao = SQLiteSession("interativo", CAMINHO_MEMORIA)    # na modo_interativo()
    print("Converse com o EduBot. Digite 'sair' para encerrar.")
    while (mensagem := input("\nVocê: ").strip()).lower() != "sair":
        if mensagem:
            resultado = await Runner.run(agente, mensagem, session=sessao)
            print(f"EduBot: {resultado.final_output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--interativo", action="store_true", help="conversa livre")
    parser.add_argument(
        "--status", action="store_true", help="demonstra os casos da tool de status"
    )
    parser.add_argument(
        "--comparar", action="store_true", help="compara as 3 configurações do agente"
    )
    args = parser.parse_args()

    if args.interativo:
        asyncio.run(modo_interativo())
    elif args.comparar:
        asyncio.run(comparar_configuracoes())
    elif args.status:
        turnos = asyncio.run(conversar(MENSAGENS_STATUS, "demo-status-tp5"))
        salvar_conversa(
            turnos,
            AGENTE_DIR / "conversa_status_tp5.md",
            "Conversa de demonstração da tool de status (TP5)",
        )
    else:
        turnos = asyncio.run(conversar(MENSAGENS_DEMO))
        salvar_conversa(
            turnos,
            AGENTE_DIR / "conversa_exemplo.md",
            "Conversa de demonstração do agente EduBot (TP4)",
        )
