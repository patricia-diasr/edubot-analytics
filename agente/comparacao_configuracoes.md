# Comparação de configurações do agente EduBot (TP5)

Gerada em 11/12/2026 14:51 por `python agente_edubot.py --comparar`.
Modelo do agente: `padrão do OpenAI Agents SDK`.

| Config | Mensagem | Tools chamadas | Tipo da saída | Saída final |
|---|---|---|---|---|
| Padrão | Qual a situação da minha solicitação 1? | classificar_intencao({"texto": "What is the status of my request 1?"})<br>consultar_status_solicitacao({"consulta": {"solicitacao_id": 1}}) | `str` | A solicitação nº 1 está registrada, mas o sistema informa que o status ainda ... |
| Padrão | Esqueci minha senha do portal. | classificar_intencao({"texto": "I forgot my portal password."}) | `str` | Acesse o Portal do Aluno e clique em **“Esqueci minha senha”** para redefini-... |
| stop_on_first_tool | Qual a situação da minha solicitação 1? | classificar_intencao({"texto": "What is the status of my request 1?"}) | `str` | {'intencao': 'financeiro_acompanhar_reembolso', 'probabilidade': 0.9031104535... |
| stop_on_first_tool | Esqueci minha senha do portal. | classificar_intencao({"texto": "I forgot my portal password."}) | `str` | {'intencao': 'acesso_recuperar_senha', 'probabilidade': 0.9763672220974998, '... |
| tool_choice forçado | Qual a situação da minha solicitação 1? | consultar_status_solicitacao({"consulta": {"solicitacao_id": 1}})<br>classificar_intencao({"texto": "What is the status of my request 1?"}) | `str` | A solicitação **1** consta atualmente como **não implementada**. Ela se refer... |
| tool_choice forçado | Esqueci minha senha do portal. | consultar_status_solicitacao({"consulta": {"solicitacao_id": 1}})<br>classificar_intencao({"texto": "I forgot my portal password."}) | `str` | Para redefinir sua senha, acesse o portal do aluno e clique em **“Esqueci min... |
