# Manual do Emendômetro — desenvolver, atualizar e publicar

Guia para quem for manter o Emendômetro. O projeto é um **site estático** (HTML,
CSS e um JS, sem framework/build) alimentado por **arquivos JSON** que um
**pipeline em Python** gera a partir de bases públicas.

Fluxo em uma frase: *bases públicas → scripts Python → `site/data/*.json` → site
estático publicado*.

---

## 1. Estrutura

```
emendometro/
├── processar_dados.py          # PIPELINE PRINCIPAL: bases -> site/data/*.json
├── limpeza.py                  # normalização de texto (CAIXA ALTA -> legível)
├── extrair_municipios_receita.py  # CNPJ -> município, da base da Receita
├── gerar_brutos_favorecido.py  # CSV bruto por favorecido (download no site)
├── baixar_despesas_diarias.py  # coleta a base oficial de empenhos (Portal)
├── requirements.txt
├── cache/                      # respostas das APIs Câmara/Senado (recriável)
└── site/                       # <- É ISTO QUE SE PUBLICA
    ├── index.html
    ├── metodologia.html
    ├── css/style.css
    ├── js/app.js
    └── data/                   # gerado pelo pipeline (não versionar)
        ├── index.json               # lista de autores (popula a home)
        ├── parlamentares/{slug}.json # 1 arquivo por autor (o perfil)
        ├── empresas.json            # índice de busca de favorecidos
        ├── empresas/{prefixo}.json  # favorecidos por prefixo de CNPJ
        ├── brutos/{slug}.csv.gz      # recorte da fonte por autor
        ├── brutos_favorecido/{prefixo}.json.gz  # recorte por favorecido
        ├── acao_descricoes.json     # descrições oficiais de ação (SIOP)
        └── fotos/{slug}.jpg
```

As **bases-fonte** (grandes, públicas) ficam em **`Downloads\_dados_brutos`**.
Todos os scripts resolvem essa pasta automaticamente nesta ordem: (1) variável
de ambiente `EMENDOMETRO_DADOS`, se definida; (2) `Downloads\_dados_brutos`, se
existir; (3) a pasta-pai do repositório (comportamento histórico). Ou seja: se a
faxina automática mover as bases de novo, basta apontar `EMENDOMETRO_DADOS` para
o novo lugar — não precisa editar código. Os nomes de arquivo estão nas
constantes no topo de `processar_dados.py` (`CSV_ENTRADA`, `CSV_PROPONENTES`,
etc.).

> **Atalho:** para a rotina, não rode os scripts à mão — use
> `Atualizar-Emendometro.bat` (dois cliques), descrito no
> `PROTOCOLO_ATUALIZACAO.md`. Ele encadeia tudo e só publica se os números
> baterem.

---

## 2. Pré-requisitos

```bash
python -m venv .venv && . .venv/Scripts/activate   # (Windows: .venv\Scripts\activate)
pip install -r requirements.txt
```

Python 3.10+. Nada além do `requirements.txt` (pandas, openpyxl, requests, Pillow).

---

## 3. Bases-fonte (todas públicas)

| Arquivo (na pasta-pai) | O que é | Onde baixar | Atualiza |
|---|---|---|---|
| `emendas_oficial_2015_2026.csv` (~1,5 GB) | **Base principal**: todos os empenhos de emenda, nível de empenho | Gerado por `baixar_despesas_diarias.py` (Portal da Transparência, download de despesas diárias) | a cada rodada |
| `siconv_proponentes.csv.zip` | CNPJ → município (TransfereGov) | portaldatransparencia.gov.br/download-de-dados/transferencias | ocasional |
| `siconv_empenho/licitacao/contrato.csv.zip` | cadeia empenho→convênio→contrato (executores) | idem TransfereGov/SICONV | ocasional |
| `dados_pntp_2025.zip` | portais de transparência municipais/estaduais (CGU) | avaliação PNTP da CGU | anual |
| `receita.zip` (~7,5 GB) | base de CNPJ da Receita (município dos favorecidos) | dados abertos CNPJ da Receita Federal | trimestral |
| `Relacao-de-indicacoes-Consolidado.xlsx` | indicações de emenda de **relator (RP9)** 2022 (CMO) | CMO / ADPF 854 | quando sair nova |
| `Apoiamentos RP8 e 9 ...csv` | apoiamentos RP8/RP9 (ADPF 854) | portaldatransparencia.gov.br/emendas/adpf854 | quando sair nova |
| `camara_deputados_civil.csv` | deputados com nome civil (casar apoiador) | dadosabertos.camara.leg.br/arquivos/deputados/csv/deputados.csv | ocasional |
| `receita_favorecidos_municipio.csv` | **derivado** (não baixar): sai do `extrair_municipios_receita.py` | — | a cada rodada |

APIs consultadas em tempo de execução (com cache em `cache/`): **Câmara**
(`dadosabertos.camara.leg.br`) e **Senado** (`legis.senado.leg.br`) para
UF/partido/foto/mandatos; e o **Cadastro de Ações do SIOP**
(`orcamento.dados.gov.br`) para as descrições — hoje o `acao_descricoes.json`
já vem pronto no repo de dados, mas pode ser regerado (ver `git log`/histórico).

---

## 4. Como ATUALIZAR os dados (o pipeline, em ordem)

> **Para a rotina de atualização, siga o `PROTOCOLO_ATUALIZACAO.md`** — é a
> receita de bolo passo a passo (baixar → processar → subir `?v=` → deploy →
> conferir no ar → rollback). Esta seção explica o pipeline; o protocolo é o
> checklist que se segue de cima a baixo a cada rodada.

```bash
# 1. (opcional) baixar a base oficial mais recente de empenhos — demora
python baixar_despesas_diarias.py        # gera emendas_oficial_2015_2026.csv

# 2. (se atualizou a receita.zip) refazer o mapa CNPJ->município
python extrair_municipios_receita.py     # gera receita_favorecidos_municipio.csv
                                          # (varre ~60 mi de estabelecimentos; ~30 min)

# 3. PIPELINE PRINCIPAL — gera quase todo o site/data (~35 min)
python processar_dados.py

# 4. recorte bruto por favorecido (para o botão "Baixar CSV" do favorecido)
python gerar_brutos_favorecido.py

# 5. QUEBRAR O CACHE: suba o ?v= dos assets (ver seção 7)
```

O `processar_dados.py` aceita `--sem-enriquecimento` (pula APIs) e
`--sem-fotos`, úteis para rodadas rápidas offline.

Depois de rodar, confira o resumo que ele imprime (total líquido, nº de
autores, avisos de nomes não encontrados).

---

## 5. O que cada script faz

- **`processar_dados.py`** — coração. Lê a base, classifica o tipo de emenda,
  limpa os textos (via `limpeza.py`), resolve o município dos favorecidos
  (TransfereGov + Receita), monta a cadeia de execução (SICONV), agrega por
  autor e por favorecido, cruza o apadrinhamento (orçamento secreto) e escreve
  os JSONs. Otimização importante: pré-indexa a execução por CNPJ
  (`contr_por_cnpj`) — sem isso o loop de favorecidos levaria horas.
- **`limpeza.py`** — `normalizar()` faz CAIXA ALTA → Título com acentos
  (dicionário curado + regra morfológica `-ção/-ções/-são/-ência`), expande
  abreviações e conserta o mojibake conhecido. **Princípio: normalizar sem
  inventar** — nunca completa palavra truncada pela fonte.
- **`extrair_municipios_receita.py`** — varre a `receita.zip` filtrando só os
  CNPJs de favorecido e grava `receita_favorecidos_municipio.csv`. É o que dá
  cidade ao "Fundo Municipal de Saúde" genérico.
- **`gerar_brutos_favorecido.py`** — recorte cru por favorecido, em fatias por
  prefixo de CNPJ (`brutos_favorecido/{prefixo}.json.gz`). O navegador baixa a
  fatia, descomprime (gzip nativo) e recorta o CNPJ.
- **`baixar_despesas_diarias.py`** — coleta a base oficial via download de
  despesas diárias do Portal (sem WAF). Retomável.
- **`gerar_rankings.py`** — rankings prontos da home ("Confira dados sobre
  emendas"): `site/data/rankings/{cidades,empresas,linha_do_tempo}.json`.
  Reaproveita as regras do pipeline (importa `processar_dados`). Cidades =
  transferências a municípios (prefeitura + fundos municipais), casadas com a
  população do Censo 2022 (`POP_TCU_2023_Municipios_POP2022_Malha2023.xls`, em
  `_dados_brutos`); grafias divergentes no dicionário `GRAFIAS`. Valores
  nominais e corrigidos pelo IPCA (BCB/SGS 433, cache em `cache/`). Positivos
  sem autor saem; cancelamentos sem autor ficam no saldo. Front: `js/rankings.js`.

---

## 6. Front-end (`site/`)

Sem build. `app.js` carrega `index.json` uma vez e busca o detalhe de cada
autor sob demanda. Pontos-chave:

- **Home**: 3 entradas (parlamentar / favorecido / busca avançada) que abrem sob
  demanda; filtros avançados sequenciais; **cargo primeiro** (Deputado/Senador,
  via `mandatos` no índice).
- **Perfil do parlamentar**: drill-down — clicar em ano/área/favorecido filtra
  a página (recalcula os gráficos a partir de `empenhos_lista`); filtrar por
  favorecido oferece "ver página completa".
- **Orçamento secreto (RP9)**: bloco em laranja, valor rotulado como
  **estimativa**, com link para a ADPF 854.
- **Tema claro/escuro**: botão no topo; segue o sistema por padrão, salva a
  escolha em `localStorage`.
- **Versão dos dados**: `DATA_VERSION` no `app.js` é lido do `?v=` do próprio
  `<script>` e anexado a todo fetch de `data/` — ver seção 7.

---

## 7. Publicar (deploy)

O site é estático → **Cloudflare Pages** (grátis; ou a hospedagem do UOL).
Basta servir a pasta `site/`.

**Cache-busting (importante a cada atualização):** só os assets `css/js` têm
`?v=N` no `index.html`/`metodologia.html`, e o `app.js` reusa esse mesmo `N`
para versionar os fetches de dados. **A cada regeneração de dados, suba o `N`**
(ex.: `?v=28` → `?v=29`) nos dois HTML — senão os visitantes veem dados antigos
do cache.

**Escala:** `site/` tem ~480 MB e ~6.700 arquivos (as fatias por prefixo mantêm
a contagem baixa), maior arquivo ~23 MB. Cabe no **Cloudflare Pages** puro
(limites: 20 mil arquivos, 25 MB por arquivo) — sem precisar de R2. Só de olho
no teto de 25 MB por arquivo: se um regen futuro engordar uma fatia além disso,
aí sim vale mover as fatias grandes para **Cloudflare R2** (sem limite de
arquivos, egress grátis).

---

## 8. Ressalvas conhecidas / próximos passos

- **Orçamento secreto é ESTIMATIVA**: 2022 vem do registro de indicações da CMO;
  2020–2021, dos apoiamentos da ADPF com valor rateado entre os padrinhos.
  Há uma **blocklist** (`APAD_BLOCKLIST` em `processar_dados.py`) para códigos
  de apoiador comprovadamente errados na fonte (ex.: `4325`, "Cobalchini").
  ~31% das indicações de 2022 são de não-parlamentares (prefeitos etc.) e ficam
  de fora, corretamente.
- **63 favorecidos** ainda sem cidade (CNPJ não achado na Receita) — ~R$ 237 mi.
- **Nomes de município da Receita** vêm sem acento; a limpeza restaura só os do
  dicionário (São, conectivos). Pode-se refinar.
- **`sem_info`**: ~361 mil empenhos sem autor identificado na fonte; ficam num
  bucket à parte (não entram nos perfis). Cruzar com ADPF/API é um "segundo
  momento".

---

## 9. Como entregar (código + dados)

- **GitHub** (ou GitLab do UOL): suba **este diretório** (`emendometro/`) — código,
  front-end e este manual. O `.gitignore` já exclui os dados gerados e as bases
  grandes.
- **Bases-fonte** (as grandes, públicas): entregue à parte (Drive/armazenamento
  do UOL) OU deixe o programador baixá-las pelos links da seção 3. Elas vão na
  pasta-pai do repo.
- **Deploy imediato**: se quiser publicar sem rodar o pipeline, entregue também
  um snapshot do `site/data/` à parte (é o artefato de ~480 MB).
