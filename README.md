# Emendômetro

Para onde vai o dinheiro das emendas parlamentares, por autor: deputado,
senador, bancada estadual, comissão ou relator. Site no ar:
**<https://emendometro.pages.dev>**.

Este repositório tem tudo o que é preciso para refazer o site do zero: os
scripts que baixam e tratam as bases públicas, o site estático e a
documentação do método. Os dados não estão aqui, porque somam alguns
gigabytes e mudam a cada atualização. Todos vêm de fontes públicas, listadas
abaixo, e o pipeline os regenera.

Feito por Natália Portinari. A metodologia completa, com as ressalvas, está
em [`site/metodologia.html`](site/metodologia.html) (no ar em
<https://emendometro.pages.dev/metodologia.html>).

## O que o site mostra

- **Perfil de cada autor de emenda**: quanto empenhou, em que anos, em que
  áreas, para quais cidades e entidades. Inclui o recorte bruto da fonte para
  download.
- **Perfil de cada favorecido (CNPJ)**: de quais parlamentares recebeu e, nas
  emendas executadas por convênio, quais empresas foram contratadas na ponta
  (TransfereGov: empenho → convênio → licitação → contrato).
- **Estimativa do orçamento secreto (RP9)** por parlamentar, a partir das
  indicações da CMO e dos apoiamentos da ADPF 854.
- **Rankings**: cidades mais beneficiadas (valor bruto ou per capita),
  empresas e linha do tempo por ano, com e sem correção pelo IPCA.

## Fontes

| Base | Origem |
|---|---|
| Empenhos de emenda, 2015 até hoje (base principal) | Portal da Transparência, arquivos diários de despesas (`{AAAAMMDD}_Despesas.zip`), baixados por `ferramentas/baixar_despesas_diarias.py` |
| Convênios, licitações, contratos e proponentes | TransfereGov, dados abertos (`siconv_empenho`, `siconv_licitacao`, `siconv_contrato`, `siconv_proponentes`), baixados por `baixar_transferegov.py` |
| CNPJ → município dos favorecidos | Cadastro Nacional da Pessoa Jurídica (Receita Federal, dados abertos), via `extrair_municipios_receita.py` |
| Indicações de emendas de relator (2022) | Comissão Mista de Orçamento (CMO) |
| Apoiamentos RP8/RP9 (2020–2021) | Portal da Transparência, ADPF 854 |
| Portais de transparência locais | Programa Nacional de Transparência Pública (PNTP), CGU |
| População dos municípios | IBGE, Censo 2022 (tabela do TCU) |
| UF, partido, mandatos e fotos | APIs de dados abertos da Câmara e do Senado |
| Inflação | IPCA, Banco Central (SGS 433) |
| Descrição das ações orçamentárias | Cadastro de Ações do SIOP |

Os nomes exatos dos arquivos esperados estão no topo de
[`processar_dados.py`](processar_dados.py) e na seção 3 do
[`MANUAL.md`](MANUAL.md).

## Como reproduzir

Requer Python 3.10+.

```bash
git clone https://github.com/spamaloter/emendometro.git
cd emendometro
python -m venv .venv
.venv\Scripts\activate          # Linux/Mac: source .venv/bin/activate
pip install -r requirements.txt
```

As bases ficam fora do repositório, numa pasta indicada pela variável
`EMENDOMETRO_DADOS`:

```bash
# Windows (PowerShell)
$env:EMENDOMETRO_DADOS = "C:\caminho\para\dados_brutos"
# Linux/Mac
export EMENDOMETRO_DADOS=/caminho/para/dados_brutos
```

Depois, em ordem:

```bash
# 1. base principal de empenhos (2015 até hoje). Demora: são ~4.300 arquivos
#    diários, baixados com pausa de ~20 s para não ser bloqueado. Retoma de
#    onde parou se for interrompido. Para só atualizar um período:
#    --desde AAAA-MM-DD
python ferramentas/baixar_despesas_diarias.py

# 2. convênios, licitações e contratos do TransfereGov
python baixar_transferegov.py

# 3. (opcional, se tiver a base de CNPJ da Receita) cidade de cada favorecido
python extrair_municipios_receita.py

# 4. pipeline principal: gera site/data/ (~35 min na primeira vez, por causa
#    das APIs da Câmara e do Senado; depois usa o cache)
python processar_dados.py

# 5. recortes brutos por favorecido e rankings
python gerar_brutos_favorecido.py
python gerar_rankings.py
```

Para ver o site localmente (o navegador não carrega os JSON por `file://`):

```bash
cd site && python -m http.server 8000
```

e abra <http://localhost:8000>.

No Windows, `atualizar.ps1` (ou `Atualizar-Emendometro.bat`) encadeia todos
os passos, confere se os totais não caíram e publica no Cloudflare Pages. O
passo de publicação é o do site oficial; para publicar uma cópia, troque o
`--project-name` no script. A rotina está descrita em
[`PROTOCOLO_ATUALIZACAO.md`](PROTOCOLO_ATUALIZACAO.md).

## Estrutura

```
emendometro/
├── processar_dados.py           # pipeline principal: bases -> site/data/*.json
├── limpeza.py                   # normaliza texto da fonte (acentos, abreviações)
├── extrair_municipios_receita.py
├── gerar_brutos_favorecido.py
├── gerar_rankings.py
├── baixar_transferegov.py
├── ferramentas/
│   ├── baixar_despesas_diarias.py   # coleta a base de empenhos do Portal
│   └── rebuild_completo.ps1         # rebuild desde 2015, com retomada
├── atualizar.ps1                # rotina completa de atualização (Windows)
├── MANUAL.md                    # como o pipeline e o site funcionam
├── PROTOCOLO_ATUALIZACAO.md     # checklist de cada atualização
└── site/                        # site estático (HTML, CSS, JS, sem build)
    └── data/                    # gerado pelo pipeline, fora do git
```

## Principais regras de cálculo

- **Bruto x líquido.** A base traz empenhos originais, reforços e
  cancelamentos. Original e reforço somam; cancelamento, anulação e estorno
  subtraem. O site destaca o valor bruto e mostra o líquido ao lado.
- **Cancelamentos sem autor** não são descontados de ninguém, então os totais
  por parlamentar são um teto.
- **Agregação por CNPJ**, não por nome: centenas de entidades se chamam
  "Fundo Municipal de Saúde".
- **Cruzamento com o TransfereGov** pelo par (unidade gestora, número do
  empenho). O número do empenho sozinho se repete entre unidades e gera
  vínculos falsos.
- **Orçamento secreto é estimativa**: 2022 vem das indicações da CMO;
  2020–2021, dos apoiamentos da ADPF 854, com o valor rateado entre os
  padrinhos.
- **Limpeza de texto sem inventar**: restaura acentos e abreviações, mas nunca
  completa palavra truncada pela fonte.

Os detalhes e as ressalvas estão no [`MANUAL.md`](MANUAL.md) e na página de
metodologia.

## Licença

Código sob a [licença MIT](LICENSE). Os dados são públicos e pertencem às
fontes citadas.

Dúvidas e correções: natalia.portinari@gmail.com
