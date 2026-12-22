# -*- coding: utf-8 -*-
"""
Emendômetro — rankings prontos ("Confira dados sobre emendas")
==============================================================
Gera, a partir da base oficial, os dados das páginas de rankings:

  site/data/rankings/cidades.json        -> cidades mais beneficiadas
  site/data/rankings/empresas.json       -> empresas favoritas
  site/data/rankings/linha_do_tempo.json -> progressão por ano

Reaproveita as regras do processar_dados.py (sinal dos cancelamentos, nome e
apelidos de autor, tipo de emenda, CNPJ -> município), para os números baterem
com o resto do site. Todo valor sai em duas versões: nominal e corrigido pelo
IPCA (série 433 do Banco Central), mês a mês, a preços do último IPCA publicado.

Uso:
  python gerar_rankings.py        # depois do processar_dados.py
"""

import json
import re
import sys
from pathlib import Path

import pandas as pd
import requests

import processar_dados as pdd  # constantes e regras do pipeline (guarda __main__)

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DIR_SAIDA = pdd.DIR_DADOS / "rankings"
CSV_POP = pdd.DADOS / "POP_TCU_2023_Municipios_POP2022_Malha2023.xls"
CACHE_IPCA = pdd.DIR_CACHE / "ipca_bcb_433.json"

REGIAO = {
    "AC": "Norte", "AP": "Norte", "AM": "Norte", "PA": "Norte", "RO": "Norte",
    "RR": "Norte", "TO": "Norte",
    "AL": "Nordeste", "BA": "Nordeste", "CE": "Nordeste", "MA": "Nordeste",
    "PB": "Nordeste", "PE": "Nordeste", "PI": "Nordeste", "RN": "Nordeste",
    "SE": "Nordeste",
    "DF": "Centro-Oeste", "GO": "Centro-Oeste", "MT": "Centro-Oeste",
    "MS": "Centro-Oeste",
    "ES": "Sudeste", "MG": "Sudeste", "RJ": "Sudeste", "SP": "Sudeste",
    "PR": "Sul", "RS": "Sul", "SC": "Sul",
}

# Dinheiro transferido ao próprio município: prefeitura e fundos municipais
# (saúde, assistência, educação...). Exclui empresas e entidades apenas
# sediadas na cidade — senão capitais e Brasília inflariam com sedes.
MODALIDADE_MUNICIPAL = re.compile(
    r"^(TRANSFERENCIAS A MUNICIPIOS|EXECUCAO ORCAMENTARIA DELEGADA A MUNICIPIOS)")

# Empresa = razão social com forma societária; exclui bancos operadores de
# repasse (Caixa, BB) e entidades sem fins lucrativos/públicas.
EMPRESA = re.compile(r"\b(?:LTDA|LIMITADA|S/?A|S\.A\.?|SOCIEDADE ANONIMA|EIRELI|ME|EPP)\b")
NAO_EMPRESA = re.compile(
    r"CAIXA ECONOMICA|BANCO DO BRASIL|ASSOCIACAO|INSTITUTO|FUNDACAO|IRMANDADE|"
    r"SANTA CASA|BENEFICENTE|MUNICIPIO|PREFEITURA|FUNDO MUNICIPAL|SECRETARIA")

TIPO_SERIE = {"parlamentar": "individual", "bancada": "bancada",
              "comissao": "comissao", "relator": "relator"}

MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out",
         "nov", "dez"]


def chave_nome(txt: str) -> str:
    """Chave de casamento de município: sem acento, maiúscula, só letras/dígitos."""
    return re.sub(r"[^A-Z0-9]", "", pdd.normalizar(str(txt)))


# Grafias que divergem entre TransfereGov/Receita e a tabela do IBGE/TCU.
# (chave da fonte, UF) -> chave do IBGE
GRAFIAS = {
    # preenchido a partir da lista "sem casamento com o IBGE" que o script imprime
    ("SANTAISABELDOPARA", "PA"): "SANTAIZABELDOPARA",
    ("ITAPAGE", "CE"): "ITAPAJE",
    ("ELDORADODOSCARAJAS", "PA"): "ELDORADODOCARAJAS",
    ("PRESIDENTEJUSCELINO", "RN"): "SERRACAIADA",      # renomeado
    ("MOJIMIRIM", "SP"): "MOGIMIRIM",
    ("FORTALEZADOTABOCAO", "TO"): "TABOCAO",           # renomeado
    ("SANTATERESINHA", "BA"): "SANTATEREZINHA",
    ("AUGUSTOSEVERO", "RN"): "CAMPOGRANDE",            # renomeado
    ("SAOLUISDOPARAITINGA", "SP"): "SAOLUIZDOPARAITINGA",
    ("AMPARODESAOFRANCISCO", "SE"): "AMPARODOSAOFRANCISCO",
    ("DONAEUSEBIA", "MG"): "DONAEUZEBIA",
    ("MUQUEMDESAOFRANCISCO", "BA"): "MUQUEMDOSAOFRANCISCO",
    ("SAOTHOMEDASLETRAS", "MG"): "SAOTOMEDASLETRAS",
    ("POXOREO", "MT"): "POXOREU",
    ("FLORINIA", "SP"): "FLORINEA",
    ("IGUARACI", "PE"): "IGUARACY",
    ("AMPARODASERRA", "MG"): "AMPARODOSERRA",
    ("BRASOPOLIS", "MG"): "BRAZOPOLIS",
    ("BARAODOMONTEALTO", "MG"): "BARAODEMONTEALTO",
    ("BALNEARIODEPICARRAS", "SC"): "BALNEARIOPICARRAS",
    ("ASSU", "RN"): "ACU",
    ("GRACCHOCARDOSO", "SE"): "GRACHOCARDOSO",
    ("SAOVALERIODANATIVIDADE", "TO"): "SAOVALERIO",
    ("COUTODEMAGALHAES", "TO"): "COUTOMAGALHAES",
}


# ------------------------------------------------------------------ IPCA
def carregar_ipca():
    """Índice IPCA mensal acumulado (BCB/SGS 433). Usa cache se a API falhar."""
    url = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.433/dados"
    try:
        r = requests.get(url, params={"formato": "json", "dataInicial": "01/01/2015"},
                         timeout=60)
        r.raise_for_status()
        serie = r.json()
        CACHE_IPCA.parent.mkdir(parents=True, exist_ok=True)
        CACHE_IPCA.write_text(json.dumps(serie), encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        if not CACHE_IPCA.exists():
            raise RuntimeError(f"IPCA indisponível e sem cache: {e}")
        print(f"  AVISO: API do BCB falhou ({e}); usando cache do IPCA.")
        serie = json.loads(CACHE_IPCA.read_text(encoding="utf-8"))

    indice, nivel = {}, 1.0
    for x in serie:
        dia, mes, ano = x["data"].split("/")
        nivel *= 1 + float(x["valor"]) / 100
        indice[int(ano) * 100 + int(mes)] = nivel
    ultimo = max(indice)
    base = indice[ultimo]
    fator = {k: base / v for k, v in indice.items()}
    rotulo = f"{MESES[ultimo % 100 - 1]}/{ultimo // 100}"
    print(f"  IPCA até {rotulo} ({len(indice)} meses)")
    return fator, ultimo, rotulo


# ------------------------------------------------------------------ população
def carregar_populacao():
    """(chave do nome, UF) -> {ibge, nome, pop} — Censo 2022 / TCU 2023."""
    pop = pd.read_excel(CSV_POP, header=1, dtype=str)
    pop.columns = ["uf", "cod_uf", "cod_mun", "nome", "pop"] + list(pop.columns[5:])
    pop = pop.dropna(subset=["cod_mun", "nome"])
    pop = pop[pop["uf"].str.len() == 2]
    out = {}
    for r in pop.itertuples():
        ibge = f"{int(r.cod_uf):02d}{int(r.cod_mun):05d}"
        # alguns valores trazem nota de rodapé grudada: "460434(1)"
        digitos = re.sub(r"\D", "", re.sub(r"\(\d+\)", "", str(r.pop)))
        n = int(digitos or 0)
        out[(chave_nome(r.nome), r.uf)] = {"ibge": ibge, "nome": str(r.nome).strip(),
                                           "pop": n}
    print(f"  {len(out):,} municípios com população (Censo 2022)")
    return out


# ------------------------------------------------------------------ base
def carregar_base(fator_ipca, ultimo_ipca):
    cols = ["Autor Emenda", "Data Emissão", "Espécie Empenho",
            "Valor Original do Empenho", "Código Favorecido", "Favorecido",
            "Modalidade de Aplicação", "Função", "Ação", "Órgão Superior"]
    print(f"Lendo {pdd.CSV_ENTRADA.name} ...")
    df = pd.read_csv(pdd.CSV_ENTRADA, usecols=cols, low_memory=False,
                     dtype={"Código Favorecido": str})
    print(f"  {len(df):,} empenhos")

    partes = df["Autor Emenda"].fillna("").str.split(r"\s*/\s*EMENDA\s*", regex=True)
    nome = partes.str[0].map(pdd.normalizar).str.split("(", regex=False).str[0].str.strip()
    slug_de = {n: pdd.slugify(n) for n in nome.unique()}
    df["slug"] = nome.map(slug_de).replace(pdd.AUTOR_ALIASES)
    tipo_de = {n: pdd.classificar_autor(n) for n in nome.unique()}
    df["tipo"] = nome.map(tipo_de)

    especie = df["Espécie Empenho"].fillna("").map(pdd.normalizar)
    sinal = especie.isin(pdd.ESPECIES_NEGATIVAS).map({True: -1, False: 1})
    df["positivo"] = sinal > 0
    df["valor"] = pd.to_numeric(df["Valor Original do Empenho"], errors="coerce").fillna(0) * sinal

    dt = pd.to_datetime(df["Data Emissão"], dayfirst=True, errors="coerce")
    df["ano"] = dt.dt.year
    am = dt.dt.year * 100 + dt.dt.month
    # depois do último IPCA publicado, o fator é 1 (já está a preços correntes)
    df["valor_r"] = df["valor"] * am.map(lambda k: fator_ipca.get(k, 1.0) if k == k else 1.0)
    df = df.dropna(subset=["ano"])
    df["ano"] = df["ano"].astype(int)

    # Sem autor identificado ("Informação do autor não disponível"/"Sem informação"):
    # - empenhos POSITIVOS ficam de fora, como nos perfis — incluem gasto que não é
    #   emenda de verdade (R$ 1,4 bi à Sicpa em manutenção da Receita, R$ 0,8 bi à
    #   Pluxee em TI);
    # - CANCELAMENTOS ficam: o Portal tira o autor ao anular, mas eles anulam
    #   emendas reais pagas àquela cidade/empresa — sem eles o saldo inflaria.
    #   (Não entram nas séries por tipo nem nos "top autores", por não terem autor.)
    sem = df["tipo"] == "sem_info"
    fora = sem & df["positivo"]
    excluido = {"empenhos": int(fora.sum()),
                "valor": round(float(df.loc[fora, "valor"].sum())),
                "cancelamentos_mantidos": round(float(-df.loc[sem & ~df["positivo"], "valor"].sum()))}
    print(f"  excluídos (positivos sem autor): {excluido['empenhos']:,} empenhos, "
          f"R$ {excluido['valor']:,.0f} | cancelamentos sem autor mantidos no saldo: "
          f"R$ {excluido['cancelamentos_mantidos']:,.0f}")
    df = df[~fora].copy()

    df["cnpj"] = (df["Código Favorecido"].fillna("").str.replace(r"\D", "", regex=True))
    df["fav_norm"] = df["Favorecido"].fillna("").map(pdd.normalizar)
    df["modalidade"] = df["Modalidade de Aplicação"].fillna("").map(pdd.normalizar)
    return df, dt.max(), excluido


def por_ano(grupo_ano: pd.Series, anos, real=False):
    return [round(float(grupo_ano.get(a, 0.0))) for a in anos]


def top_autores(sub: pd.DataFrame, n=5):
    s = (sub[sub["tipo"] != "sem_info"].groupby("slug")["valor"].sum()
         .sort_values(ascending=False))
    s = s[s > 0].head(n)
    return [[k, round(float(v))] for k, v in s.items()]


# ------------------------------------------------------------------ cidades
def ranking_cidades(df, anos, municipios, populacao):
    mun = df[df["modalidade"].str.match(MODALIDADE_MUNICIPAL)].copy()
    total_mun = mun["valor"].sum()
    loc = mun["cnpj"].str.zfill(14).map(municipios)
    mun["mun_uf"] = loc
    resolvido = mun["mun_uf"].notna()

    def ibge_de(t):
        nome, uf = t
        k = chave_nome(nome)
        k = GRAFIAS.get((k, uf), k)
        p = populacao.get((k, uf))
        return p["ibge"] if p else None

    chaves = {t: ibge_de(t) for t in mun.loc[resolvido, "mun_uf"].unique()}
    mun["ibge"] = mun["mun_uf"].map(lambda t: chaves.get(t) if isinstance(t, tuple) else None)
    ok = mun["ibge"].notna()

    sem_cidade = mun[~ok]
    falt = (sem_cidade[sem_cidade["mun_uf"].notna()].groupby("mun_uf")["valor"].sum()
            .sort_values(ascending=False).head(15))
    if len(falt):
        print("  municípios sem casamento com o IBGE (maiores valores):")
        for (n, uf), v in falt.items():
            print(f"    {n}/{uf}: R$ {v:,.0f}")

    por_ibge = {p["ibge"]: p for p in populacao.values()}
    cidades = []
    ok_df = mun[ok]
    ano_n = ok_df.groupby(["ibge", "ano"])["valor"].sum()
    ano_r = ok_df.groupby(["ibge", "ano"])["valor_r"].sum()
    tot = ok_df.groupby("ibge").agg(v=("valor", "sum"), vr=("valor_r", "sum"),
                                    e=("positivo", "sum"))
    n_parl = (ok_df[ok_df["tipo"] == "parlamentar"].groupby("ibge")["slug"].nunique())
    uf_de = {p["ibge"]: uf for (k, uf), p in populacao.items()}
    vazio = pd.Series(dtype=float)
    com_ano = set(ano_n.index.get_level_values(0))
    for ibge, linha in tot.iterrows():
        p = por_ibge[ibge]
        uf = uf_de[ibge]
        cidades.append({
            "i": ibge, "n": p["nome"], "uf": uf, "r": REGIAO.get(uf, ""),
            "p": p["pop"],
            "v": round(float(linha.v)), "vr": round(float(linha.vr)),
            "e": int(linha.e), "np": int(n_parl.get(ibge, 0)),
            "pa": por_ano(ano_n.loc[ibge] if ibge in com_ano else vazio, anos),
            "par": por_ano(ano_r.loc[ibge] if ibge in com_ano else vazio, anos),
        })
    # top autores por cidade
    tops = (ok_df[ok_df["tipo"] != "sem_info"].groupby(["ibge", "slug"])["valor"].sum())
    tops = tops[tops > 0].sort_values(ascending=False)
    top_de = {}
    for (ibge, slug), v in tops.items():
        lst = top_de.setdefault(ibge, [])
        if len(lst) < 5:
            lst.append([slug, round(float(v))])
    for c in cidades:
        c["top"] = top_de.get(c["i"], [])

    cidades.sort(key=lambda c: -c["v"])
    cob = {
        "valor_municipal": round(float(total_mun)),
        "valor_com_cidade": round(float(mun.loc[ok, "valor"].sum())),
        "pct": round(100 * float(mun.loc[ok, "valor"].sum()) / float(total_mun), 1),
    }
    print(f"  {len(cidades):,} cidades | {cob['pct']}% do valor transferido a "
          f"municípios identificado com cidade e população")
    return cidades, cob


# ------------------------------------------------------------------ empresas
def nome_ibge(mun_uf, populacao):
    """Nome oficial (com acento) do IBGE; a Receita grafa "Catalao", "Ilheus"."""
    if not mun_uf:
        return None
    nome, uf = mun_uf
    k = chave_nome(nome)
    p = populacao.get((GRAFIAS.get((k, uf), k), uf))
    return p["nome"] if p else nome


def ranking_empresas(df, anos, municipios, populacao):
    eh = (df["cnpj"].str.len() == 14) & df["fav_norm"].str.contains(EMPRESA) \
        & ~df["fav_norm"].str.contains(NAO_EMPRESA)
    emp = df[eh]
    tot = emp.groupby("cnpj").agg(v=("valor", "sum"), vr=("valor_r", "sum"),
                                  e=("positivo", "sum"), nome=("Favorecido", "first"))
    n_parl = emp[emp["tipo"] == "parlamentar"].groupby("cnpj")["slug"].nunique()
    tot["np"] = n_parl.reindex(tot.index).fillna(0).astype(int)
    tot = tot[tot["v"] > 0]
    escolhidos = set(tot.sort_values("v", ascending=False).head(1500).index) | \
        set(tot.sort_values("np", ascending=False).head(500).index)
    sel = emp[emp["cnpj"].isin(escolhidos)]
    ano_n = sel.groupby(["cnpj", "ano"])["valor"].sum()
    ano_r = sel.groupby(["cnpj", "ano"])["valor_r"].sum()
    orgao = (sel.groupby(["cnpj", "Órgão Superior"])["valor"].sum().reset_index()
             .sort_values("valor", ascending=False).drop_duplicates("cnpj")
             .set_index("cnpj")["Órgão Superior"])
    tops = sel[sel["tipo"] != "sem_info"].groupby(["cnpj", "slug"])["valor"].sum()
    tops = tops[tops > 0].sort_values(ascending=False)
    top_de = {}
    for (cnpj, slug), v in tops.items():
        lst = top_de.setdefault(cnpj, [])
        if len(lst) < 5:
            lst.append([slug, round(float(v))])

    out = []
    idx_n = set(ano_n.index.get_level_values(0))
    for cnpj in escolhidos:
        t = tot.loc[cnpj]
        mun_uf = municipios.get(cnpj)
        uf = mun_uf[1] if mun_uf else None
        out.append({
            "c": cnpj, "n": pdd.titulo_simples(str(t["nome"])),
            "m": nome_ibge(mun_uf, populacao), "uf": uf, "r": REGIAO.get(uf or "", ""),
            "v": round(float(t.v)), "vr": round(float(t.vr)), "e": int(t.e),
            "np": int(t.np),
            "o": pdd.titulo_simples(str(orgao.get(cnpj, ""))),
            "pa": por_ano(ano_n.loc[cnpj] if cnpj in idx_n else pd.Series(dtype=float), anos),
            "par": por_ano(ano_r.loc[cnpj] if cnpj in idx_n else pd.Series(dtype=float), anos),
            "top": top_de.get(cnpj, []),
        })
    out.sort(key=lambda x: -x["v"])
    print(f"  {len(tot):,} empresas com valor líquido positivo; "
          f"{len(out):,} no ranking publicado")
    return out


# ------------------------------------------------------------------ linha do tempo
def linha_do_tempo(df, anos):
    # só emendas com autor (as séries empilham por tipo; cancelamento sem autor
    # não tem tipo). Os totais anuais, portanto, não descontam esses cancelamentos.
    df = df[df["tipo"] != "sem_info"]

    def serie(sub):
        n = sub.groupby("ano")["valor"].sum()
        r = sub.groupby("ano")["valor_r"].sum()
        return {"n": por_ano(n, anos), "r": por_ano(r, anos)}

    tipos = {TIPO_SERIE[t]: serie(df[df["tipo"] == t]) for t in TIPO_SERIE}
    funcoes = []
    for f, g in df.groupby(df["Função"].fillna("Sem função")):
        s = serie(g)
        funcoes.append({"nome": pdd.titulo_simples(str(f)), **s,
                        "total": sum(s["n"])})
    funcoes.sort(key=lambda x: -x["total"])
    pix = serie(df[df["Ação"].fillna("").map(pdd.normalizar)
                   .str.contains("TRANSFERENCIAS ESPECIAIS")])
    return {"tipos": tipos, "total": serie(df),
            "funcoes": [f for f in funcoes if f["total"] > 0][:14], "pix": pix}


def main():
    print("Rankings do Emendômetro")
    fator, ultimo, rotulo_ipca = carregar_ipca()
    populacao = carregar_populacao()
    print("Carregando CNPJ -> município ...")
    municipios = pdd.carregar_proponentes()
    df, data_max, excluido = carregar_base(fator, ultimo)
    anos = list(range(2015, int(df["ano"].max()) + 1))

    meta = {
        "atualizado_em": pd.Timestamp.now().strftime("%Y-%m-%d"),
        "dados_ate": data_max.strftime("%d/%m/%Y"),
        "sem_autor_excluido": excluido,
        "anos": anos,
        "ipca_base": rotulo_ipca,
        "ipca_nota": (f"Valores corrigidos pelo IPCA (IBGE, via Banco Central) mês a mês, "
                      f"a preços de {rotulo_ipca}."),
    }
    DIR_SAIDA.mkdir(parents=True, exist_ok=True)

    print("Cidades ...")
    cidades, cob = ranking_cidades(df, anos, municipios, populacao)
    (DIR_SAIDA / "cidades.json").write_text(json.dumps(
        {**meta, "cobertura": cob, "cidades": cidades}, ensure_ascii=False,
        separators=(",", ":")), encoding="utf-8")

    print("Empresas ...")
    empresas = ranking_empresas(df, anos, municipios, populacao)
    (DIR_SAIDA / "empresas.json").write_text(json.dumps(
        {**meta, "empresas": empresas}, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8")

    print("Linha do tempo ...")
    lt = linha_do_tempo(df, anos)
    (DIR_SAIDA / "linha_do_tempo.json").write_text(json.dumps(
        {**meta, **lt}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    for f in sorted(DIR_SAIDA.glob("*.json")):
        print(f"  {f.name}: {f.stat().st_size / 1024:,.0f} KB")


if __name__ == "__main__":
    main()
