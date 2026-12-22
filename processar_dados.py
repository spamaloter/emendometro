# -*- coding: utf-8 -*-
"""
Emendômetro — processamento de dados
=====================================
Transforma a base de empenhos de emendas parlamentares (CSV do Portal da
Transparência) em arquivos JSON prontos para o site estático:

  site/data/index.json                 -> lista de autores (popula os filtros)
  site/data/parlamentares/{slug}.json  -> detalhe de cada autor

Também enriquece parlamentares individuais com UF, partido, cargo e foto,
consultando as APIs abertas da Câmara e do Senado (com cache local).

Uso:
  python processar_dados.py                     # processamento completo
  python processar_dados.py --sem-enriquecimento  # pula as APIs (offline)
"""

import argparse
import json
import os
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

import pandas as pd

from limpeza import normalizar as limpar_texto  # leitura humana (acentos, abrev.)

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE_DIR = Path(__file__).parent


def _dir_dados_brutos() -> Path:
    """Pasta onde ficam as bases-fonte grandes.

    Ordem de resolução (a faxina automática costuma mover as bases para
    Downloads/_dados_brutos, fora da pasta-pai do repositório):
      1. variável de ambiente EMENDOMETRO_DADOS (o programinha a define);
      2. Downloads/_dados_brutos, se existir (padrão atual);
      3. a pasta-pai do repositório (comportamento histórico).
    """
    env = os.environ.get("EMENDOMETRO_DADOS")
    if env:
        return Path(env)
    candidato = BASE_DIR.parent.parent / "_dados_brutos"
    return candidato if candidato.is_dir() else BASE_DIR.parent


DADOS = _dir_dados_brutos()
CSV_ENTRADA = DADOS / "emendas_oficial_2015_2026.csv"
# Base de proponentes do TransfereGov/SICONV: CNPJ -> município e UF.
# É o que permite dizer de qual cidade é o "Fundo Municipal de Saúde".
CSV_PROPONENTES = DADOS / "siconv_proponentes.csv.zip"
# Cadeia de execução: empenho -> convênio -> licitação -> contrato.
# É o que revela quem executou a obra ou o serviço na ponta.
CSV_EMPENHO_SICONV = DADOS / "siconv_empenho.csv.zip"
CSV_LICITACAO = DADOS / "siconv_licitacao.csv.zip"
CSV_CONTRATO = DADOS / "siconv_contrato.csv.zip"
# Avaliação PNTP 2025 (CGU): portais de transparência oficiais de todos os
# municípios e estados. É o que permite dizer, num gasto municipal, "esse
# dinheiro é executado e prestado contas no portal da própria prefeitura".
ZIP_PNTP = DADOS / "dados_pntp_2025.zip"
# Emendas "paralelas" (ADPF 854 / CMO): quem apadrinhou informalmente emendas
# de comissão (RP8) e de relator (RP9). Ligadas à base pelo nº do empenho.
CSV_APOIAMENTOS = DADOS / "Apoiamentos RP8 e 9 - 20JULHO2026(Planilha1).csv"
CSV_RATIFICACAO = DADOS / "Ratificação Comissões Consolidade 25JUN26 Ajustado(Planilha) (1).csv"
# Registro limpo de indicações de emenda de RELATOR (RP9) de 2022 (CMO).
CSV_INDICACOES = DADOS / "Relacao-de-indicacoes-Consolidado.xlsx"
# CNPJ -> município da Receita Federal (extraído por extrair_municipios_receita.py):
# completa os favorecidos que o TransfereGov não resolve (ex.: FMS genérico).
CSV_RECEITA_MUNI = DADOS / "receita_favorecidos_municipio.csv"
# Deputados com nome civil (CSV bulk da Câmara): liga o nome civil das
# indicações de relator ao nome de urna. Baixar de:
# https://dadosabertos.camara.leg.br/arquivos/deputados/csv/deputados.csv
CSV_CAMARA_CIVIL = DADOS / "camara_deputados_civil.csv"
# Códigos de apoiador comprovadamente errados na fonte (ex.: 4325 = "Cobalchini",
# dep. de SC atribuído a R$ bilhões de CODEVASF/NE — nem foi oficiado pelo TCU
# nem tem indicação registrada; ver conferência com Anexo 1021 da ADPF 854).
APAD_BLOCKLIST = {"4325"}
# Grafias diferentes do MESMO autor na fonte (slug de -> slug para). Sem isso o
# parlamentar aparece em dois perfis. Conferir identidade antes de incluir.
AUTOR_ALIASES = {
    # senador Nelson Trad Filho (MS): emendas de 2020-21 vêm como "Nelsinho Trad Filho"
    "nelsinho-trad-filho": "nelsinho-trad",
    # João Cury Neto (MDB-SP, id Câmara 230957) — nome de urna "João Cury"; em 2025
    # herdou emendas do ex-dep. Alberto Mourão (art. 78 LDO 2025)
    "joao-cury-neto": "joao-cury",
}
DIR_DADOS = BASE_DIR / "site" / "data"
DIR_PARLAMENTARES = DIR_DADOS / "parlamentares"
DIR_EMPRESAS = DIR_DADOS / "empresas"
DIR_BRUTOS = DIR_DADOS / "brutos"
DIR_FOTOS = DIR_DADOS / "fotos"
DIR_CACHE = BASE_DIR / "cache"

# Legislaturas: ano de emissão do empenho -> número da legislatura
LEGISLATURAS = {
    55: range(2015, 2019),  # 2015-2018
    56: range(2019, 2023),  # 2019-2022
    57: range(2023, 2027),  # 2023-2026
}

# Histórico de mandatos consultado nas APIs. Vai além das legislaturas com
# emenda na base porque a ficha mostra a carreira do parlamentar, não só o
# período dos dados. A 50ª começa em 1995.
LEGISLATURAS_CONSULTA = list(range(50, 58))


def anos_da_legislatura(n: int) -> tuple:
    """Legislatura N cobre quatro anos civis; a 50ª vai de 1995 a 1998."""
    inicio = 1995 + (int(n) - 50) * 4
    return inicio, inicio + 3


def blocos_consecutivos(legislaturas) -> list:
    """
    Quebra a lista em blocos de legislaturas seguidas. Mandato interrompido
    não pode virar um intervalo único: quem foi senador na 50ª e voltou na
    56ª não serviu de 1995 a 2026.
    """
    blocos = []
    for n in sorted(legislaturas):
        if blocos and n == blocos[-1][-1] + 1:
            blocos[-1].append(n)
        else:
            blocos.append([n])
    return blocos

# Espécies de empenho que REDUZEM o valor (o CSV traz todas com valor positivo)
ESPECIES_NEGATIVAS = {"CANCELAMENTO", "ANULAÇÃO", "ANULACAO", "ESTORNO"}

# Código do localizador (4 últimos dígitos do Código Subtítulo) -> UF
# Segue o código IBGE; 0054 é usado na LOA para Mato Grosso do Sul.
COD_LOCALIZADOR_UF = {
    "0011": "RO", "0012": "AC", "0013": "AM", "0014": "RR", "0015": "PA",
    "0016": "AP", "0017": "TO", "0021": "MA", "0022": "PI", "0023": "CE",
    "0024": "RN", "0025": "PB", "0026": "PE", "0027": "AL", "0028": "SE",
    "0029": "BA", "0031": "MG", "0032": "ES", "0033": "RJ", "0035": "SP",
    "0041": "PR", "0042": "SC", "0043": "RS", "0050": "MS", "0051": "MT",
    "0052": "GO", "0053": "DF", "0054": "MS",
}

# Prefixos de texto (truncado) do localizador -> UF, para quando o código não resolver
TEXTO_LOCALIZADOR_UF = [
    ("NO ESTADO DE SAO PAU", "SP"), ("NO ESTADO DE MINAS G", "MG"),
    ("NO ESTADO DE SANTA C", "SC"), ("NO ESTADO DO PARANA", "PR"),
    ("NO ESTADO DA BAHIA", "BA"), ("NO ESTADO DO PIAUI", "PI"),
    ("NO ESTADO DO RIO DE", "RJ"), ("NO ESTADO DO PARA", "PA"),
    ("NO ESTADO DE PERNAMB", "PE"), ("NO ESTADO DE GOIAS", "GO"),
    ("NO ESTADO DA PARAIBA", "PB"), ("NO ESTADO DO ESPIRIT", "ES"),
    ("NO ESTADO DO MARANHA", "MA"), ("NO ESTADO DO CEARA", "CE"),
    ("NO ESTADO DO TOCANTI", "TO"), ("NO ESTADO DE RONDONI", "RO"),
    ("NO ESTADO DO AMAZONA", "AM"), ("NO ESTADO DE SERGIPE", "SE"),
    ("NO ESTADO DE ALAGOAS", "AL"), ("NO DISTRITO FEDERAL", "DF"),
    ("NO ESTADO DE RORAIMA", "RR"), ("NO ESTADO DO AMAPA", "AP"),
    ("NO ESTADO DO ACRE", "AC"),
]

UFS = set(COD_LOCALIZADOR_UF.values())

# Nome do estado (normalizado) -> UF. Usado para as bancadas estaduais.
NOME_ESTADO_UF = {
    "RONDONIA": "RO", "ACRE": "AC", "AMAZONAS": "AM", "RORAIMA": "RR",
    "PARA": "PA", "AMAPA": "AP", "TOCANTINS": "TO", "MARANHAO": "MA",
    "PIAUI": "PI", "CEARA": "CE", "RIO GRANDE DO NORTE": "RN",
    "PARAIBA": "PB", "PERNAMBUCO": "PE", "ALAGOAS": "AL", "SERGIPE": "SE",
    "BAHIA": "BA", "MINAS GERAIS": "MG", "ESPIRITO SANTO": "ES",
    "RIO DE JANEIRO": "RJ", "SAO PAULO": "SP", "PARANA": "PR",
    "SANTA CATARINA": "SC", "RIO GRANDE DO SUL": "RS",
    "MATO GROSSO DO SUL": "MS", "MATO GROSSO": "MT", "GOIAS": "GO",
    "DISTRITO FEDERAL": "DF",
}


def normalizar(texto: str) -> str:
    """Remove acentos, caixa alta, espaços duplicados."""
    if not isinstance(texto, str):
        return ""
    nfd = unicodedata.normalize("NFD", texto)
    sem_acento = "".join(c for c in nfd if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", sem_acento).strip().upper()


def slugify(texto: str) -> str:
    s = normalizar(texto).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")


# Colab/API -> nome no formato do Portal. Copia (não renomeia): o download do
# recorte bruto mantém as colunas originais da fonte.
COLAB_PARA_PORTAL = {
    "acao": "Ação",
    "codigoUg": "Código Unidade Gestora",
    "documentoResumido": "Código Empenho Resumido",
    "elemento": "Elemento de Despesa",
    "especie": "Espécie Empenho",
    "nomeFavorecido": "Favorecido",       # nome limpo; `favorecido` traz código junto
    "funcao": "Função",
    "grupo": "Grupo de Despesa",
    "orgaoSuperior": "Órgão Superior",
    "subfuncao": "SubFunção",
    "modalidade": "Modalidade de Aplicação",
    "observacao": "Observação",
}


def eh_esquema_colab(df) -> bool:
    """A base do Colab (via API) não tem 'Autor Emenda' e traz '_autor_emenda'."""
    return "Autor Emenda" not in df.columns and "_autor_emenda" in df.columns


def adaptar_esquema_colab(df):
    """
    Cria, na base da API, as colunas no formato do Portal que o restante do
    script consome. As diferenças de formato tratadas aqui:

      - autor vem limpo em `_autor_emenda` (sem "/ EMENDA N"); o número está
        em `_codigoEmenda`. Sintetizamos "NOME / EMENDA {código}" para a mesma
        máquina de classificação (bancada/comissão/relator) e contagem.
      - `codigoFavorecido` é o CNPJ pontuado ("11.294.684/0001-06"), CPF
        mascarado ou código SIAFI. Extraímos só os dígitos.
      - o código do subtítulo está no 1º token de `subTitulo`, não em coluna
        própria.
      - o valor já vem em float em `valor_num`.
    """
    for orig, novo in COLAB_PARA_PORTAL.items():
        if orig in df.columns:
            df[novo] = df[orig]

    df["Código Favorecido"] = (df["codigoFavorecido"].fillna("").astype(str)
                               .str.replace(r"\D", "", regex=True))
    df["Valor Original do Empenho"] = pd.to_numeric(df["valor_num"], errors="coerce").fillna(0)

    sub = df["subTitulo"].fillna("").astype(str)
    df["Código Subtítulo (Localizador)"] = sub.str.split(" - ", n=1).str[0].str.strip()
    df["Subtítulo (Localizador)"] = sub

    autor = df["_autor_emenda"].fillna("").astype(str).str.strip()
    cod = df["_codigoEmenda"].fillna("").astype(str).str.strip()
    df["Autor Emenda"] = (autor + " / EMENDA " + cod).str.strip(" /")

    if "ano" not in df.columns and "_ano_emenda" in df.columns:
        df["ano"] = df["_ano_emenda"]
    return df


def classificar_autor(nome_norm: str) -> str:
    if not nome_norm or nome_norm in {"SEM INFORMACAO", "INFORMACAO DO AUTOR NAO DISPONIVEL"}:
        return "sem_info"
    if nome_norm.startswith("BANCADA"):
        return "bancada"
    if nome_norm.startswith("COM.") or nome_norm.startswith("COMISSAO"):
        return "comissao"
    if "RELATOR" in nome_norm:
        return "relator"
    return "parlamentar"


def _ler_zip(caminho: Path, **kw):
    import zipfile
    with zipfile.ZipFile(caminho) as zf:
        with zf.open(zf.namelist()[0]) as f:
            return pd.read_csv(f, sep=";", encoding="utf-8-sig", low_memory=False, **kw)


def carregar_execucao():
    """
    Liga cada empenho ao contrato que executou o serviço, percorrendo
    empenho -> convênio -> licitação -> contrato no TransfereGov.

    A chave é o par (unidade gestora, número do empenho). Só o número do
    empenho não serve: ele se repete entre UGs, e casar por ele sozinho
    produz cerca de cinco vínculos falsos para cada verdadeiro.

    Devolve DataFrame [chave, convenio, fornecedor, cnpj, objeto, valor].
    O resultado fica em cache — as bases somam mais de 300 MB.
    """
    cache = DIR_CACHE / "execucao_transferegov.csv.gz"
    if cache.exists():
        return pd.read_csv(cache, dtype={"chave": str, "cnpj": str}, low_memory=False)

    faltando = [c.name for c in (CSV_EMPENHO_SICONV, CSV_LICITACAO, CSV_CONTRATO)
                if not c.exists()]
    if faltando:
        print(f"  AVISO: {', '.join(faltando)} não encontrado(s); "
              f"a seção de execução fica de fora.")
        return pd.DataFrame()

    emp = _ler_zip(CSV_EMPENHO_SICONV, usecols=["NR_CONVENIO", "NR_EMPENHO", "UG_EMITENTE"])
    emp["chave"] = (emp["UG_EMITENTE"].astype(str).str.replace(r"\.0$", "", regex=True)
                    .str.zfill(6) + "|" + emp["NR_EMPENHO"].astype(str))
    emp = emp.dropna(subset=["NR_CONVENIO"]).drop_duplicates("chave")
    emp["convenio"] = emp["NR_CONVENIO"].astype("int64")

    lic = _ler_zip(CSV_LICITACAO, usecols=["ID_LICITACAO", "NR_CONVENIO"])
    lic["convenio"] = pd.to_numeric(lic["NR_CONVENIO"], errors="coerce").astype("Int64")

    ctr = _ler_zip(CSV_CONTRATO, usecols=[
        "ID_LICITACAO", "NOME_FORNECEDOR_CONTRATO", "ID_FORNECEDOR_CONTRATO",
        "OBJETO_CONTRATO", "VALOR_GLOBAL_CONTRATO"])

    p = (emp[["chave", "convenio"]]
         .merge(lic[["ID_LICITACAO", "convenio"]], on="convenio", how="inner")
         .merge(ctr, on="ID_LICITACAO", how="inner"))

    saida = pd.DataFrame({
        "chave": p["chave"],
        "convenio": p["convenio"],
        "fornecedor": p["NOME_FORNECEDOR_CONTRATO"],
        "cnpj": p["ID_FORNECEDOR_CONTRATO"].astype(str).str.zfill(14),
        "objeto": p["OBJETO_CONTRATO"],
        "valor": pd.to_numeric(
            p["VALOR_GLOBAL_CONTRATO"].astype(str).str.replace(",", ".", regex=False),
            errors="coerce"),
    }).dropna(subset=["fornecedor"])

    DIR_CACHE.mkdir(parents=True, exist_ok=True)
    saida.to_csv(cache, index=False, compression="gzip")
    return saida


def agrega_executores(grupo, execucao, top=15) -> dict | None:
    """Contratos ligados aos empenhos deste autor, do maior para o menor."""
    if execucao.empty:
        return None
    ligados = execucao[execucao["chave"].isin(set(grupo["chave_empenho"]))]
    if ligados.empty:
        return None

    # o mesmo contrato pode vir por mais de um empenho; conta uma vez só
    unicos = ligados.drop_duplicates(subset=["convenio", "cnpj", "objeto"])
    ranking = (unicos.groupby(["fornecedor", "cnpj"], as_index=False)
               .agg(valor=("valor", "sum"), contratos=("valor", "size"),
                    objeto=("objeto", "first"), convenio=("convenio", "first"))
               .sort_values("valor", ascending=False).head(top))

    empenhos_rastreados = grupo["chave_empenho"].isin(set(ligados["chave"])).sum()
    return {
        "empenhos_rastreados": int(empenhos_rastreados),
        "empenhos_total": int(len(grupo)),
        "convenios": int(unicos["convenio"].nunique()),
        "contratos": [
            {"fornecedor": titulo_simples(str(r.fornecedor)),
             "cnpj": r.cnpj,
             "valor": round(float(r.valor or 0), 2),
             "contratos": int(r.contratos),
             "objeto": limpar_texto(str(r.objeto)[:220]),
             "convenio": int(r.convenio)}
            for r in ranking.itertuples()
        ],
    }


# Marcas de pessoa jurídica privada no nome do favorecido. Serve para
# *classificar*, nunca para excluir: o índice guarda todo favorecido com CNPJ.
PADRAO_EMPRESA = re.compile(
    r"\b(LTDA|S/?A|EIRELI|ME|EPP|MEI|COMERCIO|INDUSTRIA|CONSTRUTORA|SERVICOS|"
    r"EMPREEND\w*|ENGENHARIA|DISTRIBUIDORA|TRANSPORTES|ASSOCIACAO|INSTITUTO|"
    r"FUNDACAO|COOPERATIVA|SOCIEDADE)\b"
)


def portal_do_favorecido(cnpj, nome, municipios, portais):
    """
    Para um favorecido que é fundo/órgão municipal ou estadual, devolve o
    portal de transparência onde o gasto é executado na ponta — mais a
    explicação de por que o dinheiro não aparece só no Portal federal.
    """
    lugar = municipios.get(str(cnpj))
    if not lugar:
        return None
    municipio, uf = lugar
    nome_norm = normalizar(nome)

    # fundo/secretaria/prefeitura municipal -> portal da prefeitura
    ehmunic = any(t in nome_norm for t in ("MUNICIPAL", "MUNICIPIO", "PREFEITURA"))
    if ehmunic and municipio:
        p = portais["municipal"].get((normalizar(municipio), normalizar(uf)))
        if p:
            return {
                "esfera": "municipal", "municipio": municipio.title(), "uf": uf,
                "url": p["url"],
                "nota": (f"Transferências a fundos e órgãos de {municipio.title()} são "
                         f"executadas pela prefeitura, que deve prestar contas em seu "
                         f"portal. O Portal da Transparência federal registra o repasse; "
                         f"o gasto detalhado fica no portal municipal."),
            }

    # fundo/secretaria estadual -> portal do governo do estado
    ehest = any(t in nome_norm for t in ("ESTADUAL", "ESTADO", "SECRETARIA DE ESTADO"))
    if ehest:
        p = portais["estadual"].get(normalizar(uf))
        if p:
            return {
                "esfera": "estadual", "uf": uf, "url": p["url"],
                "nota": (f"Transferências a fundos e órgãos estaduais são executadas "
                         f"pelo estado, que deve prestar contas em seu portal. O Portal "
                         f"da Transparência federal registra o repasse; o gasto "
                         f"detalhado fica no portal estadual."),
            }
    return None


def gerar_base_empresas(df, execucao, indice_autores, municipios=None, portais=None):
    """
    Índice invertido: de cada favorecido para os parlamentares que lhe
    destinaram emendas. Responde "de quem esta empresa recebeu", que os
    perfis por parlamentar não respondem.

    Grava empresas.json (busca) e empresas/{cnpj}.json (detalhe).
    """
    DIR_EMPRESAS.mkdir(parents=True, exist_ok=True)

    base = df[df["cnpj14"].str.fullmatch(r"\d{14}", na=False)
              & (df["tipo_autor"] != "sem_info") & (df["autor_nome"] != "")].copy()
    if base.empty:
        return []

    municipios = municipios or {}
    portais = portais or {"municipal": {}, "estadual": {}}
    por_autor = {a["slug"]: a for a in indice_autores}
    n_portais = 0
    # Convênios alcançáveis a partir dos empenhos DESTA base de emendas.
    # Sem esse filtro, "como contratada" contaria todos os contratos da
    # empresa no país, e não os pagos com dinheiro de emenda.
    conv_de_emenda = (set() if execucao.empty else
                      set(execucao[execucao["chave"].isin(set(df["chave_empenho"]))]
                          ["convenio"]))
    # Pré-indexa os contratos por CNPJ UMA vez. Sem isto, varrer os 2,37 mi de
    # linhas de execução para cada um dos ~120 mil favorecidos levaria horas.
    contr_por_cnpj = {}
    if conv_de_emenda:
        exec_rel = execucao[execucao["convenio"].isin(conv_de_emenda)]
        for c, sub in exec_rel.groupby("cnpj"):
            contr_por_cnpj[c] = sub
    indice = []
    # São ~120 mil favorecidos: um arquivo por CNPJ estouraria qualquer host.
    # Agrupamos os detalhes em fatias pelos 3 primeiros dígitos do CNPJ
    # (algumas centenas de arquivos); o site carrega só a fatia do CNPJ pedido.
    shards = defaultdict(dict)

    for cnpj, g in base.groupby("cnpj14"):
        bruto = g.loc[g["sinal"] > 0, "valor"].sum()
        if bruto <= 0:
            continue

        nome = g["favorecido_rotulo"].mode()
        nome = nome.iat[0] if len(nome) else titulo_simples(str(g["Favorecido"].iat[0]))

        autores = []
        for autor, ga in g.groupby("autor_nome"):
            slug = slugify(autor)
            reg = por_autor.get(slug, {})
            autores.append({
                "slug": slug,
                "nome": reg.get("nome", titulo_simples(autor)),
                "uf": reg.get("uf"),
                "partido": reg.get("partido"),
                "tipo": reg.get("tipo", ga["tipo_autor"].iat[0]),
                "valor": round(ga.loc[ga["sinal"] > 0, "valor"].sum(), 2),
                "empenhos": int(len(ga)),
            })
        autores.sort(key=lambda x: -x["valor"])

        detalhe = {
            "cnpj": cnpj,
            "nome": nome,
            "eh_empresa": bool(PADRAO_EMPRESA.search(normalizar(str(g["Favorecido"].iat[0])))),
            "total": round(bruto, 2),
            "empenhos": int(len(g)),
            "orgaos": [
                {"nome": o, "valor": round(v, 2)}
                for o, v in g.loc[g["sinal"] > 0].groupby("Órgão Superior")["valor"]
                .sum().sort_values(ascending=False).head(6).items()
            ],
            "anos": {int(a): round(v, 2) for a, v in
                     g.loc[g["sinal"] > 0].groupby("ano")["valor"].sum().items()},
            "autores": autores,
        }

        # A mesma empresa pode ter sido a contratada na ponta — mas só contam
        # os contratos ligados aos convênios que vieram das emendas desta base.
        contr = contr_por_cnpj.get(cnpj)
        if contr is not None:
            unicos = contr.drop_duplicates(subset=["convenio", "objeto"])
            detalhe["como_contratada"] = {
                "valor": round(float(unicos["valor"].sum() or 0), 2),
                "contratos": int(len(unicos)),
                "convenios": int(unicos["convenio"].nunique()),
                "objetos": [limpar_texto(str(o)[:180]) for o in unicos["objeto"].head(5)],
            }

        # portal de transparência local, quando o favorecido é ente municipal/estadual
        portal = portal_do_favorecido(cnpj, nome, municipios, portais)
        if portal:
            detalhe["portal_local"] = portal
            n_portais += 1

        shards[cnpj[:3]][cnpj] = detalhe

        # chaves curtas: o índice é carregado inteiro pelo navegador
        indice.append({"c": cnpj, "n": nome, "v": round(bruto, 2),
                       "a": len(autores), "e": 1 if detalhe["eh_empresa"] else 0})

    # grava as fatias (empresas/{prefixo}.json = {cnpj: detalhe})
    for prefixo, mapa in shards.items():
        (DIR_EMPRESAS / f"{prefixo}.json").write_text(
            json.dumps(mapa, ensure_ascii=False), encoding="utf-8")

    indice.sort(key=lambda x: -x["v"])
    (DIR_DADOS / "empresas.json").write_text(
        json.dumps({"total": len(indice), "empresas": indice}, ensure_ascii=False),
        encoding="utf-8")
    print(f"  {len(indice):,} favorecidos em {len(shards)} fatias | "
          f"{n_portais:,} com portal local")
    return indice


def exportar_bruto(grupo, slug: str, colunas: list) -> dict:
    """
    Grava o recorte da base original deste autor, com todas as colunas como
    vieram do Portal da Transparência. É o que permite conferir os números do
    site e seguir a apuração por conta própria.
    """
    DIR_BRUTOS.mkdir(parents=True, exist_ok=True)
    # comprimido: a base é grande; .csv.gz corta ~10x e a hospedagem serve direto
    caminho = DIR_BRUTOS / f"{slug}.csv.gz"
    grupo[colunas].to_csv(caminho, index=False, encoding="utf-8-sig", compression="gzip")
    return {
        "arquivo": f"brutos/{slug}.csv.gz",
        "linhas": int(len(grupo)),
        "colunas": len(colunas),
        "bytes": caminho.stat().st_size,
    }


def agrega_favorecidos(grupo, top=25) -> list:
    """
    Agrupa por CNPJ, não por nome. "FUNDO MUNICIPAL DE ASSISTENCIA SOCIAL" é o
    nome de centenas de entidades distintas; agrupar por nome somava municípios
    diferentes numa linha só. Leva junto a explicação dos pagamentos diretos.
    """
    agg = (grupo.groupby("favorecido_chave")
           .agg(valor=("valor", "sum"), empenhos=("valor", "size"),
                nome=("favorecido_rotulo", "first"),
                detalhe=("favorecido_detalhe", "first"))
           .sort_values("valor", ascending=False))
    agg = agg[agg["valor"] != 0].head(top)

    saida = []
    for chave, linha in agg.iterrows():
        item = {"nome": linha["nome"], "valor": round(linha["valor"], 2),
                "empenhos": int(linha["empenhos"])}
        # quando a chave é CNPJ, o favorecido tem perfil próprio no site
        if isinstance(chave, str) and re.fullmatch(r"\d{14}", chave):
            item["cnpj"] = chave
        if isinstance(linha["detalhe"], str):
            item["detalhe"] = linha["detalhe"]
        saida.append(item)
    return saida


def carregar_proponentes() -> dict:
    """
    CNPJ -> (município, UF), a partir da base de proponentes do TransfereGov.
    Resolve nomes de favorecido que não identificam o lugar — "FUNDO MUNICIPAL
    DE SAUDE" aparece 3.733 vezes na base, sempre sem dizer de qual cidade.
    """
    import zipfile

    if not CSV_PROPONENTES.exists():
        print(f"  AVISO: {CSV_PROPONENTES.name} não encontrado; "
              f"os rótulos ficam como vêm da fonte.")
        return {}

    with zipfile.ZipFile(CSV_PROPONENTES) as zf:
        with zf.open(zf.namelist()[0]) as f:
            prop = pd.read_csv(
                f, sep=";", encoding="utf-8-sig", low_memory=False,
                usecols=["IDENTIF_PROPONENTE", "MUNICIPIO_PROPONENTE", "UF_PROPONENTE"],
            )
    prop["cnpj"] = prop["IDENTIF_PROPONENTE"].astype(str).str.zfill(14)
    prop = prop.dropna(subset=["MUNICIPIO_PROPONENTE"]).drop_duplicates("cnpj")
    municipios = {
        r.cnpj: (str(r.MUNICIPIO_PROPONENTE).strip(), str(r.UF_PROPONENTE).strip())
        for r in prop.itertuples()
    }

    # Complemento pela Receita Federal: preenche CNPJs de favorecido que o
    # TransfereGov não tem (o "Fundo Municipal de Saúde" genérico, por ex.).
    if CSV_RECEITA_MUNI.exists():
        rec = pd.read_csv(CSV_RECEITA_MUNI, dtype=str).fillna("")
        n = 0
        for r in rec.itertuples():
            cnpj = str(r.cnpj).zfill(14)
            if cnpj not in municipios and str(r.municipio).strip():
                municipios[cnpj] = (titulo_simples(str(r.municipio).strip()),
                                    str(r.uf).strip())
                n += 1
        print(f"  {n:,} municípios complementados pela Receita")
    return municipios


def carregar_portais() -> dict:
    """
    Portais de transparência oficiais, da Avaliação PNTP 2025 da CGU.

    Devolve dois mapas:
      municipal: (município normalizado, sigla UF) -> {url, ibge}
      estadual:  sigla UF -> {url}

    Usamos só o Poder Executivo — é onde a prefeitura ou o governo estadual
    executa o gasto e presta contas. É o portal que recebe, na ponta, o
    dinheiro da emenda transferido a fundos municipais e estaduais.
    """
    import zipfile

    if not ZIP_PNTP.exists():
        print(f"  AVISO: {ZIP_PNTP.name} não encontrado; sem link de portal local.")
        return {"municipal": {}, "estadual": {}}

    with zipfile.ZipFile(ZIP_PNTP) as zf:
        alvo = next(n for n in zf.namelist() if n.endswith("avaliacoes_pntp_2025.xlsx"))
        with zf.open(alvo) as f:
            pntp = pd.read_excel(f)

    exe = pntp[(pntp["Poder"] == "Executivo") & pntp["Link Site Principal"].notna()].rename(
        columns={"Link Site Principal": "url", "Município": "municipio",
                 "Esfera": "esfera"})
    exe = exe[["esfera", "UF", "municipio", "ibge", "url"]].copy()
    exe["uf_sigla"] = exe["UF"].map(lambda u: NOME_ESTADO_UF.get(normalizar(u)))

    def normalizar_url(u):
        """891 URLs do PNTP vêm sem esquema (www.cidade.uf.gov.br); prefixa https."""
        u = str(u).strip()
        if not u or u.lower() == "nan":
            return None
        if not u.startswith(("http://", "https://")):
            u = "https://" + u.lstrip("/")
        return u

    municipal, estadual = {}, {}
    for r in exe.itertuples(index=False):
        url = normalizar_url(r.url)
        if not url:
            continue
        if r.esfera == "Municipal" and pd.notna(r.municipio):
            chave = (normalizar(r.municipio), r.uf_sigla)
            ibge = None if pd.isna(r.ibge) else str(int(r.ibge))
            municipal[chave] = {"url": url, "ibge": ibge}
        elif r.esfera == "Estadual" and r.uf_sigla:
            estadual[r.uf_sigla] = {"url": url}

    # O DF é "Distrital" no PNTP (acumula estado e município); o executivo é
    # o gov.df. Sem isto, favorecidos estaduais do DF ficariam sem portal.
    if "DF" not in estadual:
        distrital = exe[(exe["esfera"] == "Distrital")]
        for r in distrital.itertuples(index=False):
            url = normalizar_url(r.url)
            if url and "df.gov.br" in url:
                estadual["DF"] = {"url": url}
                break
        estadual.setdefault("DF", {"url": "https://www.df.gov.br/"})

    return {"municipal": municipal, "estadual": estadual}


def _col_norm(df_, *nomes):
    """Acha uma coluna pelo nome, ignorando acento/caixa/espaços."""
    alvo = {normalizar(n) for n in nomes}
    for c in df_.columns:
        if normalizar(c) in alvo:
            return c
    return None


_STOP_NOME = {"DE", "DA", "DO", "DAS", "DOS", "E"}


def _tokens_nome(s):
    return [t for t in normalizar(s).split() if t not in _STOP_NOME]


def montar_resolver_apoiador(nome_para_slug):
    """
    Devolve resolver(nome) -> slug, para casar o apoiador das indicações/apoios
    à página do parlamentar. As indicações de relator usam o NOME CIVIL
    ("Davi Samuel Alcolumbre"), que raramente bate com o nome de urna. Camadas:

      1. nome de urna exato;
      2. nome civil -> urna, do CSV bulk da Câmara (deputados) e do cache do
         Senado (nome completo);
      3. fuzzy estrito: mesmo primeiro nome e todos os tokens do urna contidos
         no civil (evita casar "Luiz Carlos" com "Carlos Luiz Fraporti").
    """
    civil = {}
    if CSV_CAMARA_CIVIL.exists():
        dep = pd.read_csv(CSV_CAMARA_CIVIL, sep=";", dtype=str).fillna("")
        for r in dep.itertuples(index=False):
            d = dict(zip(dep.columns, r))
            slug = nome_para_slug.get(normalizar(d.get("nome", "")))
            if slug and d.get("nomeCivil"):
                civil.setdefault(normalizar(d["nomeCivil"]), slug)
    for arq in DIR_CACHE.glob("senadores_leg*.json"):
        try:
            for s in json.loads(arq.read_text(encoding="utf-8")):
                slug = nome_para_slug.get(normalizar(s.get("nome", "")))
                if slug and s.get("nome_completo"):
                    civil.setdefault(normalizar(s["nome_completo"]), slug)
        except Exception:
            pass

    # base do fuzzy: tokens do nome de urna de cada parlamentar
    urna_tokens = {}
    for chave, slug in nome_para_slug.items():
        t = [x for x in chave.split() if x not in _STOP_NOME]
        if len(t) >= 2:
            urna_tokens.setdefault(slug, t)
    plist = [(t, slug) for slug, t in urna_tokens.items()]

    def _fuzzy(nome):
        ct = _tokens_nome(nome)
        if len(ct) < 2:
            return None
        cs = set(ct)
        cand = [(t, slug) for t, slug in plist if t[0] == ct[0] and set(t) <= cs]
        if not cand:
            return None
        cand.sort(key=lambda x: len(x[0]), reverse=True)
        if len(cand) > 1 and len(cand[0][0]) == len(cand[1][0]):
            return None                     # empate no mais específico: ambíguo
        return cand[0][1]

    def resolver(nome):
        k = normalizar(nome)
        return nome_para_slug.get(k) or civil.get(k) or _fuzzy(nome)

    print(f"  resolvedor de apoiador: {len(civil):,} nomes civis mapeados")
    return resolver


def carregar_apadrinhamento(df, resolver_apoiador):
    """
    ESTIMATIVA das emendas de RELATOR (RP9, o "orçamento secreto") que cada
    parlamentar indicou informalmente. Montada de duas fontes:

    - 2022: "Relação de indicações" (CMO) — registro limpo, por autor e valor
      solicitado. Foi ela que expôs erros da planilha de apoiamentos.
    - 2020-2021: "Apoiamentos RP8 e 9" (Portal/ADPF), ligada à base pelo nº do
      empenho. Como uma emenda de relator costuma ter vários padrinhos, o valor
      de cada empenho é RATEADO pelo nº de padrinhos; apoios retirados e códigos
      comprovadamente errados (APAD_BLOCKLIST) são descartados.

    É explicitamente uma estimativa (fontes e critérios diferentes por ano).
    Devolve {slug: {valor, emendas, por_ano, top_beneficiarios, estimativa}}.
    """
    reg = {}

    def _reg(slug):
        return reg.setdefault(slug, {"valor": 0.0, "emendas": 0,
                                     "por_ano": defaultdict(float),
                                     "benef": defaultdict(lambda: [0.0, 0, ""])})

    # (A) 2022 — Relação de indicações (limpa, por autor)
    if CSV_INDICACOES.exists():
        ind = pd.read_excel(CSV_INDICACOES, dtype=str)
        ind["_v"] = pd.to_numeric(ind.get("Valor Solicitado"), errors="coerce").fillna(0)
        c_ben = _col_norm(ind, "NOME BENEFICIARIO")
        c_cnpj = _col_norm(ind, "CNPJ BENEFICIARIO")
        for row in ind.itertuples(index=False):
            rr = dict(zip(ind.columns, row))
            slug = resolver_apoiador(str(rr.get("Autor", "")))
            if not slug:
                continue
            v = float(rr["_v"])
            d = _reg(slug)
            d["valor"] += v
            d["emendas"] += 1
            d["por_ano"][2022] += v
            ben = d["benef"][str(rr.get(c_ben) or "—")]
            ben[0] += v
            ben[1] += 1
            cn = "".join(ch for ch in str(rr.get(c_cnpj) or "") if ch.isdigit())
            ben[2] = cn or ben[2]
    else:
        print(f"    AVISO: {CSV_INDICACOES.name} ausente — 2022 sem indicações")

    # (B) 2020-2021 — Apoiamentos, rateado pelo nº de padrinhos, com blocklist
    if CSV_APOIAMENTOS.exists():
        b = df.assign(_e=df["Código Empenho"].astype(str)).groupby("_e").agg(
            valor=("valor", "sum"), nome=("favorecido_rotulo", "first"),
            cnpj=("cnpj14", "first"))
        emp_valor, emp_nome, emp_cnpj = (b["valor"].to_dict(), b["nome"].to_dict(),
                                         b["cnpj"].to_dict())
        ap = pd.read_csv(CSV_APOIAMENTOS, dtype=str, encoding="latin-1", sep=None,
                         engine="python", keep_default_na=False)
        c_emp = _col_norm(ap, "NUMERO COMPLETO DA NOTA DE EMPENHO")
        c_cod = _col_norm(ap, "CODIGO DO APOIADOR")
        c_nome = _col_norm(ap, "NOME DO APOIADOR")
        c_ano = _col_norm(ap, "ANO DA EMENDA")
        c_tipo = _col_norm(ap, "TIPO DE EMENDA")
        c_ret = _col_norm(ap, "DATA DA RETIRADA DO APOIO")
        ap = ap[ap[c_tipo].str.contains("RP9", na=False)
                & ap[c_ano].isin(["2020", "2021"])
                & (ap[c_ret].astype(str).str.strip() == "")
                & (~ap[c_cod].astype(str).str.strip().isin(APAD_BLOCKLIST))].copy()
        ap["_n"] = ap.groupby(c_emp)[c_nome].transform("nunique").clip(lower=1)
        for row in ap.itertuples(index=False):
            rr = dict(zip(ap.columns, row))
            emp = str(rr.get(c_emp, "")).strip()
            if emp not in emp_valor:
                continue
            slug = resolver_apoiador(str(rr.get(c_nome, "")))
            if not slug:
                continue
            v = emp_valor[emp] / int(rr["_n"])
            d = _reg(slug)
            d["valor"] += v
            d["emendas"] += 1
            d["por_ano"][int(rr.get(c_ano) or 0)] += v
            ben = d["benef"][emp_nome.get(emp, "—")]
            ben[0] += v
            ben[1] += 1
            ben[2] = emp_cnpj.get(emp, "") or ben[2]

    saida = {}
    for slug, d in reg.items():
        if d["valor"] <= 0:
            continue
        top = sorted(d["benef"].items(), key=lambda kv: kv[1][0], reverse=True)[:10]
        saida[slug] = {
            "estimativa": True,
            "valor": round(d["valor"], 2),
            "emendas": int(d["emendas"]),
            "por_ano": {int(a): round(v, 2) for a, v in sorted(d["por_ano"].items()) if v},
            "top_beneficiarios": [
                {"nome": titulo_simples(n), "valor": round(x[0], 2), "empenhos": x[1],
                 "cnpj": x[2] if re.fullmatch(r"\d{14}", x[2] or "") else None}
                for n, x in top if x[0] > 0],
        }
    print(f"  {len(saida):,} parlamentares com estimativa de orçamento secreto (RP9)")
    return saida


# Observação que não diz nada sobre a finalidade (é só ajuste contábil).
_OBS_BUROCRATICA = re.compile(
    r"ANULAC|CANCELAMENTO|RESTOS A PAGAR|REVERSAO|\bSALDO\b|CREDITO ROTATIVO|"
    r"FOLHA DE PAGAMENTO", re.I)
# Início de um trecho que descreve, com clareza, o que o empenho pagou.
_OBS_INICIO = re.compile(
    r"\b(AQUISI[CÇ][AÃ]O DE |PAGAMENTO DE BOLSIST\w* |DESAPROPRIA[CÇ][AÃ]O |"
    r"CONSTRU[CÇ][AÃ]O DE |REFORMA (?:E |DE |DA |DO )?|IMPLANTA[CÇ][AÃ]O D[EOA] )", re.I)
# Fim do trecho: pontuação forte ou referências de processo/edital.
_OBS_FIM = re.compile(
    r"\s*(?:,\s|;|\.\s|\(|\bCONF|\bPROC|\bTED\b|\bDSE\b|\bEDITAL|\bN[º°]|\bREF\.)",
    re.I)
# Órgãos federais frequentes que a fonte trunca — nome curto e reconhecível.
_ORGAO_CURTO = {
    "conselho nacional de desenvolvimento cientif": "CNPq",
    "instituto chico mendes de conservacao da bi": "ICMBio",
    "instituto nacional de colonizacao e reforma": "Incra",
    "fundacao nacional dos povos indi": "Funai",
    "instituto federal de educacao, ciencia e t": "Institutos Federais",
    "servico federal de processamento de dados": "Serpro",
    "fundacao nacional de artes": "Funarte",
}


def _orgao_curto(orgao):
    """Nome do órgão para exibição; encurta os federais que a fonte trunca."""
    base = str(orgao or "").split(" - ")[0].strip()
    chave = normalizar(base).lower()
    for pref, curto in _ORGAO_CURTO.items():
        if chave.startswith(pref):
            return curto
    return titulo_simples(base)


def _proposito_empenho(observacao, acao):
    """O que o empenho pagou, para favorecido pessoa física: usa o trecho
    concreto da Observação quando há um; senão, a ação orçamentária (sempre
    legível). Nunca inventa nem corta no meio da palavra — só recorta e limpa
    o que veio na fonte."""
    o = re.sub(r"\s+", " ", str(observacao or "")).strip()
    # junta palavra quebrada por hífen na fonte ("EQUI- PADOS" -> "EQUIPADOS")
    o = re.sub(r"(\w)-\s+(\w)", r"\1\2", o)
    if o and not _OBS_BUROCRATICA.search(o):
        m = _OBS_INICIO.search(o)
        if m:
            trecho = o[m.start():]
            trecho = _OBS_FIM.split(trecho, 1)[0].strip(" .,;:-")
            if len(trecho) > 90:                 # não corta palavra: último espaço
                trecho = trecho[:90].rsplit(" ", 1)[0]
            if len(trecho) >= 8:
                return titulo_simples(trecho)
    return titulo_simples(acao) if acao else ""


def rotular_favorecido(nome, cnpj, cod_ug, orgao_sup, orgao, acao, elemento,
                       observacao, municipios):
    """
    Devolve (rótulo, detalhe) para exibição.

    Três problemas da fonte são tratados aqui:

    1. Nomes genéricos — "FUNDO MUNICIPAL DE SAUDE" não diz a cidade. O CNPJ
       resolve o município na base do TransfereGov.
    2. Favorecido igual à unidade gestora — nesses casos o "favorecido" é o
       próprio órgão que paga, não quem recebeu. O rótulo passa a descrever o
       gasto, a partir da ação e do elemento de despesa; o destinatário final
       (bolsista, beneficiário) não consta da fonte.
    3. Pessoa física (CPF mascarado) — o empenho é nominal: o nome é do
       responsável (coordenador de projeto, bolsista, contratado), não
       necessariamente quem recebeu. O rótulo mantém o nome e explica o que o
       dinheiro pagou (ação/observação) e por qual órgão.
    """
    nome = (nome or "").strip()
    if not nome:
        return "Sem informação", None

    # caso 3: pessoa física — CPF mascarado tem '*' no código
    if "*" in str(cnpj):
        proposito = _proposito_empenho(observacao, acao)
        org = _orgao_curto(orgao) if orgao else (orgao_sup or "")
        cabeca = " — ".join(p for p in [proposito, org] if p)
        detalhe = ("Pessoa física: o empenho é nominal (o nome é o do responsável "
                   "— coordenador, bolsista ou contratado —, não necessariamente "
                   "quem recebeu o valor).")
        if cabeca:
            detalhe = f"{cabeca}. {detalhe}"
        return titulo_simples(nome), detalhe

    # caso 2: pagamento direto do próprio órgão
    if cnpj and cod_ug and str(cnpj) == str(cod_ug):
        acao_legivel = titulo_simples(acao) if acao else "despesa não detalhada"
        rotulo = f"{orgao_sup or 'Órgão federal'} — {acao_legivel}"
        detalhe = ("Pagamento direto do próprio órgão: o campo de favorecido traz "
                   "a unidade que executa a despesa, não quem recebeu.")
        if elemento and "Pessoas Físic" in str(elemento):
            detalhe += " A despesa é auxílio financeiro a pessoas físicas (bolsas)."
        detalhe += " A fonte não identifica os destinatários finais."
        return rotulo, detalhe

    # caso 1: acrescenta o município quando o nome não o traz
    lugar = municipios.get(str(cnpj)) if cnpj else None
    if lugar:
        municipio, uf = lugar
        if municipio and normalizar(municipio) not in normalizar(nome):
            # nomes vêm truncados da fonte e às vezes terminam em vírgula
            limpo = titulo_simples(nome).rstrip(" ,.-")
            return f"{limpo} — {titulo_simples(municipio)}/{uf}", None

    return titulo_simples(nome).rstrip(" ,.-"), None


# Siglas que devem permanecer em caixa alta ao converter os nomes da fonte.
SIGLAS = {
    "sus", "fms", "fnde", "pab", "suas", "cras", "creas", "upa", "ubs", "samu",
    "iff", "ong", "s.a", "sa", "ltda", "eireli", "me", "epp", "cnpj", "df",
    "df.", "gm", "hu", "uti", "ufc", "ufpe", "ufmg", "ufrj", "usp", "unb",
}


def titulo_simples(txt: str) -> str:
    """Caixa-alta da fonte -> leitura humana (Título, acentos, abreviações).

    Delega ao módulo `limpeza`, que normaliza sem inventar: restaura acentos
    de palavras conhecidas, expande abreviações seguras e nunca completa
    palavras truncadas pela fonte.
    """
    if not isinstance(txt, str):
        return ""
    return limpar_texto(txt)


def origem_da_ressalva(texto: str) -> str:
    """
    Extrai o nome do ex-parlamentar da anotação da fonte.
    "EX-PARLAMENTAR CARMEN ZANOTTO, NOS TERMOS ART. 78 LDO 2025 ..." -> "Carmen Zanotto"
    """
    m = re.match(r"EX-PARLAMENTAR\s+(.+?)\s*,", texto)
    return m.group(1).title() if m else texto.capitalize()


def extrair_destino(subtitulo: str, codigo_subtitulo: str):
    """Retorna (escopo, uf) a partir do localizador do empenho."""
    txt = normalizar(subtitulo)
    # tenta primeiro o código (resolve os nomes truncados/ambíguos)
    cod4 = str(codigo_subtitulo)[-4:] if codigo_subtitulo else ""
    sufixo = txt.split(" - ")[-1].strip() if " - " in txt else txt

    if sufixo.startswith("NACIONAL"):
        return "nacional", None
    if sufixo.startswith("NA REGIAO"):
        return "regional", None
    if sufixo.startswith("EXTERIOR"):
        return "exterior", None
    if sufixo.startswith("NO MUNICIPIO") or sufixo.startswith("EM MUNICIPIOS"):
        return "municipal", COD_LOCALIZADOR_UF.get(cod4)
    if sufixo.startswith("NO ESTADO") or sufixo.startswith("NO DISTRITO FEDERAL"):
        if cod4 in COD_LOCALIZADOR_UF:
            return "estadual", COD_LOCALIZADOR_UF[cod4]
        for prefixo, uf in TEXTO_LOCALIZADOR_UF:
            if sufixo.startswith(prefixo):
                return "estadual", uf
        return "estadual", None
    if cod4 in COD_LOCALIZADOR_UF:
        return "estadual", COD_LOCALIZADOR_UF[cod4]
    return "outro", None


def legislatura_do_ano(ano) -> int | None:
    try:
        ano = int(ano)
    except (TypeError, ValueError):
        return None
    for leg, anos in LEGISLATURAS.items():
        if ano in anos:
            return leg
    return None


# ---------------------------------------------------------------------------
# Enriquecimento: Câmara e Senado
# ---------------------------------------------------------------------------

def _cache_json(nome_arquivo: str, gerar):
    """Lê do cache se existir; senão executa `gerar()` e salva."""
    DIR_CACHE.mkdir(parents=True, exist_ok=True)
    caminho = DIR_CACHE / nome_arquivo
    if caminho.exists():
        return json.loads(caminho.read_text(encoding="utf-8"))
    dados = gerar()
    caminho.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
    return dados


def _get_json(url: str, tentativas: int = 4):
    """
    GET com repetição em falha transitória. As APIs da Câmara e do Senado
    devolvem 5xx esporádicos; sem isso, um único timeout derruba a coleta
    inteira.
    """
    import time
    import requests

    ultimo = None
    for n in range(tentativas):
        try:
            r = requests.get(url, headers={"Accept": "application/json"}, timeout=60)
            r.raise_for_status()
            return r.json()
        except Exception as exc:
            ultimo = exc
            if n < tentativas - 1:
                time.sleep(2 ** n)  # 1s, 2s, 4s
    raise ultimo


def baixar_deputados():
    """
    Deputados de cada legislatura em LEGISLATURAS_CONSULTA, via API da Câmara.
    O cache é por legislatura: uma falha isolada não descarta o que já veio.
    """
    def gerar_uma(leg):
        deputados = []
        url = (
            "https://dadosabertos.camara.leg.br/api/v2/deputados"
            f"?idLegislatura={leg}&itens=100&ordem=ASC&ordenarPor=nome"
        )
        while url:
            corpo = _get_json(url)
            for d in corpo["dados"]:
                deputados.append({
                    "nome": d["nome"],
                    "partido": d.get("siglaPartido"),
                    "uf": d.get("siglaUf"),
                    "foto": d.get("urlFoto"),
                    "legislatura": leg,
                    "id_camara": d.get("id"),
                })
            url = next((l["href"] for l in corpo.get("links", []) if l["rel"] == "next"), None)
        return deputados

    todos, faltaram = [], []
    for leg in LEGISLATURAS_CONSULTA:
        try:
            todos.extend(_cache_json(f"deputados_leg{leg}.json", lambda l=leg: gerar_uma(l)))
        except Exception as exc:
            faltaram.append((leg, str(exc)[:60]))
    for leg, erro in faltaram:
        print(f"    AVISO: deputados da {leg}ª legislatura indisponíveis ({erro})")
    return todos


def baixar_senadores():
    """Senadores de cada legislatura em LEGISLATURAS_CONSULTA, via API do Senado."""
    def gerar_uma(leg):
        url = f"https://legis.senado.leg.br/dadosabertos/senador/lista/legislatura/{leg}"
        lista = (_get_json(url).get("ListaParlamentarLegislatura", {})
                 .get("Parlamentares", {}).get("Parlamentar", []))
        if isinstance(lista, dict):      # a API devolve objeto quando há 1 só
            lista = [lista]
        return [{
            "nome": p.get("IdentificacaoParlamentar", {}).get("NomeParlamentar"),
            "nome_completo": p.get("IdentificacaoParlamentar", {}).get("NomeCompletoParlamentar"),
            "partido": p.get("IdentificacaoParlamentar", {}).get("SiglaPartidoParlamentar"),
            "uf": p.get("IdentificacaoParlamentar", {}).get("UfParlamentar"),
            "foto": p.get("IdentificacaoParlamentar", {}).get("UrlFotoParlamentar"),
            "legislatura": leg,
        } for p in lista]

    todos, faltaram = [], []
    for leg in LEGISLATURAS_CONSULTA:
        try:
            todos.extend(_cache_json(f"senadores_leg{leg}.json", lambda l=leg: gerar_uma(l)))
        except Exception as exc:
            faltaram.append((leg, str(exc)[:60]))
    for leg, erro in faltaram:
        print(f"    AVISO: senadores da {leg}ª legislatura indisponíveis ({erro})")
    return todos


def _novo_registro():
    return {
        "cargos": set(),
        # legislaturas por cargo — é o que sustenta a linha de mandatos
        "mandatos": {"Deputado(a) Federal": set(), "Senador(a)": set()},
        "legislaturas": set(), "uf": None, "partido": None, "foto": None,
        "id_camara": None,
    }


def montar_indice_parlamentares(deputados, senadores):
    """Índice nome_normalizado -> dados do parlamentar (cargo, uf, partido...)."""
    indice = {}
    # Ordenado por legislatura: a mais recente prevalece em partido/UF/foto
    for d in sorted(deputados, key=lambda x: x["legislatura"]):
        registro = indice.setdefault(normalizar(d["nome"]), _novo_registro())
        registro["cargos"].add("Deputado(a) Federal")
        registro["mandatos"]["Deputado(a) Federal"].add(d["legislatura"])
        registro["legislaturas"].add(d["legislatura"])
        registro["uf"] = d["uf"] or registro["uf"]
        registro["partido"] = d["partido"] or registro["partido"]
        registro["foto"] = d["foto"] or registro["foto"]
        registro["id_camara"] = d.get("id_camara") or registro["id_camara"]

    for s in sorted(senadores, key=lambda x: x["legislatura"]):
        if not s["nome"]:
            continue
        registro = indice.setdefault(normalizar(s["nome"]), _novo_registro())
        registro["cargos"].add("Senador(a)")
        registro["mandatos"]["Senador(a)"].add(s["legislatura"])
        registro["legislaturas"].add(s["legislatura"])
        registro["uf"] = s["uf"] or registro["uf"]
        registro["partido"] = s["partido"] or registro["partido"]
        registro["foto"] = registro["foto"] or s["foto"]
        # nome completo também vira chave alternativa de busca
        if s.get("nome_completo"):
            indice.setdefault(normalizar(s["nome_completo"]), registro)
    return indice


# A ficha exibe a foto a 96x128 CSS px; o dobro cobre telas retina.
FOTO_MAX = (192, 256)


def reduzir_foto(caminho: Path) -> None:
    """
    Reduz a imagem ao tamanho de exibição, se ela for maior. As fontes
    entregam de 114x152 a 1152x1441 — sem isso, as maiores dominam o peso
    do repositório sem nenhum ganho visível.
    """
    try:
        from PIL import Image
    except ImportError:
        return  # sem Pillow, guarda no tamanho original
    with Image.open(caminho) as img:
        if img.width <= FOTO_MAX[0] and img.height <= FOTO_MAX[1]:
            return
        img = img.convert("RGB")
        img.thumbnail(FOTO_MAX, Image.LANCZOS)
        img.save(caminho, "JPEG", quality=82, optimize=True)


def baixar_fotos(mapa_fotos: dict) -> set:
    """
    Baixa as fotos para site/data/fotos/{slug}.jpg e devolve os slugs obtidos.
    Idempotente: arquivo já existente é pulado, então reexecutar sai de graça.
    Hospedar as imagens junto do site evita depender dos servidores da Câmara
    e do Senado depois da publicação.
    """
    import requests

    DIR_FOTOS.mkdir(parents=True, exist_ok=True)
    sessao = requests.Session()
    sessao.headers.update({"User-Agent": "Emendometro/1.0 (jornalismo de dados)"})

    obtidas, falhas, ja_tinha = set(), [], 0
    total = len(mapa_fotos)

    for i, (slug, url) in enumerate(sorted(mapa_fotos.items()), 1):
        destino = DIR_FOTOS / f"{slug}.jpg"
        if destino.exists() and destino.stat().st_size > 0:
            obtidas.add(slug)
            ja_tinha += 1
            continue
        try:
            r = sessao.get(url, timeout=30)
            r.raise_for_status()
            if not r.content:
                raise ValueError("resposta vazia")
            destino.write_bytes(r.content)
            reduzir_foto(destino)
            obtidas.add(slug)
        except Exception as exc:
            falhas.append((slug, str(exc)[:80]))
            destino.unlink(missing_ok=True)
        if i % 100 == 0:
            print(f"    {i}/{total} processadas...")

    novas = len(obtidas) - ja_tinha
    print(f"  {len(obtidas)}/{total} fotos disponíveis "
          f"({novas} baixadas agora, {ja_tinha} já em disco)")
    if falhas:
        print(f"  {len(falhas)} falharam; esses perfis seguem com a URL remota.")
        for slug, erro in falhas[:5]:
            print(f"    - {slug}: {erro}")
    return obtidas


def buscar_parlamentar(nome_norm: str, indice: dict):
    """Busca exata e, se falhar, por prefixo (nomes truncados na base)."""
    if nome_norm in indice:
        return indice[nome_norm]
    candidatos = [v for k, v in indice.items() if k.startswith(nome_norm) or nome_norm.startswith(k)]
    if len(candidatos) == 1:
        return candidatos[0]
    return None


# ---------------------------------------------------------------------------
# Processamento principal
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sem-enriquecimento", action="store_true",
                        help="não consulta as APIs da Câmara/Senado")
    parser.add_argument("--sem-fotos", action="store_true",
                        help="não baixa as fotos; mantém as URLs remotas")
    args = parser.parse_args()

    print(f"Lendo {CSV_ENTRADA.name} ...")
    # Todas as colunas: além do que a agregação usa, o site oferece o download
    # do recorte bruto por parlamentar, e ali a fonte vai inteira.
    df = pd.read_csv(CSV_ENTRADA, low_memory=False)
    # As colunas do download bruto são as da fonte, capturadas antes de adaptar.
    colunas_originais = list(df.columns)
    print(f"  {len(df):,} empenhos carregados ({len(colunas_originais)} colunas)")

    if eh_esquema_colab(df):
        print("  Esquema da API (Colab) detectado — adaptando colunas.")
        df = adaptar_esquema_colab(df)
    else:
        print("  Esquema do Portal (download em massa) detectado.")

    # --- autor: separa nome e número da emenda -----------------------------
    partes = df["Autor Emenda"].fillna("").str.split(r"\s*/\s*EMENDA\s*", regex=True)
    nome_bruto = partes.str[0].map(normalizar)
    # Alguns nomes trazem anexada a ressalva de emenda herdada de ex-parlamentar
    # ("FULANO (EX-PARLAMENTAR BELTRANO, NOS TERMOS ART. 78 ...)"). O nome fica
    # limpo e a ressalva vai para um campo próprio.
    df["autor_nome"] = nome_bruto.str.split("(", regex=False).str[0].str.strip()
    # unifica grafias do mesmo autor (AUTOR_ALIASES), adotando o nome do perfil-alvo
    slug_de = {n: slugify(n) for n in df["autor_nome"].unique()}
    slug_autor = df["autor_nome"].map(slug_de)
    for de, para in AUTOR_ALIASES.items():
        alvo = df.loc[slug_autor == para, "autor_nome"]
        if len(alvo) and (slug_autor == de).any():
            df.loc[slug_autor == de, "autor_nome"] = alvo.mode().iat[0]
            print(f"  apelido unificado: {de} -> {para}")
    df["autor_ressalva"] = (
        nome_bruto.str.extract(r"\((.+?)\)?$", expand=False).str.strip()
    )
    df["num_emenda"] = partes.str[1].where(partes.str.len() > 1)
    # Classificação do tipo: quando a coleta traz `_tipo_emenda` (categoria
    # oriunda do código tipoEmenda do Portal), ela é a fonte da verdade — resolve
    # o caso "S/I", em que o nome do autor não identifica bancada/comissão.
    # Sem essa coluna (base antiga), cai na classificação pelo nome.
    CATEGORIAS = {"parlamentar", "bancada", "comissao", "relator"}
    if "_tipo_emenda" in df.columns:
        cat = df["_tipo_emenda"].fillna("").map(normalizar).str.lower()
        df["tipo_autor"] = cat.where(cat.isin(CATEGORIAS),
                                     df["autor_nome"].map(classificar_autor))
    else:
        df["tipo_autor"] = df["autor_nome"].map(classificar_autor)

    # --- valor com sinal (cancelamentos subtraem) ---------------------------
    especie = df["Espécie Empenho"].fillna("").map(normalizar)
    df["sinal"] = especie.map(lambda e: -1 if e in ESPECIES_NEGATIVAS else 1)
    df["valor"] = df["Valor Original do Empenho"].fillna(0) * df["sinal"]

    # --- destino geográfico e legislatura -----------------------------------
    destinos = [
        extrair_destino(s, c)
        for s, c in zip(df["Subtítulo (Localizador)"], df["Código Subtítulo (Localizador)"])
    ]
    df["escopo_destino"] = [d[0] for d in destinos]
    df["uf_destino"] = [d[1] for d in destinos]
    df["legislatura"] = df["ano"].map(legislatura_do_ano)

    # --- rótulo de favorecido -----------------------------------------------
    print("\nResolvendo os favorecidos (município e pagamentos diretos)...")
    municipios = carregar_proponentes()
    portais = carregar_portais()
    print(f"  {len(portais['municipal']):,} portais municipais e "
          f"{len(portais['estadual']):,} estaduais (PNTP/CGU)")
    cnpjs = df["Código Favorecido"].astype(str).str.zfill(14)
    ugs = df["Código Unidade Gestora"].astype(str)

    obs_col = df["Observação"] if "Observação" in df.columns else [""] * len(df)
    rotulos = [
        rotular_favorecido(nome, cnpj, ug, orgao_sup, orgao, acao, elemento, obs, municipios)
        for nome, cnpj, ug, orgao_sup, orgao, acao, elemento, obs in zip(
            df["Favorecido"], df["Código Favorecido"], ugs,
            df["Órgão Superior"], df["Órgão"], df["Ação"],
            df["Elemento de Despesa"], obs_col)
    ]
    df["favorecido_rotulo"] = [r[0] for r in rotulos]
    df["favorecido_detalhe"] = [r[1] for r in rotulos]
    df["pagamento_direto"] = df["favorecido_detalhe"].notna()
    # chave de agrupamento: o CNPJ identifica a entidade. Pessoa física não tem
    # CNPJ; agrupa por nome + dígitos visíveis do CPF ("***.236.810-**") para
    # não fundir homônimos numa pessoa só.
    df["cnpj14"] = cnpjs
    digitos_cpf = df["Código Favorecido"].astype(str).str.replace(r"\D", "", regex=True)
    chave_pf = df["favorecido_rotulo"].str.upper().str.strip() + "|" + digitos_cpf
    df["favorecido_chave"] = cnpjs.where(cnpjs.str.fullmatch(r"\d{14}"), chave_pf)

    resolvidos = cnpjs.isin(municipios).sum()
    print(f"  {len(municipios):,} CNPJs no TransfereGov; "
          f"{resolvidos:,} empenhos com município resolvido "
          f"({100 * resolvidos / len(df):.1f}%)")
    print(f"  {df['pagamento_direto'].sum():,} empenhos com nota explicativa "
          f"(pagamento direto do órgão ou favorecido pessoa física)")

    # --- execução na ponta (TransfereGov) ------------------------------------
    print("\nRastreando a execução (empenho -> convênio -> contrato)...")
    df["chave_empenho"] = (df["Código Unidade Gestora"].astype(str).str.zfill(6)
                           + "|" + df["Código Empenho Resumido"].astype(str))
    execucao = carregar_execucao()
    if not execucao.empty:
        alcancados = df["chave_empenho"].isin(set(execucao["chave"])).sum()
        print(f"  {len(execucao):,} pares empenho-contrato; "
              f"{alcancados:,} empenhos chegam a um contrato "
              f"({100 * alcancados / len(df):.1f}%)")

    resumo_tipos = df.groupby("tipo_autor")["valor"].agg(["sum", "count"])
    print("\nPor tipo de autor:")
    print(resumo_tipos.to_string())

    # --- enriquecimento ------------------------------------------------------
    indice_parl = {}
    if not args.sem_enriquecimento:
        print("\nConsultando APIs da Câmara e do Senado (com cache local)...")
        try:
            deputados = baixar_deputados()
            senadores = baixar_senadores()
            indice_parl = montar_indice_parlamentares(deputados, senadores)
            print(f"  {len(deputados):,} registros de deputados, {len(senadores):,} senadores")
        except Exception as exc:
            print(f"  AVISO: enriquecimento falhou ({exc}). Seguindo sem UF/partido.")

    # --- fotos ---------------------------------------------------------------
    # Baixadas antes da agregação para que cada perfil já saia apontando para o
    # arquivo local; quem falhar continua com a URL remota como reserva.
    fotos_locais = set()
    if indice_parl and not args.sem_fotos:
        mapa_fotos = {}
        for autor in df.loc[df["tipo_autor"] == "parlamentar", "autor_nome"].unique():
            reg = buscar_parlamentar(autor, indice_parl)
            if reg and reg.get("foto"):
                mapa_fotos[slugify(autor)] = reg["foto"]
        print(f"\nBaixando fotos ({len(mapa_fotos)} parlamentares com imagem)...")
        try:
            fotos_locais = baixar_fotos(mapa_fotos)
        except Exception as exc:
            print(f"  AVISO: download de fotos falhou ({exc}). Mantendo URLs remotas.")

    # --- emendas paralelas (apadrinhamento ADPF 854 / CMO) -------------------
    # Liga o apoiador à página do parlamentar pelo NOME (o "Código do apoiador"
    # das planilhas não é o id da Câmara, então casar por id daria falso match).
    nome_para_slug = {normalizar(a): slugify(a)
                      for a in df.loc[df["tipo_autor"] == "parlamentar", "autor_nome"].unique()}
    print("\nCruzando emendas apadrinhadas (ADPF 854 / CMO)...")
    try:
        resolver_ap = montar_resolver_apoiador(nome_para_slug)
        apadrinhamento = carregar_apadrinhamento(df, resolver_ap)
    except Exception as exc:
        print(f"  AVISO: apadrinhamento indisponível ({str(exc)[:80]})")
        apadrinhamento = {}

    # --- agregação por autor -------------------------------------------------
    # Código da ação orçamentária por nome de ação (ex.: "GOVERNANCA..." -> "2000").
    # O código liga cada ação à sua descrição oficial do Cadastro de Ações (SIOP),
    # que o site carrega de site/data/acao_descricoes.json para explicar o gasto.
    if "Código Ação" in df.columns:
        codigo_por_acao = (df.dropna(subset=["Código Ação"])
                           .groupby("Ação")["Código Ação"]
                           .agg(lambda s: s.mode().iat[0] if not s.mode().empty else None)
                           .to_dict())
    else:
        codigo_por_acao = {}
    print(f"  {sum(1 for v in codigo_por_acao.values() if v):,} ações com código SIOP")

    # rótulo legível memoizado, para o array de empenhos (drill-down) não
    # recustar a limpeza a cada linha
    _cache_rotulo = {}
    def rotulo_limpo(v):
        v = "" if v is None else str(v)
        if v not in _cache_rotulo:
            _cache_rotulo[v] = limpar_texto(v)
        return _cache_rotulo[v]

    # cap do array de empenhos por parlamentar: acima disso, o drill-down fica
    # desligado (só perfis individuais chegam perto, e raramente passam disso)
    CAP_EMPENHOS = 12000

    print("\nAgregando por autor...")
    DIR_PARLAMENTARES.mkdir(parents=True, exist_ok=True)

    indice_site = []
    nao_encontrados = []

    for (autor, tipo), grupo in df.groupby(["autor_nome", "tipo_autor"]):
        # "sem_info" não é uma entidade selecionável; seu valor fica em `metodologia`
        if not autor or tipo == "sem_info":
            continue
        slug = slugify(autor)

        def agrega(coluna, top=None, rotulos=None):
            agg = (grupo.groupby(coluna)["valor"].agg(["sum", "count"])
                   .sort_values("sum", ascending=False))
            agg = agg[agg["sum"] != 0]
            if top:
                agg = agg.head(top)
            itens = []
            for idx, linha in agg.iterrows():
                item = {"nome": limpar_texto(str(idx)),
                        "valor": round(linha["sum"], 2),
                        "empenhos": int(linha["count"])}
                if rotulos:
                    cod = rotulos.get(idx)
                    if isinstance(cod, str) and cod.strip():
                        item["codigo"] = cod.strip()
                itens.append(item)
            return itens

        total = round(grupo["valor"].sum(), 2)
        detalhe = {
            "nome": autor.title(),
            "slug": slug,
            "tipo": tipo,
            "total": total,  # líquido
            "total_bruto": round(grupo.loc[grupo["sinal"] > 0, "valor"].sum(), 2),
            "total_cancelado": round(abs(grupo.loc[grupo["sinal"] < 0, "valor"].sum()), 2),
            "empenhos": len(grupo),
            "emendas_distintas": int(grupo["num_emenda"].nunique()),
            "por_ano": {int(a): round(v, 2) for a, v in grupo.groupby("ano")["valor"].sum().items()},
            "por_legislatura": {int(l): round(v, 2) for l, v in
                                grupo.dropna(subset=["legislatura"]).groupby("legislatura")["valor"].sum().items()},
            "por_funcao": agrega("Função"),
            "por_orgao": agrega("Órgão Superior"),
            "por_acao": agrega("Ação", top=15, rotulos=codigo_por_acao),
            "por_grupo_despesa": agrega("Grupo de Despesa"),
            "top_favorecidos": agrega_favorecidos(grupo, top=25),
            "por_uf_destino": {uf: round(v, 2) for uf, v in
                               grupo.dropna(subset=["uf_destino"]).groupby("uf_destino")["valor"].sum().items()
                               if v != 0},
            "por_escopo_destino": {e: round(v, 2) for e, v in
                                   grupo.groupby("escopo_destino")["valor"].sum().items() if v != 0},
        }

        executores = agrega_executores(grupo, execucao)
        if executores:
            detalhe["executores"] = executores

        # emendas paralelas apadrinhadas (só para parlamentar individual)
        if tipo == "parlamentar" and slug in apadrinhamento:
            detalhe["apadrinhamento"] = apadrinhamento[slug]

        detalhe["dados_brutos"] = exportar_bruto(grupo, slug, colunas_originais)

        # Array enxuto de empenhos para o filtro na própria página (drill-down):
        # ano, área, ministério, ação (+código p/ descrição), UF, favorecido e
        # valor. Só para parlamentar individual e abaixo do teto de tamanho.
        if tipo == "parlamentar" and len(grupo) <= CAP_EMPENHOS:
            emp = []
            for ano_, fu, org, ac, uf, fnome, fchave, val in zip(
                    grupo["ano"], grupo["Função"], grupo["Órgão Superior"],
                    grupo["Ação"], grupo["uf_destino"], grupo["favorecido_rotulo"],
                    grupo["favorecido_chave"], grupo["valor"]):
                chave = str(fchave)
                emp.append({
                    "a": int(ano_) if pd.notna(ano_) else None,
                    "f": rotulo_limpo(fu),
                    "o": rotulo_limpo(org),
                    "ac": rotulo_limpo(ac),
                    "cod": codigo_por_acao.get(ac, ""),
                    "u": uf if isinstance(uf, str) and uf else None,
                    "fn": fnome,
                    "fk": chave if re.fullmatch(r"\d{14}", chave) else None,
                    "v": round(float(val), 2),
                })
            detalhe["empenhos_lista"] = emp

        # A ressalva de emenda remanejada vale só para parte das emendas do
        # autor — de 8% a 100% do valor, conforme o caso. Sem a proporção, o
        # aviso daria a entender que caracteriza o perfil inteiro.
        com_ressalva = grupo[grupo["autor_ressalva"].notna()]
        if len(com_ressalva):
            detalhe["ressalva"] = {
                "origens": sorted({origem_da_ressalva(r)
                                   for r in com_ressalva["autor_ressalva"].unique()}),
                "emendas": int(com_ressalva["num_emenda"].nunique()),
                "emendas_total": int(grupo["num_emenda"].nunique()),
                "valor": round(com_ressalva.loc[com_ressalva["sinal"] > 0, "valor"].sum(), 2),
            }

        # dados do parlamentar (UF, partido, cargo, foto)
        registro = buscar_parlamentar(autor, indice_parl) if tipo == "parlamentar" else None
        mandatos_cargo = None   # legislaturas por cargo, p/ o filtro por cargo
        if registro:
            mandatos_cargo = {c: sorted(int(l) for l in legs)
                              for c, legs in registro["mandatos"].items() if legs}
            detalhe["cargo"] = " e ".join(sorted(registro["cargos"]))
            detalhe["uf"] = registro["uf"]
            detalhe["partido"] = registro["partido"]
            # arquivo local quando disponível; a URL de origem fica registrada
            detalhe["foto"] = (f"fotos/{slug}.jpg" if slug in fotos_locais
                               else registro["foto"])
            detalhe["foto_origem"] = registro["foto"]
            detalhe["legislaturas_mandato"] = sorted(registro["legislaturas"]) or None
            # um item por período contínuo em cada cargo, em ordem cronológica
            detalhe["mandatos"] = sorted(
                (
                    {
                        "cargo": cargo,
                        "legislaturas": bloco,
                        "inicio": anos_da_legislatura(bloco[0])[0],
                        "fim": anos_da_legislatura(bloco[-1])[1],
                    }
                    for cargo, legs in registro["mandatos"].items() if legs
                    for bloco in blocos_consecutivos(legs)
                ),
                key=lambda m: m["inicio"],
            )
        elif tipo == "parlamentar":
            nao_encontrados.append(autor)
        if tipo == "comissao":
            detalhe["cargo"] = "Comissão"
        elif tipo == "relator":
            detalhe["cargo"] = "Relator-geral"
        if tipo == "bancada":
            # "BANCADA DE SANTA CATARINA" / "BANCADA DO PARA" -> UF
            nome_uf = re.sub(r"^BANCADA\s+(DA|DE|DO|DOS|DAS)?\s*", "", autor).strip()
            detalhe["uf"] = NOME_ESTADO_UF.get(nome_uf)
            detalhe["cargo"] = "Bancada estadual"

        (DIR_PARLAMENTARES / f"{slug}.json").write_text(
            json.dumps(detalhe, ensure_ascii=False), encoding="utf-8")

        indice_site.append({
            "slug": slug,
            "nome": detalhe["nome"],
            "tipo": tipo,
            "cargo": detalhe.get("cargo"),
            "uf": detalhe.get("uf"),
            "partido": detalhe.get("partido"),
            "foto": detalhe.get("foto"),
            # legislaturas por cargo: sustenta o filtro "Deputado/Senador" antes
            # da legislatura (quem foi os dois aparece nos dois)
            "mandatos": mandatos_cargo,
            "legislaturas": sorted({int(l) for l in detalhe["por_legislatura"]}),
            "total": total,
            "total_bruto": detalhe["total_bruto"],
            "empenhos": len(grupo),
        })

    # Ordena pelo bruto: é a medida que responde "quem empenhou mais",
    # sempre positiva e comparável entre todos os autores.
    # Ordena pelo bruto: é a medida que responde "quem empenhou mais",
    # sempre positiva e comparável entre todos os autores.
    indice_site.sort(key=lambda x: -x["total_bruto"])

    print("\nMontando o índice de empresas e favorecidos...")
    empresas = gerar_base_empresas(df, execucao, indice_site, municipios, portais)
    print(f"  {len(empresas):,} favorecidos com CNPJ "
          f"({sum(e['e'] for e in empresas):,} classificados como empresa)")

    # --- ressalvas metodológicas (calculadas, não fixas) ---------------------
    orfaos = df[(df["sinal"] < 0) & (df["tipo_autor"] == "sem_info")]
    positivos_sem_autor = df[(df["sinal"] > 0) & (df["tipo_autor"] == "sem_info")]
    metodologia = {
        "criterio_valor": (
            "Valor líquido: empenhos ORIGINAL/REFORÇO somam; "
            "CANCELAMENTO, ANULAÇÃO e ESTORNO subtraem."
        ),
        "cancelamentos_sem_autor": {
            "empenhos": int(len(orfaos)),
            "valor": round(float(-orfaos["valor"].sum()), 2),
            "nota": (
                "Cancelamentos que o Portal da Transparência não vincula a nenhum autor. "
                "Como cada empenho tem código próprio, não é possível religá-los ao empenho "
                "original — logo NÃO são descontados de nenhum parlamentar. "
                "Os totais individuais são, nessa medida, um teto."
            ),
        },
        "empenhos_sem_autor": {
            "empenhos": int(len(positivos_sem_autor)),
            "valor": round(float(positivos_sem_autor["valor"].sum()), 2),
            "nota": "Empenhos positivos sem autor identificado na fonte; ficam fora dos perfis.",
        },
        "anos_cobertos": [int(a) for a in sorted(df["ano"].dropna().unique())],
        "legislaturas": {str(k): f"{min(v)}-{max(v)}" for k, v in LEGISLATURAS.items()},
        "nota_2026": (
            "2026 é ano corrente: os dados refletem apenas os empenhos já emitidos "
            "até a data de atualização."
        ),
    }

    (DIR_DADOS / "index.json").write_text(
        json.dumps({
            "atualizado_em": pd.Timestamp.now().strftime("%Y-%m-%d"),
            "fonte": ("Portal da Transparência, SIOP, TransfereGov, "
                      "APIs da Câmara e do Senado e avaliação PNTP (CGU)"),
            "total_geral": round(df["valor"].sum(), 2),
            "total_bruto_geral": round(df.loc[df["sinal"] > 0, "valor"].sum(), 2),
            "total_cancelado_geral": round(abs(df.loc[df["sinal"] < 0, "valor"].sum()), 2),
            # anos de cada legislatura, para rotular menus e fichas
            "anos_legislatura": {str(n): list(anos_da_legislatura(n))
                                 for n in LEGISLATURAS_CONSULTA},
            "metodologia": metodologia,
            "autores": indice_site,
        }, ensure_ascii=False), encoding="utf-8")

    # --- relatório -----------------------------------------------------------
    n_parl = sum(1 for a in indice_site if a["tipo"] == "parlamentar")
    n_com_uf = sum(1 for a in indice_site if a["tipo"] == "parlamentar" and a["uf"])
    print(f"\n{'='*60}")
    print(f"Arquivos gerados em {DIR_DADOS}")
    print(f"  index.json com {len(indice_site):,} autores")
    print(f"  {n_parl:,} parlamentares individuais ({n_com_uf:,} com UF/partido identificados)")
    print(f"  Total líquido geral: R$ {df['valor'].sum():,.2f}")
    arq = BASE_DIR / "parlamentares_nao_encontrados.txt"
    if nao_encontrados:
        arq.write_text("\n".join(sorted(set(nao_encontrados))), encoding="utf-8")
        print(f"  AVISO: {len(set(nao_encontrados))} nomes sem correspondência nas APIs -> {arq.name}")
    else:
        arq.unlink(missing_ok=True)   # não deixar lista velha enganando
        print("  todos os parlamentares casados com as APIs")


if __name__ == "__main__":
    main()
