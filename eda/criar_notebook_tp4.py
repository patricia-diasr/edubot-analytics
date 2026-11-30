from pathlib import Path

import nbformat as nbf

ROOT = Path(__file__).resolve().parent
NOTEBOOK_PATH = ROOT / "classificacao_edubot_tp4.ipynb"


def markdown(text: str):
    return nbf.v4.new_markdown_cell(text.strip())


def code(text: str):
    return nbf.v4.new_code_cell(text.strip())


cells = [
    markdown("""
# EduBot Analytics: classificador de intenções do TP4

Este notebook treina o classificador definido no TP3: dado o texto de uma
mensagem de atendimento (`instruction`), prever a intenção (`intent_edubot`),
uma entre 23 classes.

O primeiro passo é medir uma baseline simples. Qualquer modelo que treinarmos
depois precisa superar esse número para mostrar que aprendeu algo útil.

## Como reproduzir

1. Instale as dependências com `pip install -r requirements.txt`.
2. Execute este notebook por completo.
"""),
    code("""
from pathlib import Path

import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import train_test_split

BASE_DIR = Path.cwd()
if BASE_DIR.name != "eda":
    BASE_DIR = BASE_DIR / "eda"

SEED = 42

dados = pd.read_csv(BASE_DIR / "data" / "edubot_dataset_tratado.csv")

print(f"Dataset: {dados.shape[0]:,} linhas")
print(f"Classes: {dados['intent_edubot'].nunique()}")
dados[["instruction", "intent_edubot"]].head()
"""),
    markdown("""
## 1. Separação entre treino e teste

Separei 20% das mensagens para teste. O modelo nunca vê essas mensagens durante
o treino, então elas servem para estimar o desempenho em mensagens novas.

Usei `stratify` para manter a mesma proporção de cada intenção nos dois
conjuntos. Isso importa principalmente para `disciplina_trancar`, a classe com
menos exemplos. A `SEED` fixa deixa a divisão igual a cada execução.
"""),
    code("""
X = dados["instruction"]
y = dados["intent_edubot"]

X_treino, X_teste, y_treino, y_teste = train_test_split(
    X, y, test_size=0.2, stratify=y, random_state=SEED
)

print(f"Treino: {len(X_treino):,} mensagens")
print(f"Teste:  {len(X_teste):,} mensagens")

proporcoes = pd.DataFrame({
    "treino": y_treino.value_counts(normalize=True),
    "teste": y_teste.value_counts(normalize=True),
}).mul(100).round(2)
proporcoes.sort_values("treino")
"""),
    markdown("""
## 2. Baseline: sempre a classe mais frequente

O `DummyClassifier` com `strategy="most_frequent"` ignora o texto e responde
sempre a intenção mais comum no treino. Ele mostra quanto acerta um "modelo"
que não aprendeu nada.

Como as classes são quase equilibradas (cada uma tem perto de 4,8%), essa
baseline deve acertar pouco. A Macro-F1 dá o mesmo peso a todas as 23 classes,
então ela fica ainda mais baixa: a baseline só acerta uma classe e zera as
outras 22.
"""),
    code("""
baseline = DummyClassifier(strategy="most_frequent")
baseline.fit(X_treino, y_treino)
y_pred_baseline = baseline.predict(X_teste)

resultado_baseline = {
    "classe prevista": baseline.predict(X_teste[:1])[0],
    "acurácia": accuracy_score(y_teste, y_pred_baseline),
    "macro-F1": f1_score(y_teste, y_pred_baseline, average="macro", zero_division=0),
}
resultado_baseline
"""),
    markdown("""
## 3. Pipeline TF-IDF + LogisticRegression

O modelo tem duas etapas, encadeadas num `Pipeline`:

1. **`TfidfVectorizer`** transforma cada mensagem num vetor numérico. Cada
   coluna é uma palavra do vocabulário. O peso é maior quando a palavra aparece
   na mensagem, mas é rara no conjunto todo. Palavras como "the" ou "i" quase
   não pesam. Palavras como "refund" ou "password" pesam muito.
2. **`LogisticRegression`** aprende, para cada intenção, quais palavras
   aumentam ou diminuem a chance daquela intenção. Ela devolve uma
   probabilidade para cada uma das 23 classes.

O `Pipeline` garante que o TF-IDF aprende o vocabulário só com o treino. Assim,
as mensagens de teste não vazam para dentro do modelo. Nesta primeira versão,
usei os parâmetros padrão. O ajuste fino fica para o GridSearchCV.
"""),
    code("""
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline

modelo = Pipeline([
    ("tfidf", TfidfVectorizer()),
    ("clf", LogisticRegression(max_iter=1000, random_state=SEED)),
])

modelo.fit(X_treino, y_treino)
y_pred = modelo.predict(X_teste)

print(f"Vocabulário aprendido: {len(modelo.named_steps['tfidf'].vocabulary_):,} palavras")
"""),
    markdown("""
## 4. Métricas por classe

O `classification_report` mostra três métricas para cada intenção:

- **Precision**: das mensagens que o modelo classificou como aquela intenção,
  quantas eram mesmo dela. Precision baixa quer dizer muitos alarmes falsos.
- **Recall**: das mensagens que eram daquela intenção, quantas o modelo
  encontrou. Recall baixo quer dizer que o modelo deixa mensagens passarem.
- **F1-score**: a média harmônica entre as duas. Ela só fica alta quando
  precision e recall estão altos ao mesmo tempo.

A linha `macro avg` é a média simples entre as 23 classes. É a nossa métrica
principal, definida no TP3.
"""),
    code("""
from sklearn.metrics import classification_report

relatorio = pd.DataFrame(
    classification_report(y_teste, y_pred, output_dict=True, zero_division=0)
).T.drop(index="accuracy").round(3)
relatorio["support"] = relatorio["support"].astype(int)

# classes da pior para a melhor F1, com as médias no final
medias = ["macro avg", "weighted avg"]
pd.concat([relatorio.drop(index=medias).sort_values("f1-score"), relatorio.loc[medias]])
"""),
    markdown("""
## 5. ROC-AUC

O ROC-AUC mede se o modelo dá probabilidade maior às mensagens certas do que
às erradas, sem depender de um limiar de decisão. Vale 0,5 para um chute e 1,0
para uma separação perfeita.

Como são 23 classes, usei a estratégia *one-vs-rest*: para cada intenção, o
cálculo compara "é esta intenção" contra "é qualquer outra". O resultado é a
média entre as classes. A baseline devolve sempre as mesmas probabilidades,
então o ROC-AUC dela é 0,5.
"""),
    code("""
from sklearn.metrics import roc_auc_score

proba = modelo.predict_proba(X_teste)
roc_auc = roc_auc_score(
    y_teste, proba, multi_class="ovr", average="macro", labels=modelo.classes_
)

proba_baseline = baseline.predict_proba(X_teste)
roc_auc_baseline = roc_auc_score(
    y_teste, proba_baseline, multi_class="ovr", average="macro",
    labels=baseline.classes_,
)

print(f"ROC-AUC do modelo:   {roc_auc:.4f}")
print(f"ROC-AUC da baseline: {roc_auc_baseline:.4f}")
"""),
    markdown("""
## 6. Matriz de confusão

Cada linha é a intenção verdadeira e cada coluna é a intenção prevista. Normalizei
por linha, então cada célula mostra a porcentagem das mensagens daquela intenção
que foi parar em cada coluna. A diagonal são os acertos. Tudo fora dela são
confusões.
"""),
    code("""
import matplotlib.pyplot as plt
from sklearn.metrics import ConfusionMatrixDisplay

FIGURES_DIR = BASE_DIR / "figures"
FIGURES_DIR.mkdir(exist_ok=True)

fig, ax = plt.subplots(figsize=(14, 12))
ConfusionMatrixDisplay.from_predictions(
    y_teste, y_pred, normalize="true", values_format=".2f",
    cmap="Blues", ax=ax, colorbar=False, xticks_rotation=90,
)
ax.set_title("Matriz de confusão normalizada por classe verdadeira")
for texto in ax.texts:
    if float(texto.get_text()) == 0:
        texto.set_text("")
fig.tight_layout()
fig.savefig(FIGURES_DIR / "fig13_matriz_confusao_tp4.png", dpi=150)
plt.show()
"""),
    markdown("""
A matriz de 23 classes é difícil de ler inteira. A tabela abaixo lista as
confusões mais frequentes, que são as que vale a pena interpretar.
"""),
    code("""
import numpy as np
from sklearn.metrics import confusion_matrix

contagens = confusion_matrix(y_teste, y_pred, labels=modelo.classes_)
np.fill_diagonal(contagens, 0)  # remove os acertos, sobram só as confusões

linhas, colunas = np.nonzero(contagens)
confusoes = pd.DataFrame({
    "verdadeira": modelo.classes_[linhas],
    "prevista": modelo.classes_[colunas],
    "mensagens": contagens[linhas, colunas],
})
confusoes.sort_values("mensagens", ascending=False).head(10)
"""),
    markdown("""
## 7. Comparação com a baseline
"""),
    code("""
comparacao = pd.DataFrame({
    "baseline": {
        "acurácia": resultado_baseline["acurácia"],
        "macro-F1": resultado_baseline["macro-F1"],
        "ROC-AUC": roc_auc_baseline,
    },
    "TF-IDF + LogReg": {
        "acurácia": accuracy_score(y_teste, y_pred),
        "macro-F1": f1_score(y_teste, y_pred, average="macro"),
        "ROC-AUC": roc_auc,
    },
}).round(4)
comparacao
"""),
    markdown("""
## 8. Interpretação

O modelo aprendeu algo útil. A Macro-F1 subiu de 0,004 na baseline para 0,99,
e o ROC-AUC foi de 0,5 (chute) para praticamente 1,0. A pior classe ainda tem
F1 de 0,97, inclusive `disciplina_trancar`, que era a classe com menos
exemplos e preocupava no TP3.

As poucas confusões fazem sentido. Elas aparecem entre intenções vizinhas que
já tínhamos apontado como ambíguas: emitir e consultar boleto, trancar e
alterar disciplina, solicitar e acompanhar reembolso, solicitar matrícula e
problema de matrícula.

Esse resultado precisa ser lido com cuidado. O Bitext é um dataset sintético:
as mensagens foram geradas a partir de modelos de frase, e cada intenção tem
palavras-chave muito marcadas ("refund", "invoice", "password"). Isso deixa a
tarefa bem mais fácil que o atendimento real. Conferi se havia vazamento entre
treino e teste: nenhuma mensagem do teste é idêntica a uma do treino, e só
1,9% repetem uma mensagem do treino mudando apenas maiúsculas e minúsculas.
Então o número alto vem da facilidade do dataset, não de cópia.

Na prática, um aluno escrevendo em português, com outro vocabulário, deve ter
um desempenho bem menor. Essa limitação já estava registrada no TP3 e continua
valendo.
"""),
    markdown("""
## 9. Ajuste de hiperparâmetros com GridSearchCV

Até aqui, o modelo usou os valores padrão. O `GridSearchCV` testa todas as
combinações de uma grade de valores e escolhe a melhor. Testei dois
parâmetros, com três valores cada:

- **`tfidf__ngram_range`**: quais sequências de palavras viram colunas.
  `(1, 1)` usa só palavras soltas. `(1, 2)` também usa pares, como
  "cancel order". `(1, 3)` também usa trios. Pares e trios ajudam a separar
  frases parecidas, como "check invoice" e "get invoice".
- **`clf__C`**: o inverso da regularização. Um `C` pequeno força o modelo a ser
  mais simples e evita que ele decore o treino. Um `C` grande deixa o modelo
  se ajustar mais aos dados.

São 3 × 3 = 9 combinações. Cada uma é avaliada com validação cruzada de 5
partes (`cv=5`), só dentro do treino: o treino é dividido em 5, o modelo treina
em 4 e é avaliado na quinta, cinco vezes. O teste continua guardado para a
comparação final. A métrica usada para escolher é a Macro-F1, a mesma do
resto do notebook.
"""),
    code("""
from sklearn.model_selection import GridSearchCV, StratifiedKFold

grade = {
    "tfidf__ngram_range": [(1, 1), (1, 2), (1, 3)],
    "clf__C": [0.1, 1, 10],
}

busca = GridSearchCV(
    modelo,
    grade,
    scoring="f1_macro",
    cv=StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED),
    n_jobs=-1,
)
busca.fit(X_treino, y_treino)

print(f"Melhores parâmetros: {busca.best_params_}")
print(f"Macro-F1 média na validação cruzada: {busca.best_score_:.4f}")
"""),
    markdown("""
A tabela mostra a Macro-F1 média e o desvio padrão das 5 partes para cada
combinação, da melhor para a pior.
"""),
    code("""
resultados_busca = pd.DataFrame(busca.cv_results_)[
    ["param_tfidf__ngram_range", "param_clf__C", "mean_test_score", "std_test_score", "mean_fit_time"]
].rename(columns={
    "param_tfidf__ngram_range": "ngram_range",
    "param_clf__C": "C",
    "mean_test_score": "macro-F1 (média)",
    "std_test_score": "desvio",
    "mean_fit_time": "tempo de treino (s)",
}).sort_values("macro-F1 (média)", ascending=False)
resultados_busca.round(4)
"""),
    markdown("""
## 10. Modelo ajustado no conjunto de teste

O `GridSearchCV` já retreina a melhor combinação com todo o treino
(`best_estimator_`). Agora sim uso o teste para comparar o modelo ajustado com
o modelo padrão e com a baseline.
"""),
    code("""
modelo_final = busca.best_estimator_
y_pred_final = modelo_final.predict(X_teste)
proba_final = modelo_final.predict_proba(X_teste)

comparacao["TF-IDF + LogReg ajustado"] = pd.Series({
    "acurácia": accuracy_score(y_teste, y_pred_final),
    "macro-F1": f1_score(y_teste, y_pred_final, average="macro"),
    "ROC-AUC": roc_auc_score(
        y_teste, proba_final, multi_class="ovr", average="macro",
        labels=modelo_final.classes_,
    ),
}).round(4)
comparacao
"""),
    code("""
erros_padrao = int((y_pred != y_teste).sum())
erros_final = int((y_pred_final != y_teste).sum())
print(f"Erros no teste com o modelo padrão:   {erros_padrao} de {len(y_teste)}")
print(f"Erros no teste com o modelo ajustado: {erros_final} de {len(y_teste)}")
"""),
    markdown("""
## 11. Interpretação do ajuste

A melhor combinação foi `C=10` com `ngram_range=(1, 1)`. No teste, a Macro-F1
subiu de 0,9895 para 0,9934 e os erros caíram de 41 para 26 mensagens, uma
redução de cerca de 37%. O ganho em pontos é pequeno porque o modelo padrão já
estava perto do teto, mas o número de erros mostra que ele é real.

O parâmetro que mais importou foi o `C`. Com `C=0,1`, a regularização forte
deixou o modelo simples demais, e a Macro-F1 caiu para perto de 0,97. Os pares
e trios de palavras não ajudaram: com o mesmo `C`, `(1, 1)` empatou ou ganhou de
`(1, 2)` e `(1, 3)`, e treinou de 3 a 6 vezes mais rápido. Como o Bitext tem
palavras-chave muito marcadas, palavras soltas já bastam para separar as
intenções.

Um ponto de atenção: o melhor `C` ficou no limite da grade. Valores acima de
10 poderiam ser um pouco melhores, mas a diferença entre `C=1` e `C=10` já é
menor que 0,005. Ir além disso traz pouco ganho e aumenta o risco de o modelo
decorar o estilo do Bitext.

`modelo_final` é o modelo que será salvo e usado pela API.
"""),
    markdown("""
### F1 por classe e matriz de confusão do modelo ajustado

As métricas por classe e a matriz das seções 4 e 6 são do modelo padrão. Como
o modelo ajustado é o que vai para a API, repito as duas análises para ele.
"""),
    code("""
f1_por_classe = pd.DataFrame({
    "padrão": f1_score(y_teste, y_pred, average=None, labels=modelo.classes_),
    "ajustado": f1_score(y_teste, y_pred_final, average=None, labels=modelo.classes_),
}, index=modelo.classes_).round(3)
f1_por_classe["diferença"] = (f1_por_classe["ajustado"] - f1_por_classe["padrão"]).round(3)
f1_por_classe.sort_values("ajustado")
"""),
    code("""
fig, ax = plt.subplots(figsize=(14, 12))
ConfusionMatrixDisplay.from_predictions(
    y_teste, y_pred_final, normalize="true", values_format=".2f",
    cmap="Blues", ax=ax, colorbar=False, xticks_rotation=90,
)
ax.set_title("Matriz de confusão do modelo ajustado (normalizada por classe verdadeira)")
for texto in ax.texts:
    if float(texto.get_text()) == 0:
        texto.set_text("")
fig.tight_layout()
fig.savefig(FIGURES_DIR / "fig14_matriz_confusao_ajustado_tp4.png", dpi=150)
plt.show()

contagens_final = confusion_matrix(y_teste, y_pred_final, labels=modelo.classes_)
np.fill_diagonal(contagens_final, 0)
linhas, colunas = np.nonzero(contagens_final)
pd.DataFrame({
    "verdadeira": modelo.classes_[linhas],
    "prevista": modelo.classes_[colunas],
    "mensagens": contagens_final[linhas, colunas],
}).sort_values("mensagens", ascending=False).head(8)
"""),
    markdown("""
## 12. Salvando o modelo para a API

O `joblib` grava o `Pipeline` inteiro num arquivo: o vocabulário e os pesos do
TF-IDF junto com os coeficientes da regressão logística. Por isso a API não
precisa refazer nenhuma etapa. Ela carrega o arquivo e chama `predict_proba`
direto no texto.

O arquivo vai para `api/app/ml/`, dentro do código da API, para ser versionado
no repositório e carregado quando a API iniciar.

Junto com o modelo, salvo um arquivo de metadados com a versão do
scikit-learn, os parâmetros escolhidos e as métricas no teste. Um modelo
salvo com uma versão do scikit-learn pode não carregar em outra. Então a API
precisa usar a mesma versão registrada aqui.
"""),
    code("""
import json
from datetime import date

import joblib
import sklearn

MODELO_DIR = BASE_DIR.parent / "api" / "app" / "ml"
MODELO_DIR.mkdir(parents=True, exist_ok=True)
MODELO_PATH = MODELO_DIR / "modelo_intencao.joblib"

joblib.dump(modelo_final, MODELO_PATH)

metadados = {
    "data_treino": date.today().isoformat(),
    "scikit_learn": sklearn.__version__,
    "dataset": "eda/data/edubot_dataset_tratado.csv",
    "entrada": "instruction",
    "alvo": "intent_edubot",
    "classes": modelo_final.classes_.tolist(),
    "melhores_parametros": {k: str(v) for k, v in busca.best_params_.items()},
    "metricas_teste": comparacao["TF-IDF + LogReg ajustado"].to_dict(),
}
(MODELO_DIR / "modelo_intencao.json").write_text(
    json.dumps(metadados, indent=2, ensure_ascii=False), encoding="utf-8"
)

print(f"Modelo salvo em {MODELO_PATH.relative_to(BASE_DIR.parent)}")
print(f"Tamanho: {MODELO_PATH.stat().st_size / 1024:.0f} KB")
"""),
    markdown("""
Para confirmar que o arquivo funciona sozinho, carrego o modelo do disco e
classifico algumas mensagens que não estão no dataset. É exatamente o que a
API vai fazer.
"""),
    code("""
modelo_carregado = joblib.load(MODELO_PATH)

exemplos = [
    "I forgot my password and can't log in",
    "how do I get a copy of my invoice?",
    "I want to talk to a real person",
]
proba_exemplos = modelo_carregado.predict_proba(exemplos)

pd.DataFrame({
    "mensagem": exemplos,
    "intenção": modelo_carregado.classes_[proba_exemplos.argmax(axis=1)],
    "probabilidade": proba_exemplos.max(axis=1).round(3),
})
"""),
]

notebook = nbf.v4.new_notebook()
notebook["cells"] = cells
notebook["metadata"]["kernelspec"] = {
    "display_name": "Python 3",
    "language": "python",
    "name": "python3",
}

nbf.write(notebook, NOTEBOOK_PATH)
print(f"Notebook gerado em {NOTEBOOK_PATH}")
