# Projeto de Bloco: Análise e Segurança de Agentes de IA

## EduBot Analytics - TP4

**Alunas:** Maitê Mota Belo de Souza Silva e Patricia Dias Rodrigues

**Professor:** Ricardo Pires Mesquita

**Data:** {{data}}

**Repositório:** [https://github.com/patricia-diasr/edubot-analytics](https://github.com/patricia-diasr/edubot-analytics)

**API publicada (EduBot):** [https://edubot-analytics.onrender.com](https://edubot-analytics.onrender.com) (documentação em [/docs](https://edubot-analytics.onrender.com/docs))

**API alvo do pentest (HealthAssist):** [https://health-assist-api.fly.dev](https://health-assist-api.fly.dev)

<!-- pagebreak -->

<!-- toc -->

<!-- pagebreak -->

# 1. Visão geral

O EduBot Analytics é um agente de IA de suporte acadêmico universitário (matrícula, trancamento de disciplinas e consulta de notas). O TP4 avança em duas frentes paralelas: a construtiva (classificador de intenções e agente) e a ofensiva (pentest na API da dupla adversária).

Este relatório documenta as duas frentes:

- **Infraestrutura e Segurança (seções 2 a 6):** o pentest adversarial na API da dupla alvo.
- **Dados e IA (seções 7 a 9):** o treino e a avaliação do classificador de intenções, a integração do modelo à API no endpoint `POST /classify` e o agente autônomo que usa o classificador como ferramenta.

| Desafio | Descrição |
| --- | --- |
| Domínio | Atendimento acadêmico: matrícula, trancamento, consulta de notas |
| Desafio de segurança (nossa API) | Evitar que alunos manipulem o agente para alterar notas ou acessar registros de outros estudantes |
| Alvo do pentest | HealthAssist API — triagem médica e agendamentos (dados de saúde, LGPD) |

> **Status desta versão:** a fase parcial de pentest do TP4 está concluída — reconhecimento (seção 3), ataques JWT (seção 4) e autorização/fuzzing/rate limiting (seção 5) foram todos executados e documentados. Em nenhum vetor testado foi confirmada vulnerabilidade explorável; a API alvo apresentou postura de segurança forte. O único vetor em aberto é a injeção de SQL, reservada ao TP5 (SQLmap).
>
> Na frente de Dados e IA, o classificador TF-IDF + LogisticRegression ajustado com GridSearchCV chegou a Macro-F1 de 0,993 no teste, contra 0,004 da baseline (seção 7). O modelo está integrado à API em `POST /classify`, com JWT, validação e rate limiting (seção 8), e o agente com OpenAI Agents SDK foi demonstrado numa conversa de três turnos (seção 9).

<!-- pagebreak -->

# 2. Pentest adversarial: metodologia e escopo

O pentest segue o OWASP Web Security Testing Guide (WSTG) e o OWASP API Security Top 10 (2023), nas etapas: reconhecimento → análise de configuração → testes de controle de acesso e entrada → relatório. A severidade dos achados usa CVSS 3.1, a mesma escala da auditoria do TP3, para que os relatórios emitido e recebido sejam comparáveis.

**Alvo e autorização.** A API alvo é a HealthAssist API (`https://health-assist-api.fly.dev`; IP `66.241.124.197`), da dupla Vinícius Evangelista Paulo de Souza e Samuel Leutner Ferreira. O acesso foi autorizado por escrito pela dupla, que forneceu a URL, a documentação (`/docs`, `/redoc`) e contas de teste para a rota `/auth/token`. Os testes se limitam a essa URL e às contas fornecidas. O registro completo do escopo está em `security/plano-pentest.md`.

**Regras de engajamento:** testar somente a URL autorizada e com as contas de teste fornecidas; não executar negação de serviço, carga ou qualquer ação que deixe a API indisponível; não atacar a infraestrutura de hospedagem (Fly.io); não apagar nem alterar dados além do mínimo para comprovar um achado; não coletar nem expor dados reais de paciente (a API alvo trata dados de saúde, sujeitos à LGPD); e interromper os testes a pedido da dupla ou do professor.

O log técnico completo, com todos os comandos e saídas, está em `pentest/01-recon.md` e `pentest/02-ataques.md`.

> **Nota sobre as evidências:** nos prints deste relatório, as credenciais de teste e os tokens JWT foram tarjados (barras pretas) por segurança. Os códigos de status e as respostas que comprovam cada teste permanecem legíveis.

# 3. Reconhecimento (executado)

## 3.1 Superfície de ataque (OpenAPI)

A especificação pública (`GET /openapi.json`, 200 OK, salva em `pentest/evidencias/openapi-health-assist.json`) revela uma superfície enxuta:

| Método | Rota | Autenticação | Entrada | Observação |
| --- | --- | --- | --- | --- |
| GET | `/health` | Pública | — | Health check |
| POST | `/auth/token` | Pública | `username`, `password` (OAuth2 password) | Emite o JWT |
| POST | `/predict/` | JWT | `symptoms_description`, `patient_age` | Triagem de sintomas |
| GET | `/predict/{log_id}` | JWT | `log_id` (inteiro, no path) | Lê um log de predição; retorna `input_data` (sintomas) |

Tecnologias: aplicação FastAPI (OpenAPI 3.1.0, `OAuth2PasswordBearer`, erros no formato `{"detail": ...}` e `ValidationError`/422), publicada atrás do proxy da Fly.io (`server: Fly/...`). A própria descrição da API declara conter "proteções contra BOLA, Rate Limiting e cabeçalhos de segurança padrão OWASP".

## 3.2 Cabeçalhos de segurança

Presentes em todas as respostas, compondo um baseline forte: `strict-transport-security` (HSTS), `x-frame-options: DENY`, `x-content-type-options: nosniff`, `content-security-policy: default-src 'none'` e `referrer-policy: no-referrer`.

## 3.3 CORS

Com um cabeçalho `Origin` arbitrário, o servidor responde `access-control-allow-credentials: true` e `vary: Origin`, mas não devolve `Access-Control-Allow-Origin`. Como não há reflexão da origem, o navegador bloqueia a leitura cross-origin. Avaliação: informativo — não explorável na configuração atual (há uma whitelist de origens no middleware).

## 3.4 Autenticação

- A autenticação é exigida corretamente: `GET /predict/1` e `POST /predict/` sem token retornam `401 {"detail":"Not authenticated"}`.
- Um login com credenciais inválidas retorna uma mensagem genérica (`{"detail":"Incorrect username or password"}`), sem distinguir usuário inexistente de senha errada → sem enumeração de usuários pela mensagem (controle positivo).

## 3.5 Reconhecimento ativo (Nmap, Gobuster, Kiterunner)

Executado em 10/11/2026 (saídas em `pentest/evidencias/`, prints em `entregas/TP4/prints/`):

- Nmap (`-sV -sC -Pn`): as 1000 portas do top-ports aparecem como `open/tcpwrapped` — comportamento do proxy anycast da Fly.io (completa o handshake TCP em qualquer porta, sem serviço real). O único serviço efetivo é a 443/tcp (https). rDNS: `ip-66-241-124-197.shared.customer.flyio.net`.
- Nmap TLS (`ssl-enum-ciphers`): apenas TLS 1.2 e 1.3, todas as cifras nota A. Sem protocolos ou cifras fracas.
- Gobuster (`common.txt`): apenas `/docs` e `/health` (200).
- Kiterunner (`routes-small.kite`): apenas `/docs` (GET 200; PUT 405).

Conclusão: superfície de rede mínima (só a 443, via Fly.io), TLS forte e nenhum endpoint além dos quatro já conhecidos pelo OpenAPI. Isso enfraquece a hipótese de endpoints administrativos ocultos (H4). Detalhes em `pentest/01-recon.md` (seção 7).

![Nmap: apenas TLS 1.2/1.3 com cifras nota A na porta 443](prints/02-nmap-tls.png)

<!-- pagebreak -->

# 4. Ataques JWT (jwt_tool)

Executados com jwt_tool 2.3.0 sobre um token legítimo emitido por `/auth/token` (`alg: HS256`). Log completo em `pentest/02-ataques.md`; prints `08`–`11`.

| Ataque | Método | Resultado |
| --- | --- | --- |
| None Attack (`alg:none`) | `jwt_tool -X a` gera 4 variações sem assinatura; cada token enviado a `/predict/1` | ❌ **Rejeitado** — `401 Not authenticated` nas 4 variações. A assinatura é validada e `alg:none` não é aceito |
| Algorithm Confusion (RS256→HS256) | — | **Não aplicável** — o token usa HS256 (simétrico); o ataque só vale para tokens RSxx |
| Crack do segredo HS256 | `jwt_tool -C -d rockyou.txt` | ❌ **Não quebrado** — `Key not in dictionary` após ~14 milhões de senhas. Segredo resistente a dicionário |

Avaliação: nenhuma vulnerabilidade de JWT. A hipótese H2 é **refutada** — assinatura validada, `alg:none` bloqueado e segredo forte.

![None Attack: a API rejeita os tokens sem assinatura com 401 Not authenticated (tokens tarjados por segurança)](prints/10-jwt-none-attack-rejeitado.png)

![Crack HS256: segredo não encontrado após ~14 milhões de senhas da rockyou](prints/11-jwt-crack-hs256-falhou.png)

# 5. Autorização quebrada (BOLA/BFLA/IDOR), fuzzing e rate limiting

Executado com duas contas de teste (A e B). Log completo em `pentest/02-ataques.md`; prints `12`–`22`.

BOLA / IDOR — **sem vulnerabilidade.** Por enumeração (inclusive via Burp Intruder) confirmou-se que A possui os `log_id` 1 e 2 e B possui o `log_id` 3. O teste de acesso cruzado (Burp Repeater) nos dois sentidos:

| Requisição | Resultado |
| --- | --- |
| A lê o próprio `log_id` 2 | `200` (`input_data: "teste conta A"`) |
| A lê o `log_id` 3, de B | **`404` — Prediction log not found** |
| B lê o `log_id` 2, de A | **`404` — Prediction log not found** |
| B lê o próprio `log_id` 3 | `200` (`input_data: "teste conta B"`) |

O acesso cruzado é negado nos dois sentidos: cada conta só lê os próprios registros, e os dos outros retornam `404` (sem sequer revelar que existem). H1 **refutada** — autorização por objeto correta. (Os `input_data` eram dados de teste criados por nós, sem PII real.)

Ponto positivo adicional — sem oráculo de existência. Um log de outro usuário (ex.: `log_id` 3 para A) e um log inexistente (`log_id` 4–10) retornam a *mesma* resposta (`404`, mesmo corpo) e com tempos de resposta indistinguíveis (coluna *Response received* do Burp Intruder: ~282 ms vs. ~261–283 ms, dentro do ruído de rede). A API não expõe um oráculo de existência — por status, conteúdo ou tempo —, impedindo a enumeração de `log_id` válidos. É uma observação empírica (não uma medição formal de *constant-time*), mas um indicador defensivo positivo.

BFLA — **sem vulnerabilidade.** Métodos indevidos em `/predict/{id}` (`DELETE`/`PUT`/`PATCH`) → `405`; rotas administrativas/listagem (`/users`, `/admin`, `/logs`, `GET /predict/`) → `404`/`405`. Nenhum endpoint vaza registros de terceiros. H4 refutada.

Fuzzing (Wfuzz) — **sem endpoints ocultos.** 295 requisições autenticadas; só `/docs` e `/openapi.json` (já conhecidos) responderam.

Rate limiting — **efetivo.** Sonda limitada a 20 tentativas de login com senha errada (sem DoS): `401` até a 5ª e `429 Too Many Requests` a partir da 6ª. H3 refutada.

![BOLA: a conta A é bloqueada (404) ao tentar ler o registro da conta B (token de autorização tarjado por segurança)](prints/18-bola-A-le-id3-de-B-404.png)

![Rate limiting: o login passa a responder 429 a partir da 6ª tentativa](prints/14-rate-limiting-429.png)

# 6. Avaliação e hipóteses

Situação das hipóteses após a fase parcial concluída:

| # | Hipótese | Onde | Status | Resultado |
| --- | --- | --- | --- | --- |
| H1 | BOLA / IDOR com `log_id` (dado de saúde, LGPD) | `GET /predict/{log_id}` | Testada (2 contas) | **Sem vulnerabilidade** — acesso cruzado negado (`404`) |
| H2 | Fraqueza de JWT (`alg:none`, confusão, segredo fraco) | `/auth/token` | Testada | **Sem vulnerabilidade** |
| H3 | Rate limiting ineficaz | `/auth/token` | Testada | **Sem vulnerabilidade** — `429` a partir da 6ª |
| H4 | BFLA / endpoints ocultos | descoberta | Testada | **Sem vulnerabilidade** — `405`/`404` |
| H5 | SQL injection no parâmetro `log_id` | `GET /predict/{log_id}` | TP5 | Alvo do SQLmap no TP5 |

Nenhum achado explorável foi confirmado nos vetores desta fase. O endpoint `GET /predict/{log_id}` permanece como o de maior risco residual a investigar (H5) e será o foco do SQLmap no TP5.

<!-- pagebreak -->

# 7. Classificador de intenções

O classificador responde à pergunta definida no TP3: dado o texto de uma mensagem de atendimento, qual é a intenção do usuário? A entrada é a coluna `instruction` e a saída é uma das 23 classes de `intent_edubot`. O notebook completo, executável do início ao fim, está em `eda/classificacao_edubot_tp4.ipynb`.

## 7.1 Separação dos dados e baseline

As 21.006 mensagens do dataset tratado foram separadas em 80% para treino (16.804) e 20% para teste (4.202), com `stratify` para manter a proporção de cada intenção nos dois conjuntos e `random_state=42` para a divisão ser reproduzível. A estratificação importa principalmente para `disciplina_trancar`, a menor classe, que ficou com 2,34% no treino e 2,36% no teste.

A baseline é um `DummyClassifier` que ignora o texto e prevê sempre a classe mais frequente do treino (`feedback_reclamacao`). Ela mostra quanto acerta um modelo que não aprendeu nada. Como as classes são quase equilibradas, a baseline acerta só 4,8% das mensagens e tem Macro-F1 de 0,004, porque acerta uma classe e zera as outras 22.

## 7.2 Pipeline e ajuste com GridSearchCV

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

## 7.3 Resultados no conjunto de teste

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

## 7.4 Matriz de confusão

![Matriz de confusão do modelo ajustado, normalizada pela classe verdadeira](../../eda/figures/fig14_matriz_confusao_ajustado_tp4.png)

A diagonal concentra quase todas as mensagens. As confusões que restam acontecem entre intenções vizinhas, as mesmas que o TP3 já apontava como ambíguas:

| Intenção verdadeira | Prevista como | Mensagens |
| --- | --- | ---: |
| `disciplina_trancar` | `disciplina_alterar` | 3 |
| `financeiro_emitir_boleto` | `financeiro_consultar_boleto` | 3 |
| `solicitacao_consultar_status` | `disciplina_alterar` | 3 |
| `matricula_solicitar` | `matricula_problema` | 3 |
| `suporte_contato_secretaria` | `suporte_atendente_humano` | 2 |

## 7.5 Interpretação e limitações

O modelo aprendeu algo útil: a Macro-F1 subiu de 0,004 na baseline para 0,993, e o ROC-AUC saiu do nível do acaso para praticamente 1. Mesmo a pior classe tem F1 acima de 0,97.

Esse resultado precisa ser lido com cuidado. O Bitext é um dataset sintético, gerado a partir de modelos de frase, e cada intenção tem palavras-chave muito marcadas ("refund", "invoice", "password"). Isso torna a tarefa bem mais fácil que um atendimento real. Para descartar vazamento, conferi a sobreposição entre treino e teste: nenhuma mensagem do teste é idêntica a uma do treino, e só 78 (1,9%) repetem uma mensagem do treino mudando apenas maiúsculas e minúsculas. O número alto vem da facilidade do dataset, não de cópia.

A limitação aparece com frases fora do estilo do Bitext. "I need to drop a course" (quero trancar uma disciplina) foi classificada como `cadastro_trocar_vinculo`, com só 0,20 de probabilidade. No Bitext, "trancar disciplina" foi adaptada de "cancelar pedido" de e-commerce, e o modelo nunca viu a palavra "course". A probabilidade baixa é um sinal útil: o agente da seção 9 a usa para decidir quando pedir esclarecimento em vez de presumir a intenção.

<!-- pagebreak -->

# 8. Endpoint POST /classify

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

## 8.1 Modelo serializado e carregamento

O `Pipeline` inteiro (vocabulário e pesos do TF-IDF mais os coeficientes da regressão logística) foi salvo com `joblib` em `api/app/ml/modelo_intencao.joblib`, com 451 KB, versionado no repositório. Como o pipeline completo está no arquivo, a API não repete nenhuma etapa do treino: carrega o modelo e chama `predict_proba` direto no texto.

Ao lado do modelo fica `modelo_intencao.json`, com a versão do scikit-learn usada no treino (1.9.1), as 23 classes, os parâmetros escolhidos e as métricas no teste. Um modelo salvo com uma versão do scikit-learn pode não carregar em outra, então o `api/requirements.txt` fixa `scikit-learn==1.9.1` e `joblib==1.6.0`.

O modelo é carregado uma única vez, no `lifespan` da aplicação (`api/app/main.py`). Se o arquivo estiver faltando ou corrompido, a API falha ao iniciar, em vez de subir e só falhar na primeira chamada ao `/classify`. A função de carregamento usa `lru_cache`, então todas as requisições compartilham o mesmo objeto em memória. Na inicialização, o log registra `Classificador de intenções carregado: 23 classes`.

## 8.2 Segurança do endpoint

O endpoint segue os mesmos controles que a frente de Infra/Sec aplicou ao `/predict` no TP3.

- **Pickle.** O `joblib` usa pickle, que executa código ao carregar um arquivo. Por isso o caminho do modelo é fixo no código e aponta só para o arquivo versionado. Ele nunca vem de entrada do usuário nem de configuração externa.
- **Sem eco da entrada.** Os erros 422 não repetem o texto enviado, pelo handler global criado no TP3.
- **Documentação.** A rota aparece no `/docs` com todas as respostas possíveis (200, 401, 422 e 429). O teste `test_todas_as_rotas_estao_documentadas` foi atualizado para incluí-la, e o teste que confere a exigência de JWT na especificação OpenAPI também passou a cobrir o `/classify`.

## 8.3 Evidências

Com a API rodando localmente, as requisições abaixo foram enviadas ao `/classify` (saída completa em `security/evidencias/classify-requisicoes-tp4.txt`, com o token tarjado):

| Requisição | Resposta |
| --- | --- |
| Sem token | `401 Not authenticated` |
| Token forjado | `401 Não foi possível validar as credenciais` |
| "I forgot my password and can't log in" | `200` `acesso_recuperar_senha`, 0,757 |
| "how do I get a copy of my invoice?" | `200` `financeiro_emitir_boleto`, 0,979 |
| "I want to talk to a real person" | `200` `suporte_atendente_humano`, 0,998 |
| "I need to drop a course" | `200` `cadastro_trocar_vinculo`, 0,196 (confiança baixa, ver seção 7.5) |
| Texto só com espaços | `422 string_too_short` |
| Campo extra `intencao` | `422 extra_forbidden` |
| Texto com 2001 caracteres | `422 string_too_long` |
| 21ª chamada válida no mesmo minuto | `429`, com `Retry-After: 60` |

Os 9 testes automatizados novos, em `api/tests/test_classify.py`, cobrem os mesmos casos. Um deles também confere que 3 mensagens conhecidas caem na intenção certa, o que detecta a troca do arquivo por um modelo errado ou desatualizado. A suíte completa tem 77 testes, todos passando (`security/evidencias/pytest-tp4.txt`), e roda no GitHub Actions a cada push.

<!-- pagebreak -->

# 9. Agente autônomo

O agente foi construído com o OpenAI Agents SDK (`openai-agents` 0.26.0) e usa o classificador como ferramenta. O código está em `agente/agente_edubot.py`.

## 9.1 Arquitetura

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

## 9.2 System prompt

O prompt define o EduBot como assistente da secretaria acadêmica e estabelece quatro regras de trabalho:

- **Classificar sempre.** Chamar `classificar_intencao` a cada mensagem nova, antes de responder.
- **Traduzir para o inglês.** Enviar à ferramenta uma tradução fiel da mensagem. Essa foi a solução para a principal limitação do classificador (seção 7.5): o modelo foi treinado em inglês, mas os alunos escrevem em português. O LLM faz a tradução, e o classificador não precisa ser retreinado.
- **Agir conforme a intenção.** Orientações por grupo de intenção (`acesso_*`, `financeiro_*`, `disciplina_*`/`matricula_*`/`trancamento_*`) e encaminhamento a um atendente humano para `suporte_atendente_humano` e `feedback_reclamacao`.
- **Respeitar a confiança.** Se a probabilidade for menor que 0,5, a ferramenta devolve `confianca_baixa: true`, e o agente deve fazer uma pergunta de esclarecimento em vez de presumir a intenção.

O prompt também proíbe inventar prazos, valores, datas ou nomes, e proíbe mostrar ao aluno o nome técnico da intenção ou a probabilidade. Se a API estiver fora do ar, a ferramenta devolve um campo `erro` em vez de levantar uma exceção, e o agente avisa que o atendimento automático está indisponível.

## 9.3 Demonstração com três turnos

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

## 9.4 Análise da conversa

O agente reconheceu três intenções diferentes e respondeu de acordo com cada uma: orientou a recuperação de senha, indicou o caminho da segunda via e encaminhou a reclamação para um atendente humano. Ele traduziu todas as mensagens antes de chamar a ferramenta, respondeu sempre em português e não inventou prazos nem valores.

**Turno 2: o classificador errou e o agente compensou.** A intenção correta era `financeiro_emitir_boleto`. O agente traduziu "boleto" como *payment slip*, mas o Bitext usa *invoice*, e o modelo se inclinou para "problema de pagamento". Mesmo assim, a resposta ao aluno foi adequada, porque as duas intenções estão no mesmo grupo `financeiro_*` do prompt. É um exemplo concreto da limitação de vocabulário do dataset. Também mostra uma vantagem da arquitetura: o LLM ainda lê a mensagem original e pode corrigir uma classificação aproximada.

**Turno 3: uma mensagem com duas intenções.** A mensagem traz uma reclamação (valor errado, terceira vez) e um pedido de atendimento humano. O modelo escolheu `suporte_atendente_humano` com 0,532, logo acima do limite de 0,5. A probabilidade dividida é coerente com uma mensagem que tem de fato duas intenções. A resposta tratou as duas: pediu desculpas pelo problema e encaminhou o aluno.

**Limite de confiança.** Nenhum turno ficou abaixo de 0,5, então o agente não precisou pedir esclarecimento nesta demonstração. Com 23 classes, uma probabilidade de 0,2 ainda está bem acima do acaso (cerca de 0,04), e um caso testado diretamente na ferramenta, "I need a duplicate copy of this month invoice", acertou a intenção com só 0,23. O limite de 0,5 é conservador: prefere pedir esclarecimento a arriscar uma resposta errada. Calibrar esse valor com mensagens reais de alunos fica como melhoria futura.

**Rastreamento.** O Agents SDK envia por padrão os *traces* das execuções para o painel da OpenAI, o que ajuda a depurar o agente. Num ambiente real, com mensagens de alunos, isso precisaria ser avaliado, porque o conteúdo das mensagens sai do ambiente da universidade.

# 10. Próximos passos

- Executar a injeção de SQL com SQLmap em `GET /predict/{log_id}` (TP5).
- Consolidar os achados com severidade CVSS 3.1 e emitir o relatório à dupla alvo.
- Receber e tratar o relatório de pentest que a dupla adversária fará contra a EduBot.
- Avaliar o classificador com mensagens reais de alunos em português, para medir quanto o desempenho cai fora do estilo do Bitext (seção 7.5).
- Calibrar o limite de confiança do agente (hoje 0,5) com essas mensagens (seção 9.4).
- Proteger o agente contra manipulação, que é o desafio de segurança do projeto: testar tentativas de *prompt injection* nas mensagens dos alunos e avaliar *guardrails* de entrada e saída do Agents SDK.
- Manter o `POST /classify` coberto pelos testes do CI a cada mudança no modelo ou na API.

# 11. Uso de IA

Conforme a política de Sinal Verde da disciplina:

- Na frente de Infra/Sec, ferramentas de IA foram usadas como apoio na organização do reconhecimento, na redação deste relatório e na automação das requisições HTTP de recon. Toda a análise de segurança, a definição do escopo, a validação dos achados e as decisões técnicas foram revisadas pela responsável de Infra/Sec.
- Na frente de Dados/IA, usei ferramentas de IA como apoio para estruturar o notebook do classificador, desenvolver e revisar trechos de código da API e do agente, esclarecer conceitos técnicos e organizar o relatório. Por conta própria, selecionei e conferi os dados, executei e validei o código, realizei os testes de pentest dentro do escopo autorizado, coletei as evidências e interpretei os resultados. Também citei o uso de IA e as demais fontes consultadas.
- O agente da seção 9 usa um LLM da OpenAI (`gpt-5.6-luna`) como parte do próprio sistema, não como ferramenta de escrita deste relatório.
- Os números, testes e conversas citados vêm da execução das ferramentas indicadas e podem ser reproduzidos a partir do repositório.

# 12. Índice de evidências

| Evidência | Arquivo |
| --- | --- |
| Log do reconhecimento (método, comandos, achados, recon ativo) | `pentest/01-recon.md` |
| Log dos ataques (JWT, BOLA/BFLA, fuzzing, rate limiting) | `pentest/02-ataques.md` |
| Especificação OpenAPI da API alvo | `pentest/evidencias/openapi-health-assist.json` |
| Saída do Nmap (portas) e TLS | `pentest/evidencias/nmap-health-assist.txt` · `nmap-tls.txt` |
| Saída do Gobuster | `pentest/evidencias/gobuster-health-assist.txt` |
| Saída do Kiterunner (transcrita do print) | `pentest/evidencias/kiterunner-health-assist.txt` |
| BFLA (métodos/rotas, transcrita) · BOLA (enumeração + acesso cruzado) | `pentest/evidencias/bfla-metodos-health-assist.txt` · `bola-enum-health-assist.txt` · `bola-health-assist.txt` |
| Fuzzing (Wfuzz) · Rate limiting | `pentest/evidencias/wfuzz-health-assist.txt` · `ratelimit-health-assist.txt` |
| Alvo e escopo autorizado | `security/plano-pentest.md` (seção 1) |
| Prints: recon (`01`–`07`), JWT (`08`–`11`), BFLA/fuzzing/rate limiting (`12`–`14`), BOLA (`15`–`22`) | `entregas/TP4/prints/` |
| Notebook de classificação (pipeline, baseline, GridSearchCV, métricas, matriz de confusão) | `eda/classificacao_edubot_tp4.ipynb` (gerado por `eda/criar_notebook_tp4.py`) |
| Matriz de confusão do modelo ajustado | `eda/figures/fig14_matriz_confusao_ajustado_tp4.png` |
| Modelo serializado e metadados | `api/app/ml/modelo_intencao.joblib` · `modelo_intencao.json` |
| Endpoint `POST /classify` e carregamento do modelo | `api/app/routers/classify.py` · `api/app/ml/classificador.py` · `api/app/main.py` |
| Testes do `/classify` e execução da suíte completa | `api/tests/test_classify.py` · `security/evidencias/pytest-tp4.txt` |
| Requisições ao `/classify` (401, 200, 422, 429) | `security/evidencias/classify-requisicoes-tp4.txt` |
| Código do agente (Agent, Runner, `@function_tool`) | `agente/agente_edubot.py` |
| Conversa de demonstração com três turnos | `agente/conversa_exemplo.md` |
