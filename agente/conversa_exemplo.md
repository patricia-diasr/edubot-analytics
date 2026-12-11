# Conversa de demonstração do agente EduBot (TP4)

Gerada em 11/12/2026 15:02 por `agente/agente_edubot.py`.
Modelo do agente: `padrão do OpenAI Agents SDK`.

## Turno 1

**Aluno:** Oi! Esqueci minha senha e não consigo entrar no portal do aluno.

Chamada da ferramenta `classificar_intencao`:

```json
{
  "entrada": {
    "texto": "Hi! I forgot my password and can't log in to the student portal."
  },
  "saida": {
    "intencao": "acesso_recuperar_senha",
    "probabilidade": 0.7760225174531418,
    "confianca_baixa": false
  }
}
```

**EduBot:** Olá! No portal do aluno, clique no link **“Esqueci minha senha”** para redefini-la.

## Turno 2

**Aluno:** Consegui, obrigada! Agora preciso emitir a segunda via do boleto deste mês.

Chamada da ferramenta `classificar_intencao`:

```json
{
  "entrada": {
    "texto": "I managed to log in, thank you! Now I need to issue a duplicate copy of this month's payment slip."
  },
  "saida": {
    "intencao": "financeiro_problema_pagamento",
    "probabilidade": 0.6082126515274232,
    "confianca_baixa": false
  }
}
```

**EduBot:** Acesse o menu **Financeiro** do portal do aluno e procure a opção para emitir a segunda via do boleto deste mês.

## Turno 3

**Aluno:** O boleto veio com o valor errado e já é a terceira vez. Quero falar com uma pessoa de verdade.

Chamada da ferramenta `classificar_intencao`:

```json
{
  "entrada": {
    "texto": "The payment slip came with the wrong amount, and this is already the third time. I want to speak with a real person."
  },
  "saida": {
    "intencao": "suporte_atendente_humano",
    "probabilidade": 0.532243880219935,
    "confianca_baixa": false
  }
}
```

**EduBot:** Entendo a frustração, especialmente por ser a terceira vez. Vou encaminhar seu pedido a um atendente humano da secretaria para verificar o valor do boleto.
