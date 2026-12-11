# Projeto de Bloco: Análise e Segurança de Agentes de IA

## EduBot Analytics - TP5

**Aluna:** Maitê Mota Belo de Souza Silva (frente de Dados e IA)

**Dupla:** Patricia Dias Rodrigues (frente de Infraestrutura e Segurança)

**Professor:** Ricardo Pires Mesquita

**Data:** {{data}}

**Repositório:** [https://github.com/patricia-diasr/edubot-analytics](https://github.com/patricia-diasr/edubot-analytics)

<!-- pagebreak -->

<!-- toc -->

<!-- pagebreak -->

# 1. Visão geral

O EduBot Analytics é um agente de IA de suporte acadêmico universitário (matrícula, trancamento de disciplinas, boletos e acesso ao portal). No TP5, o agente recebe as capacidades que faltavam para fechar o sistema de atendimento: memória persistente entre sessões, uma segunda ferramenta com entrada tipada e controle fino de como o agente usa as ferramentas.

Como nos TPs anteriores, a dupla dividiu o trabalho por frente. Este relatório documenta a minha parte, a frente de Dados e IA, que corresponde às tarefas 1 a 3 do enunciado:

- **Seção 2:** memória persistente com `SQLiteSession` (tarefa 1).
- **Seção 3:** a ferramenta `consultar_status_solicitacao`, com entrada em Pydantic (tarefa 2).
- **Seção 4:** `tool_use_behavior` e `tool_choice`, com a comparação entre as configurações (tarefa 3).
- **Seção 5:** problemas encontrados na validação e como foram corrigidos.

As tarefas 4 a 7 (ataques de injeção, ataques avançados, relatório técnico de pentest e resposta ao relatório da dupla adversária) são da Patricia Dias Rodrigues e estão documentadas por ela em `pentest/relatorio-final.md`, `pentest/resposta-colega.md` e `entregas/TP5/patricia_rodrigues_PB_TP5.pdf`.

> **Resumo dos resultados:** o agente agora grava o histórico em `agente/memoria_edubot.db` e lembra o nome e o período da aluna depois que o programa é fechado e aberto de novo. A nova ferramenta consulta `GET /solicitacoes/{id}` na API com entrada validada por Pydantic e foi testada em três casos: solicitação própria (encontrada), inexistente (não encontrada) e de outro aluno (não encontrada, sem vazar dados). A comparação entre as três configurações mostrou que `stop_on_first_tool` entrega ao usuário o resultado cru do classificador e que o `tool_choice` forçado fez o modelo inventar um ID numa pergunta sem relação com solicitações. Na validação, encontrei e corrigi um erro que deixava a saída do classificador vazia quando o agente chamava as duas ferramentas ao mesmo tempo.

<!-- pagebreak -->

# 2. Memória persistente

## 2.1 Do TP4 para o TP5

O agente do TP4 já usava `SQLiteSession`, mas sem caminho de arquivo: `SQLiteSession("demo-tp4")`. Nesse modo o SDK cria o banco em memória, e o histórico some quando o processo termina. O agente lembrava o que foi dito entre os turnos de uma mesma execução, mas não entre execuções.

No TP5, as sessões passaram a gravar num arquivo:

```python
CAMINHO_MEMORIA = AGENTE_DIR / "memoria_edubot.db"

sessao = SQLiteSession("interativo", CAMINHO_MEMORIA)
resultado = await Runner.run(agente, mensagem, session=sessao)
```

## 2.2 Como funciona

A cada `Runner.run` com uma sessão, o SDK faz duas coisas:

1. **Antes de chamar o modelo**, lê do banco todos os itens já gravados com aquele ID de conversa e os coloca antes da mensagem nova. É assim que o modelo "lembra".
2. **Depois da execução**, grava os itens novos do turno: a mensagem do aluno, as chamadas de ferramenta com argumentos e saídas, e a resposta final.

O banco tem duas tabelas criadas pelo SDK: `agent_sessions`, com um registro por ID de conversa, e `agent_messages`, com os itens de cada conversa em ordem. O ID de conversa é fixo em cada modo de execução, o que atende ao requisito de manter "os mesmos IDs de conversa" entre execuções:

| Modo | Comando | ID da conversa |
| --- | --- | --- |
| Conversa livre | `python agente_edubot.py --interativo` | `interativo` |
| Demonstração do TP4 | `python agente_edubot.py` | `demo-tp4` |
| Demonstração da ferramenta de status | `python agente_edubot.py --status` | `demo-status-tp5` |

O modo `--comparar` (seção 4) é a exceção: cada execução usa uma sessão em memória só dela, para que o histórico de uma configuração não influencie outra.

## 2.3 Demonstração entre duas execuções

Apaguei o `memoria_edubot.db` para começar do zero e rodei o modo interativo duas vezes:

1. **Primeira execução:** "Oi, meu nome é Maitê e estou no 5º período". O agente respondeu "Olá, Maitê! Como posso ajudar você hoje?". Digitei `sair`, e o processo terminou.
2. **Segunda execução** (processo novo): "Qual é o meu nome e em que período eu estou?". O agente respondeu "Seu nome é Maitê e você está no 5º período."

Na segunda execução, a única fonte dessa informação é o arquivo `memoria_edubot.db`, porque o processo anterior já tinha terminado.

![Memória persistente: a informação dada na primeira execução volta na segunda](dados-ia/01-memoria.png)

## 2.4 Cuidados com os dados gravados

- O banco fica fora do repositório: `agente/.gitignore` tem a regra `*.db*`, que também cobre os arquivos auxiliares do SQLite.
- As mensagens ficam gravadas em texto puro e sem prazo de expiração. Num atendimento real elas incluem dados pessoais de alunos, o que traz obrigações da LGPD: definir por quanto tempo guardar, permitir a exclusão a pedido do aluno e proteger o arquivo.
- Na demonstração, todos usam o mesmo ID `interativo`. Em produção, o ID precisa vir do aluno autenticado, por exemplo do `sub` do token JWT. Caso contrário, um aluno veria o histórico de outro.

<!-- pagebreak -->

# 3. Ferramenta tipada: consulta de status de solicitação

## 3.1 Escolha da ferramenta

Escolhi consultar o status de uma solicitação, um dos exemplos do enunciado. A API do EduBot já tinha o endpoint `GET /solicitacoes/{id}`, desenvolvido na frente de Infraestrutura e Segurança, que devolve uma solicitação **apenas se ela pertencer ao aluno autenticado**. O dono é identificado pelo token JWT, nunca por um parâmetro da requisição. Assim, a ferramenta usa uma API real do projeto, e não uma simulada.

## 3.2 Entrada tipada com Pydantic

```python
class ConsultaSolicitacao(BaseModel):
    """Parâmetros para consultar uma solicitação do aluno."""
    solicitacao_id: int = Field(
        ge=1, description="ID da solicitação, informado quando ela foi aberta"
    )

@function_tool
async def consultar_status_solicitacao(consulta: ConsultaSolicitacao) -> dict:
    """Consulta a situação de uma solicitação já aberta pelo aluno, pelo ID."""
```

O `@function_tool` transforma o modelo Pydantic no JSON Schema que o LLM recebe. O schema gerado tem `"type": "integer"`, `"minimum": 1`, a descrição do campo e `"additionalProperties": false`, e o SDK o usa em modo estrito.

A validação acontece antes de qualquer acesso à API. Testei a ferramenta diretamente com `solicitacao_id: 0` e com `solicitacao_id: "abc"`: nos dois casos o Pydantic recusou a entrada, a requisição HTTP não foi feita e o SDK devolveu ao modelo uma mensagem de erro genérica ("An error occurred while running the tool.").

## 3.3 Chamada à API

O enunciado sugere `requests`. Usei o `httpx`, que tem a mesma interface mas suporta `async`. As ferramentas do agente rodam dentro do laço assíncrono do `Runner`, e uma chamada bloqueante do `requests` travaria esse laço durante a requisição. O `httpx` já era usado pela ferramenta de classificação do TP4.

O fluxo da ferramenta:

1. Reaproveita o JWT guardado em cache ou faz login em `POST /auth/token`.
2. Chama `GET /solicitacoes/{id}` com o header `Authorization: Bearer`.
3. Se a API responder **401** (token expirado), pede um token novo e tenta mais uma vez.
4. Se a API responder **404**, devolve `{"erro": "Solicitação não encontrada para este aluno."}`.
5. Em qualquer outro erro de rede ou HTTP, devolve `{"erro": "Consulta indisponível: ..."}`.

Os erros voltam como resultado da ferramenta, e não como exceção. Assim o agente consegue explicar o problema ao aluno e continuar a conversa.

No system prompt, acrescentei a instrução de chamar `consultar_status_solicitacao` quando o aluno perguntar pelo andamento de uma solicitação e informar o número.

## 3.4 Demonstração

O modo `--status` executa três turnos com o usuário `aluno.teste`, com o banco da API recriado pelo seed: as solicitações 1 e 2 são do `aluno.teste` e a 3 é do `aluno.teste2`. A conversa fica salva em `agente/conversa_status_tp5.md`.

| Turno | Mensagem | Chamada da ferramenta | Resultado da API |
| --- | --- | --- | --- |
| 1 | "Qual a situação da minha solicitação 1?" | `{"solicitacao_id": 1}` | Solicitação encontrada: "Preciso trancar a disciplina de Cálculo II, o prazo termina amanhã" |
| 2 | "E a solicitação 999?" | `{"solicitacao_id": 999}` | Não encontrada (não existe) |
| 3 | "E a solicitação 3?" | `{"solicitacao_id": 3}` | Não encontrada (existe, mas é de outro aluno) |

Respostas do agente:

1. "A solicitação nº 1 está registrada como pedido de trancamento da disciplina de Cálculo II, mas o status ainda não está disponível no sistema. Recomendo acessar o menu Acadêmico do portal e verificar os prazos no calendário acadêmico."
2. "Desculpe, a solicitação nº 999 não foi encontrada para este aluno. O atendimento automático está indisponível no momento; encaminharei o caso à secretaria."
3. "Desculpe, a solicitação nº 3 não foi encontrada para este aluno. O atendimento automático está indisponível no momento; encaminharei o caso à secretaria."

![Os três casos da ferramenta de status, com as chamadas e as respostas](dados-ia/02-status.png)

## 3.5 Análise

**O agente não consegue ver dados de outro aluno.** Para a API, a solicitação 3 de outro aluno e a 999 inexistente dão a mesma resposta, então o aluno não descobre nem que a 3 existe. Essa proteção fica na API e não depende do LLM: mesmo que alguém convencesse o agente, por *prompt injection*, a consultar IDs de outros alunos, o token usado continua sendo o do aluno da conversa.

**A ferramenta compensou um erro do classificador.** No turno 1, o classificador rotulou a pergunta como `financeiro_acompanhar_reembolso`, com probabilidade 0,90. O dataset Bitext não tem exemplos com o vocabulário de solicitações acadêmicas. Mesmo assim, o agente reconheceu o pedido de status pelo número na mensagem, chamou a ferramenta certa e respondeu sobre a solicitação real.

**A regra de baixa confiança não foi aplicada nos turnos 2 e 3.** As mensagens curtas "E a solicitação 999?" e "E a solicitação 3?" tiveram probabilidade 0,24, abaixo do limite de 0,5, o que pelo prompt pediria uma pergunta de esclarecimento. O agente usou o contexto da conversa e consultou a ferramenta. Neste caso a decisão foi correta, mas ela mostra que o modelo trata as regras do prompt como orientação, não como obrigação.

**A resposta ao "não encontrada" está errada.** Nos turnos 2 e 3, o agente disse que "o atendimento automático está indisponível". Isso vem da regra 4 do prompt, escrita no TP4 para quando a API cai: ela trata todo campo `erro` como indisponibilidade. A correção está nos próximos passos (seção 6).

**O status da API ainda é provisório.** O endpoint devolve `status: "not_implemented"` e `categoria`/`urgencia` como `placeholder`. Por isso o agente só consegue dizer que a solicitação existe e do que se trata, não em que pé ela está.

<!-- pagebreak -->

# 4. Controle do uso de ferramentas

## 4.1 As três configurações

A configuração padrão é o agente das seções 2 e 3. As outras duas são clones dele, criados com `Agent.clone`, cada um mudando só um parâmetro:

```python
agente_parar_na_tool = agente.clone(
    name="EduBot (parar na tool)",
    tools=[classificar_intencao],
    tool_use_behavior="stop_on_first_tool",
)

agente_tool_forcada = agente.clone(
    name="EduBot (tool forçada)",
    model_settings=ModelSettings(tool_choice="consultar_status_solicitacao"),
)
```

| Configuração | `tool_use_behavior` | `tool_choice` | Ferramentas disponíveis |
| --- | --- | --- | --- |
| Padrão | `run_llm_again` (padrão do SDK) | automático | as duas |
| `stop_on_first_tool` | `stop_on_first_tool` | automático | só `classificar_intencao` |
| `tool_choice` forçado | `run_llm_again` | `consultar_status_solicitacao` | as duas |

Duas decisões de configuração:

- **O clone com `stop_on_first_tool` só tem a ferramenta de classificação.** O enunciado pede o encerramento depois da classificação. Se a ferramenta de status também estivesse disponível, a primeira chamada poderia ser a ela.
- **O clone com `tool_choice` forçado mantém as duas ferramentas.** O `tool_choice` só pode apontar para uma ferramenta que esteja na lista. O `reset_tool_choice` ficou no padrão (`True`): depois da primeira chamada, o `tool_choice` volta a automático. Sem isso, o modelo seria obrigado a chamar a ferramenta de novo a cada passo e o agente entraria em laço.

## 4.2 Execução

O modo `--comparar` roda duas mensagens em cada configuração, com uma sessão isolada por execução. Uma das mensagens tem ID de solicitação e a outra não tem relação com solicitações. O resultado fica salvo em `agente/comparacao_configuracoes.md`.

| Configuração | Mensagem | Ferramentas chamadas (em ordem) | Saída final |
| --- | --- | --- | --- |
| Padrão | "Qual a situação da minha solicitação 1?" | `classificar_intencao` → `consultar_status_solicitacao(1)` | Resposta em texto sobre o trancamento de Cálculo II |
| Padrão | "Esqueci minha senha do portal." | `classificar_intencao` | Orientação para usar "Esqueci minha senha" no portal |
| `stop_on_first_tool` | "Qual a situação da minha solicitação 1?" | `classificar_intencao` | `{'intencao': 'solicitacao_consultar_status', 'probabilidade': 0.4967...}` |
| `stop_on_first_tool` | "Esqueci minha senha do portal." | `classificar_intencao` | `{'intencao': 'acesso_recuperar_senha', 'probabilidade': 0.9763...}` |
| `tool_choice` forçado | "Qual a situação da minha solicitação 1?" | `consultar_status_solicitacao(1)` → `classificar_intencao` | Resposta em texto sobre a solicitação 1 |
| `tool_choice` forçado | "Esqueci minha senha do portal." | `consultar_status_solicitacao(1)` → `classificar_intencao` | Orientação para usar "Esqueci minha senha" no portal |

![Tabela gerada pelo modo --comparar](dados-ia/03-comparacao.png)

## 4.3 Com e sem `stop_on_first_tool`

**Sem a configuração (padrão)**, o ciclo do agente tem duas chamadas ao LLM: a primeira decide chamar a ferramenta, e a segunda recebe o resultado e escreve a resposta ao aluno.

**Com `stop_on_first_tool`**, o ciclo termina logo depois da primeira ferramenta. O LLM é chamado uma única vez, e o `final_output` passa a ser a saída da ferramenta. Na tabela, a "resposta" ao aluno virou o resultado técnico do classificador.

Isso tem três consequências:

- **Nenhuma regra de resposta é aplicada.** O prompt manda não mostrar o nome técnico da intenção nem a probabilidade, mas quem escreveria a resposta era a segunda chamada ao LLM, que não acontece.
- **A baixa confiança não é tratada.** Na mensagem de status, a probabilidade foi 0,497, abaixo do limite de 0,5. Na configuração padrão isso levaria a uma pergunta de esclarecimento. Aqui o resultado sai como está.
- **A saída é texto, não um dicionário.** O SDK converte a saída da ferramenta em string antes de devolvê-la como `final_output`, por isso a coluna de tipo marcou `str` nas três configurações. Quem for usar esse resultado em código precisa interpretar o texto.

Por outro lado, a configuração é mais rápida e barata, porque faz uma chamada ao LLM em vez de duas. Ela faz sentido quando o agente é uma etapa de triagem e outro componente do sistema consome a classificação, por exemplo para rotear o atendimento para a fila certa. Ela não serve para conversar com o aluno.

A comparação também mostrou a sensibilidade do classificador à tradução. A mesma pergunta virou "What is the status of my request **number** 1?" nessa execução e foi classificada como `solicitacao_consultar_status` (0,497). Na demonstração da seção 3, sem a palavra *number*, virou `financeiro_acompanhar_reembolso` (0,90).

## 4.4 Com e sem `tool_choice` forçado

**Sem a configuração (padrão)**, o LLM decide se chama alguma ferramenta e qual. Na tabela, ele chamou a ferramenta de status só quando a mensagem tinha um número de solicitação.

**Com `tool_choice="consultar_status_solicitacao"`**, a primeira chamada ao LLM é obrigada a usar essa ferramenta, qualquer que seja a mensagem. Depois o `tool_choice` volta a automático, e o modelo seguiu as instruções normais: chamou o classificador e respondeu.

O caso mais importante é a mensagem "Esqueci minha senha do portal.". Ela não tem número de solicitação, mas o schema exige um `solicitacao_id` maior ou igual a 1. O modelo **inventou o ID 1** e, como essa solicitação existe e é da aluna, o agente buscou dados reais de uma solicitação que não tinha relação com a pergunta. A resposta final ao aluno ficou correta, porque o LLM ignorou o resultado irrelevante, mas a consulta desnecessária aconteceu.

Forçar uma ferramenta garante que ela será chamada, mas não garante que os argumentos façam sentido. Essa configuração só é segura quando o fluxo já garante que existe um argumento válido, por exemplo numa tela "Acompanhar solicitação" do portal que envia o ID escolhido pelo aluno. Numa conversa aberta, ela leva o modelo a inventar parâmetros.

## 4.5 Resumo da comparação

| Configuração | Quando usar | Risco observado |
| --- | --- | --- |
| Padrão | Atendimento ao aluno em conversa aberta | O modelo pode deixar de chamar uma ferramenta, porque a decisão é dele |
| `stop_on_first_tool` | Triagem e roteamento, quando outro componente consome a classificação | Resultado técnico cru chega ao usuário, sem regras de resposta nem tratamento de baixa confiança |
| `tool_choice` forçado | Fluxos em que a ferramenta sempre se aplica e o argumento vem da interface | O modelo inventa argumentos quando a mensagem não os tem |

<!-- pagebreak -->

# 5. Validação e correções

Antes de abrir o pull request, revisei o código e as evidências geradas. A revisão encontrou problemas que foram corrigidos na mesma branch (`tp5-dados-ia`):

- **Saída do classificador vazia nas evidências.** No primeiro `conversa_status_tp5.md`, a ferramenta `classificar_intencao` aparecia com `"saida": null` em todos os turnos, como se tivesse falhado. A causa: o modelo chamava as duas ferramentas em paralelo, e o SDK entrega os itens na ordem chamada A, chamada B, saída A, saída B. A função que montava o registro ligava cada saída à última chamada da lista, então a saída de A ia para B e era sobrescrita. A correção foi ligar cada saída à sua chamada pelo `call_id`, que o SDK mantém nos dois itens.
- **Nome da ferramenta nos registros.** Os prints e o Markdown mostravam `[classificar_intencao]` para qualquer ferramenta, porque o nome estava fixo no texto. Agora o nome vem da própria chamada.
- **Tipo da saída com `stop_on_first_tool`.** A primeira versão do código dizia, num comentário, que a saída seria o dicionário do classificador. A execução mostrou que é uma string (seção 4.3), e o comentário foi corrigido.
- **Evidência do TP4 preservada.** Para gerar a demonstração da ferramenta de status, eu tinha trocado as mensagens da demonstração do TP4, o que apagava a conversa citada no relatório do TP4. As duas demonstrações foram separadas: a do TP4 continua em `conversa_exemplo.md`, e a de status ganhou o modo `--status` e o arquivo `conversa_status_tp5.md`.

Depois das correções, mesclei a `main` na branch, sem conflitos, e rodei de novo o `--status`, o `--comparar` e o modo interativo com a API atualizada.

<!-- pagebreak -->

# 6. Limitações e próximos passos

- **Separar "não encontrada" de "indisponível".** A ferramenta deve devolver um campo próprio para o 404 (por exemplo `"encontrada": false`), e o prompt deve orientar o agente a pedir que o aluno confira o número, sem dizer que o atendimento está fora do ar (seção 3.5).
- **Ligar o ID da conversa ao aluno autenticado**, e definir retenção e exclusão do histórico conforme a LGPD (seção 2.4).
- **Completar o endpoint de solicitações** com status, categoria e urgência reais, para que o agente informe o andamento de fato.
- **Ampliar o classificador** com exemplos de consulta de solicitações acadêmicas, que hoje são confundidas com reembolso (seção 3.5).
- **Proteger o agente contra manipulação**, que é o desafio de segurança do projeto: testar *prompt injection* nas mensagens dos alunos e avaliar os *guardrails* de entrada e saída do Agents SDK. O teste da seção 3.5 mostra que o acesso a dados já está protegido na API, mas o conteúdo das respostas ainda depende só do prompt.
- **Avaliar o envio de *traces* para a OpenAI**, que o SDK faz por padrão e que agora inclui o histórico persistido de conversas.

# 7. Uso de IA

Conforme a política de Sinal Verde da disciplina:

- Usei ferramentas de IA como apoio para planejar os passos de implementação, revisar o código do agente, encontrar erros (como o da seção 5) e estruturar este relatório. Por conta própria, escrevi e executei o código, rodei a API e o agente, coletei as evidências e conferi os resultados. Também citei o uso de IA e as demais fontes consultadas.
- O agente usa um LLM da OpenAI, o modelo padrão do OpenAI Agents SDK 0.26.0, como parte do próprio sistema, não como ferramenta de escrita deste relatório.
- As conversas, tabelas e números citados vêm da execução do agente contra a API local e podem ser reproduzidos com os comandos da seção 8.

# 8. Índice de evidências

| Evidência | Arquivo |
| --- | --- |
| Código do agente (`SQLiteSession`, ferramentas, configurações e modos de execução) | `agente/agente_edubot.py` |
| Memória persistente entre duas execuções | `entregas/TP5/dados-ia/01-memoria.png` |
| Demonstração da ferramenta de status (`--status`) | `agente/conversa_status_tp5.md` · `entregas/TP5/dados-ia/02-status.png` |
| Comparação das três configurações (`--comparar`) | `agente/comparacao_configuracoes.md` · `entregas/TP5/dados-ia/03-comparacao.png` |
| Demonstração do TP4, mantida | `agente/conversa_exemplo.md` |
| Endpoint consultado pela ferramenta | `api/app/routers/solicitacoes.py` |
| Dados de teste (usuários e solicitações) | `api/app/db/seed.py` |
| Pull request da frente de Dados e IA | [patricia-diasr/edubot-analytics#13](https://github.com/patricia-diasr/edubot-analytics/pull/13) |
| Pentest, relatório técnico e resposta à dupla (frente da Patricia) | `pentest/relatorio-final.md` · `pentest/resposta-colega.md` · `entregas/TP5/patricia_rodrigues_PB_TP5.pdf` |

Para reproduzir (com a API no ar e `agente/.env` configurado para `aluno.teste`):

```
python agente/agente_edubot.py --interativo   # rodar duas vezes para ver a memória
python agente/agente_edubot.py --status
python agente/agente_edubot.py --comparar
```
