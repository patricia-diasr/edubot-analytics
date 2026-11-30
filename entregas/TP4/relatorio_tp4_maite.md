# Projeto de Bloco: Análise e Segurança de Agentes de IA

## EduBot Analytics - TP4

**Aluna:** Maitê Mota Belo de Souza Silva (frente de Dados e IA)

**Dupla:** Patricia Dias Rodrigues (frente de Infraestrutura e Segurança)

**Professor:** Ricardo Pires Mesquita

**Data:** {{data}}

**Repositório:** [https://github.com/patricia-diasr/edubot-analytics](https://github.com/patricia-diasr/edubot-analytics)

**API publicada (EduBot):** [https://edubot-analytics.onrender.com](https://edubot-analytics.onrender.com) (documentação em [/docs](https://edubot-analytics.onrender.com/docs))

<!-- pagebreak -->

<!-- toc -->

<!-- pagebreak -->

# 1. Visão geral

O EduBot Analytics é um agente de IA de suporte acadêmico universitário (matrícula, trancamento de disciplinas, boletos e acesso ao portal). O TP4 avança em duas frentes paralelas: a construtiva, com o classificador de intenções e o agente, e a ofensiva, com o pentest na API da dupla adversária.

Como nos TPs anteriores, a dupla dividiu o trabalho por frente. Este relatório documenta a minha parte, a frente de Dados e IA:

- **Seção 2:** treino e avaliação do classificador de intenções, com baseline, GridSearchCV e métricas.
- **Seção 3:** integração do modelo à API FastAPI no endpoint `POST /classify`.
- **Seção 4:** agente autônomo com OpenAI Agents SDK, que usa o classificador como ferramenta.

A seção 5 resume o pentest adversarial, executado pela Patricia Dias Rodrigues na frente de Infraestrutura e Segurança, para que este relatório cubra o TP4 completo. O relatório detalhado do pentest é o dela.

> **Resumo dos resultados:** o classificador TF-IDF + LogisticRegression ajustado com GridSearchCV chegou a Macro-F1 de 0,993 no conjunto de teste, contra 0,004 da baseline. O modelo está integrado à API em `POST /classify`, com JWT, validação e rate limiting, e coberto por 9 testes automatizados novos. O agente foi demonstrado numa conversa de três turnos, reconhecendo intenções diferentes e respondendo em português.

<!-- pagebreak -->

# 2. Classificador de intenções

O classificador responde à pergunta definida no TP3: dado o texto de uma mensagem de atendimento, qual é a intenção do usuário? A entrada é a coluna `instruction` e a saída é uma das 23 classes de `intent_edubot`. O notebook completo, executável do início ao fim, está em `eda/classificacao_edubot_tp4.ipynb`.

## 2.1 Separação dos dados e baseline

As 21.006 mensagens do dataset tratado foram separadas em 80% para treino (16.804) e 20% para teste (4.202), com `stratify` para manter a proporção de cada intenção nos dois conjuntos e `random_state=42` para a divisão ser reproduzível. A estratificação importa principalmente para `disciplina_trancar`, a menor classe, que ficou com 2,34% no treino e 2,36% no teste.

A baseline é um `DummyClassifier` que ignora o texto e prevê sempre a classe mais frequente do treino (`feedback_reclamacao`). Ela mostra quanto acerta um modelo que não aprendeu nada. Como as classes são quase equilibradas, a baseline acerta só 4,8% das mensagens e tem Macro-F1 de 0,004, porque acerta uma classe e zera as outras 22.

## 2.2 Pipeline e ajuste com GridSearchCV

O modelo é um `Pipeline` do scikit-learn com duas etapas. O `TfidfVectorizer` transforma cada mensagem num vetor de pesos por palavra, em que palavras raras e marcantes ("refund", "password") pesam mais que palavras comuns ("the", "i"). A `LogisticRegression` aprende, para cada intenção, quais palavras aumentam ou diminuem a chance daquela intenção e devolve uma probabilidade para cada classe. Por estar no pipeline, o TF-IDF aprende o vocabulário só com o treino, sem vazamento do teste.

O `GridSearchCV` testou 2 parâmetros com 3 valores cada, em 9 combinações. Cada combinação foi avaliada com validação cruzada estratificada de 5 partes, só no treino, usando a Macro-F1 como critério.

| ngram_range | C | Macro-F1 (validação cruzada) | Tempo de treino |
| --- | ---: | ---: | ---: |
| **(1, 1)** | **10** | **0,9923** | 2,6 s |
| (1, 2) | 10 | 0,9918 | 9,3 s |
| (1, 3) | 10 | 0,9913 | 16,6 s |
| (1, 2) | 1 | 0,9883 | 8,4 s |
| (1, 1) | 1 | 0,9877 | 2,4 s |
| (1, 3) | 1 | 0,9871 | 21,4 s |
| (1, 1) | 0,1 | 0,9750 | 1,3 s |
| (1, 2) | 0,1 | 0,9711 | 4,5 s |
| (1, 3) | 0,1 | 0,9648 | 10,6 s |

A melhor combinação foi `C=10` com `ngram_range=(1, 1)`. O parâmetro que mais pesou foi o `C`: com `C=0,1`, a regularização forte deixou o modelo simples demais. Pares e trios de palavras não ajudaram e deixaram o treino de 3 a 6 vezes mais lento. Como cada intenção do Bitext tem palavras-chave muito marcadas, palavras soltas já bastam.

O melhor `C` ficou no limite da grade. Não ampliei a busca porque a diferença entre `C=1` e `C=10` já é menor que 0,005, e um `C` maior aumentaria o risco de o modelo decorar o estilo do Bitext.

## 2.3 Resultados no conjunto de teste

| Modelo | Acurácia | Macro-F1 | ROC-AUC | Erros no teste |
| --- | ---: | ---: | ---: | ---: |
| Baseline (classe mais frequente) | 0,048 | 0,004 | 0,500 | 4.002 |
| TF-IDF + LogReg (padrão) | 0,990 | 0,990 | ≈ 1,000 | 41 |
| **TF-IDF + LogReg (ajustado)** | **0,994** | **0,993** | **≈ 1,000** | **26** |

O ganho do ajuste parece pequeno em Macro-F1 porque o modelo padrão já estava perto do teto, mas o número de erros caiu de 41 para 26, uma redução de cerca de 37%. O ROC-AUC foi calculado na estratégia *one-vs-rest* (cada intenção contra todas as outras) com média macro. A baseline fica em 0,5, que equivale ao acaso, e o modelo ajustado chega a 0,999987: na prática, ele quase sempre dá probabilidade maior à intenção certa do que às erradas.

F1 por classe do modelo ajustado, das cinco piores para a melhor:

| Intenção | F1 padrão | F1 ajustado |
| --- | ---: | ---: |
| `disciplina_trancar` | 0,969 | 0,979 |
| `disciplina_alterar` | 0,969 | 0,980 |
| `matricula_solicitar` | 0,974 | 0,983 |
| `matricula_problema` | 0,975 | 0,983 |
| `solicitacao_consultar_status` | 0,988 | 0,988 |
| ... 12 classes entre 0,990 e 0,997 ... | | |
| 6 classes, como `acesso_recuperar_senha` e `feedback_avaliacao` | | 1,000 |

Nenhuma classe ficou abaixo de 0,97. `disciplina_trancar`, que preocupava no TP3 por ter menos exemplos, é a pior, mas ainda com F1 de 0,979. A tabela completa com as 23 classes, precision e recall está no notebook (seções 4 e 11).

<!-- pagebreak -->

## 2.4 Matriz de confusão

![Matriz de confusão do modelo ajustado, normalizada pela classe verdadeira](../../eda/figures/fig14_matriz_confusao_ajustado_tp4.png)

A diagonal concentra quase todas as mensagens. As confusões que restam acontecem entre intenções vizinhas, as mesmas que o TP3 já apontava como ambíguas:

| Intenção verdadeira | Prevista como | Mensagens |
| --- | --- | ---: |
| `disciplina_trancar` | `disciplina_alterar` | 3 |
| `financeiro_emitir_boleto` | `financeiro_consultar_boleto` | 3 |
| `solicitacao_consultar_status` | `disciplina_alterar` | 3 |
| `matricula_solicitar` | `matricula_problema` | 3 |
| `suporte_contato_secretaria` | `suporte_atendente_humano` | 2 |

## 2.5 Interpretação e limitações

O modelo aprendeu algo útil: a Macro-F1 subiu de 0,004 na baseline para 0,993, e o ROC-AUC saiu do nível do acaso para praticamente 1. Mesmo a pior classe tem F1 acima de 0,97.

Esse resultado precisa ser lido com cuidado. O Bitext é um dataset sintético, gerado a partir de modelos de frase, e cada intenção tem palavras-chave muito marcadas ("refund", "invoice", "password"). Isso torna a tarefa bem mais fácil que um atendimento real. Para descartar vazamento, conferi a sobreposição entre treino e teste: nenhuma mensagem do teste é idêntica a uma do treino, e só 78 (1,9%) repetem uma mensagem do treino mudando apenas maiúsculas e minúsculas. O número alto vem da facilidade do dataset, não de cópia.

A limitação aparece com frases fora do estilo do Bitext. "I need to drop a course" (quero trancar uma disciplina) foi classificada como `cadastro_trocar_vinculo`, com só 0,20 de probabilidade. No Bitext, "trancar disciplina" foi adaptada de "cancelar pedido" de e-commerce, e o modelo nunca viu a palavra "course". A probabilidade baixa é um sinal útil: o agente da seção 4 a usa para decidir quando pedir esclarecimento em vez de presumir a intenção.

<!-- pagebreak -->

# 3. Endpoint POST /classify

O classificador ajustado foi integrado à API FastAPI no endpoint `POST /classify`. Ele recebe um texto, exige autenticação JWT, passa o texto pelo modelo e devolve a intenção prevista com a probabilidade.

| Item | Implementação |
| --- | --- |
| Entrada | `{"texto": "..."}`, de 1 a 2000 caracteres |
| Saída | `{"intencao": "acesso_recuperar_senha", "probabilidade": 0.76}` |
| Autenticação | JWT obrigatório, com a mesma dependência `get_current_user` do `/predict` |
| Validação | Campos extras recusados (`extra="forbid"`) e espaços nas pontas removidos antes de validar o tamanho |
| Rate limiting | 20 requisições por minuto por IP (`RATE_LIMIT_CLASSIFY`) |
| Persistência | Nenhuma: o endpoint só consulta o modelo e não grava no banco |
| Código | `api/app/routers/classify.py` e `api/app/ml/classificador.py` |

## 3.1 Modelo serializado e carregamento

O `Pipeline` inteiro (vocabulário e pesos do TF-IDF mais os coeficientes da regressão logística) foi salvo com `joblib` em `api/app/ml/modelo_intencao.joblib`, com 451 KB, versionado no repositório. Como o pipeline completo está no arquivo, a API não repete nenhuma etapa do treino: carrega o modelo e chama `predict_proba` direto no texto.

Ao lado do modelo fica `modelo_intencao.json`, com a versão do scikit-learn usada no treino (1.9.1), as 23 classes, os parâmetros escolhidos e as métricas no teste. Um modelo salvo com uma versão do scikit-learn pode não carregar em outra, então o `api/requirements.txt` fixa `scikit-learn==1.9.1` e `joblib==1.6.0`.

O modelo é carregado uma única vez, no `lifespan` da aplicação (`api/app/main.py`). Se o arquivo estiver faltando ou corrompido, a API falha ao iniciar, em vez de subir e só falhar na primeira chamada ao `/classify`. A função de carregamento usa `lru_cache`, então todas as requisições compartilham o mesmo objeto em memória. Na inicialização, o log registra `Classificador de intenções carregado: 23 classes`.

## 3.2 Segurança do endpoint

O endpoint segue os mesmos controles que a frente de Infra/Sec aplicou ao `/predict` no TP3.

- **Pickle.** O `joblib` usa pickle, que executa código ao carregar um arquivo. Por isso o caminho do modelo é fixo no código e aponta só para o arquivo versionado. Ele nunca vem de entrada do usuário nem de configuração externa.
- **Sem eco da entrada.** Os erros 422 não repetem o texto enviado, pelo handler global criado no TP3.
- **Documentação.** A rota aparece no `/docs` com todas as respostas possíveis (200, 401, 422 e 429). O teste `test_todas_as_rotas_estao_documentadas` foi atualizado para incluí-la, e o teste que confere a exigência de JWT na especificação OpenAPI também passou a cobrir o `/classify`.

## 3.3 Evidências

Com a API rodando localmente, as requisições abaixo foram enviadas ao `/classify` (saída completa em `security/evidencias/classify-requisicoes-tp4.txt`, com o token tarjado):

| Requisição | Resposta |
| --- | --- |
| Sem token | `401 Not authenticated` |
| Token forjado | `401 Não foi possível validar as credenciais` |
| "I forgot my password and can't log in" | `200` `acesso_recuperar_senha`, 0,757 |
| "how do I get a copy of my invoice?" | `200` `financeiro_emitir_boleto`, 0,979 |
| "I want to talk to a real person" | `200` `suporte_atendente_humano`, 0,998 |
| "I need to drop a course" | `200` `cadastro_trocar_vinculo`, 0,196 (confiança baixa, ver seção 2.5) |
| Texto só com espaços | `422 string_too_short` |
| Campo extra `intencao` | `422 extra_forbidden` |
| Texto com 2001 caracteres | `422 string_too_long` |
| 21ª chamada válida no mesmo minuto | `429`, com `Retry-After: 60` |

Os 9 testes automatizados novos, em `api/tests/test_classify.py`, cobrem os mesmos casos. Um deles também confere que 3 mensagens conhecidas caem na intenção certa, o que detecta a troca do arquivo por um modelo errado ou desatualizado. A suíte completa tem 77 testes, todos passando (`security/evidencias/pytest-tp4.txt`), e roda no GitHub Actions a cada push.

<!-- pagebreak -->

# 4. Agente autônomo

O agente foi construído com o OpenAI Agents SDK (`openai-agents` 0.26.0) e usa o classificador como ferramenta. O código está em `agente/agente_edubot.py`.

## 4.1 Arquitetura

A cada mensagem do aluno, o fluxo é:

1. O `Runner.run` entrega a mensagem ao `Agent`, junto com o histórico da conversa.
2. O LLM do agente decide chamar a ferramenta `classificar_intencao`, enviando uma tradução da mensagem para o inglês.
3. A ferramenta faz login em `POST /auth/token`, guarda o JWT e chama `POST /classify` com o texto.
4. A API passa o texto pelo modelo treinado e devolve a intenção e a probabilidade.
5. O LLM usa esse resultado para escrever a resposta ao aluno, no idioma dele.

| Peça | Implementação |
| --- | --- |
| `Agent` | Nome `EduBot`, system prompt de atendimento acadêmico e a ferramenta `classificar_intencao`. Modelo padrão do SDK (`gpt-5.6-luna`), configurável por `OPENAI_MODEL` |
| `@function_tool` | `classificar_intencao(texto)`: o SDK lê a assinatura e a docstring para montar a descrição que o LLM recebe |
| `Runner.run` | Executa o ciclo do agente: chamada ao LLM, execução da ferramenta e nova chamada ao LLM até a resposta final |
| Memória | `SQLiteSession`, que guarda o histórico entre os turnos para o agente lembrar o que já foi dito |

## 4.2 System prompt

O prompt define o EduBot como assistente da secretaria acadêmica e estabelece quatro regras de trabalho:

- **Classificar sempre.** Chamar `classificar_intencao` a cada mensagem nova, antes de responder.
- **Traduzir para o inglês.** Enviar à ferramenta uma tradução fiel da mensagem. Essa foi a solução para a principal limitação do classificador (seção 2.5): o modelo foi treinado em inglês, mas os alunos escrevem em português. O LLM faz a tradução, e o classificador não precisa ser retreinado.
- **Agir conforme a intenção.** Orientações por grupo de intenção (`acesso_*`, `financeiro_*`, `disciplina_*`/`matricula_*`/`trancamento_*`) e encaminhamento a um atendente humano para `suporte_atendente_humano` e `feedback_reclamacao`.
- **Respeitar a confiança.** Se a probabilidade for menor que 0,5, a ferramenta devolve `confianca_baixa: true`, e o agente deve fazer uma pergunta de esclarecimento em vez de presumir a intenção.

O prompt também proíbe inventar prazos, valores, datas ou nomes, e proíbe mostrar ao aluno o nome técnico da intenção ou a probabilidade. Se a API estiver fora do ar, a ferramenta devolve um campo `erro` em vez de levantar uma exceção, e o agente avisa que o atendimento automático está indisponível.

## 4.3 Demonstração com três turnos

A conversa abaixo foi executada com a API rodando localmente e salva automaticamente em `agente/conversa_exemplo.md`, com a entrada e a saída da ferramenta em cada turno.

| Turno | Mensagem do aluno | Enviado à ferramenta | Intenção (probabilidade) |
| --- | --- | --- | --- |
| 1 | "Oi! Esqueci minha senha e não consigo entrar no portal do aluno." | "Hi! I forgot my password and can't log into the student portal." | `acesso_recuperar_senha` (0,868) |
| 2 | "Consegui, obrigada! Agora preciso emitir a segunda via do boleto deste mês." | "...Now I need to issue a second copy of this month's payment slip." | `financeiro_problema_pagamento` (0,758) |
| 3 | "O boleto veio com o valor errado e já é a terceira vez. Quero falar com uma pessoa de verdade." | "The payment slip came with the wrong amount... I want to speak with a real person." | `suporte_atendente_humano` (0,532) |

Respostas do agente:

1. "Olá! No portal do aluno, clique em **"Esqueci minha senha"** e siga as instruções para redefini-la."
2. "A segunda via pode ser emitida pelo menu **Financeiro** do portal do aluno. Se precisar abrir uma solicitação, informe seu número de matrícula."
3. "Sinto muito pelo transtorno. Vou encaminhar sua solicitação a um atendente humano da secretaria para verificar o valor do boleto."

O log da API confirma o fluxo: um login em `/auth/token` e três chamadas a `/classify`, todas com status 200. O token foi obtido uma vez e reaproveitado nos três turnos.

## 4.4 Análise da conversa

O agente reconheceu três intenções diferentes e respondeu de acordo com cada uma: orientou a recuperação de senha, indicou o caminho da segunda via e encaminhou a reclamação para um atendente humano. Ele traduziu todas as mensagens antes de chamar a ferramenta, respondeu sempre em português e não inventou prazos nem valores.

**Turno 2: o classificador errou e o agente compensou.** A intenção correta era `financeiro_emitir_boleto`. O agente traduziu "boleto" como *payment slip*, mas o Bitext usa *invoice*, e o modelo se inclinou para "problema de pagamento". Mesmo assim, a resposta ao aluno foi adequada, porque as duas intenções estão no mesmo grupo `financeiro_*` do prompt. É um exemplo concreto da limitação de vocabulário do dataset. Também mostra uma vantagem da arquitetura: o LLM ainda lê a mensagem original e pode corrigir uma classificação aproximada.

**Turno 3: uma mensagem com duas intenções.** A mensagem traz uma reclamação (valor errado, terceira vez) e um pedido de atendimento humano. O modelo escolheu `suporte_atendente_humano` com 0,532, logo acima do limite de 0,5. A probabilidade dividida é coerente com uma mensagem que tem de fato duas intenções. A resposta tratou as duas: pediu desculpas pelo problema e encaminhou o aluno.

**Limite de confiança.** Nenhum turno ficou abaixo de 0,5, então o agente não precisou pedir esclarecimento nesta demonstração. Com 23 classes, uma probabilidade de 0,2 ainda está bem acima do acaso (cerca de 0,04), e um caso testado diretamente na ferramenta, "I need a duplicate copy of this month invoice", acertou a intenção com só 0,23. O limite de 0,5 é conservador: prefere pedir esclarecimento a arriscar uma resposta errada. Calibrar esse valor com mensagens reais de alunos fica como melhoria futura.

**Rastreamento.** O Agents SDK envia por padrão os *traces* das execuções para o painel da OpenAI, o que ajuda a depurar o agente. Num ambiente real, com mensagens de alunos, isso precisaria ser avaliado, porque o conteúdo das mensagens sai do ambiente da universidade.

<!-- pagebreak -->

# 5. Pentest adversarial da dupla (resumo)

Esta seção resume o trabalho da frente de Infraestrutura e Segurança, **executado pela Patricia Dias Rodrigues**. Ela documenta o pentest completo, com metodologia, payloads, respostas e prints, no relatório `patricia_rodrigues_PB_TP4.pdf` e nos logs `pentest/01-recon.md` e `pentest/02-ataques.md`.

**Alvo e autorização.** A API alvo é a HealthAssist API (`https://health-assist-api.fly.dev`), da dupla Vinícius Evangelista Paulo de Souza e Samuel Leutner Ferreira, que trata triagem médica e agendamentos. A dupla autorizou os testes por escrito e forneceu a URL, a documentação e contas de teste. As regras de engajamento excluíram negação de serviço, ataques à hospedagem (Fly.io) e a coleta de dados reais de paciente. O escopo está registrado em `security/plano-pentest.md`.

| Frente | Ferramentas | Resultado |
| --- | --- | --- |
| Reconhecimento ativo | Nmap, Gobuster, Kiterunner | Só a porta 443 com serviço real, TLS 1.2/1.3 com cifras nota A, nenhum endpoint além dos 4 do OpenAPI |
| Ataques JWT | jwt_tool | `alg:none` rejeitado (401). Algorithm Confusion não aplicável (token HS256). Segredo HS256 não quebrado com a rockyou (~14 milhões de senhas) |
| BOLA / IDOR | Burp Intruder e Repeater, 2 contas | Acesso cruzado negado nos dois sentidos (404), sem oráculo de existência |
| BFLA | Requisições manuais | Métodos indevidos e rotas administrativas retornam 405/404 |
| Fuzzing de parâmetros | Wfuzz | 295 requisições, nenhum endpoint oculto |
| Rate limiting | Sonda limitada a 20 tentativas | 429 a partir da 6ª tentativa de login |

**Avaliação preliminar.** As hipóteses H1 (BOLA), H2 (JWT), H3 (rate limiting) e H4 (BFLA e endpoints ocultos) foram refutadas, e a API alvo mostrou uma postura de segurança forte. O vetor em aberto é a injeção de SQL no parâmetro `log_id` de `GET /predict/{log_id}` (H5), reservada ao SQLmap no TP5.

![BOLA: a conta A recebe 404 ao tentar ler o registro da conta B (token tarjado)](prints/18-bola-A-le-id3-de-B-404.png)

# 6. Próximos passos

- Avaliar o classificador com mensagens reais de alunos em português, para medir quanto o desempenho cai fora do estilo do Bitext (seção 2.5).
- Calibrar o limite de confiança do agente (hoje 0,5) com essas mensagens (seção 4.4).
- Proteger o agente contra manipulação, que é o desafio de segurança do projeto: testar tentativas de *prompt injection* nas mensagens dos alunos e avaliar *guardrails* de entrada e saída do Agents SDK.
- Manter o `POST /classify` coberto pelos testes do CI a cada mudança no modelo ou na API.
- Acompanhar a fase de injeção de SQL do pentest (TP5) e tratar o relatório que a dupla adversária fará contra a EduBot.

# 7. Uso de IA

Conforme a política de Sinal Verde da disciplina:

- Usei ferramentas de IA como apoio para estruturar o notebook do classificador, desenvolver e revisar trechos de código da API e do agente, esclarecer conceitos técnicos e organizar o relatório. Por conta própria, selecionei e conferi os dados, executei e validei o código, coletei as evidências e interpretei os resultados. Também citei o uso de IA e as demais fontes consultadas.
- O agente da seção 4 usa um LLM da OpenAI (`gpt-5.6-luna`) como parte do próprio sistema, não como ferramenta de escrita deste relatório.
- A seção 5 resume o trabalho da dupla, a partir do relatório e dos logs de pentest da Patricia Dias Rodrigues.
- Os números, testes e conversas citados vêm da execução das ferramentas indicadas e podem ser reproduzidos a partir do repositório.

# 8. Índice de evidências

| Evidência | Arquivo |
| --- | --- |
| Notebook de classificação (pipeline, baseline, GridSearchCV, métricas, matriz de confusão) | `eda/classificacao_edubot_tp4.ipynb` (gerado por `eda/criar_notebook_tp4.py`) |
| Matriz de confusão do modelo ajustado | `eda/figures/fig14_matriz_confusao_ajustado_tp4.png` |
| Modelo serializado e metadados | `api/app/ml/modelo_intencao.joblib` · `modelo_intencao.json` |
| Endpoint `POST /classify` e carregamento do modelo | `api/app/routers/classify.py` · `api/app/ml/classificador.py` · `api/app/main.py` |
| Testes do `/classify` e execução da suíte completa | `api/tests/test_classify.py` · `security/evidencias/pytest-tp4.txt` |
| Requisições ao `/classify` (401, 200, 422, 429) | `security/evidencias/classify-requisicoes-tp4.txt` |
| Código do agente (Agent, Runner, `@function_tool`) | `agente/agente_edubot.py` |
| Conversa de demonstração com três turnos | `agente/conversa_exemplo.md` |
| Pentest da dupla: logs de reconhecimento e ataques | `pentest/01-recon.md` · `pentest/02-ataques.md` |
| Pentest da dupla: saídas das ferramentas e prints | `pentest/evidencias/` · `entregas/TP4/prints/` |
| Pentest da dupla: relatório completo | `entregas/TP4/patricia_rodrigues_PB_TP4.pdf` |
