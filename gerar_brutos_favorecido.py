# -*- coding: utf-8 -*-
"""
Gera o recorte bruto da base POR FAVORECIDO, para download no site.

Por que sharded e não um arquivo por favorecido: são ~57 mil favorecidos com
CNPJ. Um arquivo por favorecido estouraria o limite de 20 mil arquivos do
Cloudflare Pages. Então agrupamos por prefixo de CNPJ (3 primeiros dígitos),
como já é feito com as empresas: cada arquivo `brutos_favorecido/{prefixo}.json.gz`
é um dicionário {cnpj: csv_bruto}. No clique de download, o site baixa só a
fatia do prefixo, descomprime e recorta o CNPJ pedido — sem 57 mil arquivos.

O conteúdo é CRU, exatamente como veio do Portal (todas as colunas), igual ao
bruto por autor. Nada de limpeza aqui: é o material de conferência/apuração.
"""
import gzip
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = Path(__file__).parent
# Mesma resolução do processar_dados.py: as bases grandes ficam em
# Downloads/_dados_brutos (ou onde EMENDOMETRO_DADOS apontar).
_cand = BASE.parent.parent / "_dados_brutos"
DADOS = Path(os.environ.get("EMENDOMETRO_DADOS") or (_cand if _cand.is_dir() else BASE.parent))
CSV = DADOS / "emendas_oficial_2015_2026.csv"
DEST = BASE / "site" / "data" / "brutos_favorecido"


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    print(f"Lendo {CSV.name} ...", flush=True)
    df = pd.read_csv(CSV, dtype=str, low_memory=False, keep_default_na=False)
    colunas = list(df.columns)
    print(f"  {len(df):,} linhas, {len(colunas)} colunas", flush=True)

    # chave = Código Favorecido com 14 dígitos (só CNPJ/CPF numérico; CPFs
    # mascarados de pessoa física — "***.882.081-**" — ficam de fora, como no
    # resto do site, que só dá perfil a favorecido com CNPJ).
    cod = df["Código Favorecido"].astype(str).str.strip().str.zfill(14)
    valido = cod.str.fullmatch(r"\d{14}")
    df = df.loc[valido].copy()
    df["_key"] = cod[valido]
    df["_pref"] = df["_key"].str[:3]
    print(f"  {df['_key'].nunique():,} favorecidos com CNPJ", flush=True)

    total_arq = 0
    for pref, gpref in df.groupby("_pref"):
        mapa = {}
        for cnpj, g in gpref.groupby("_key"):
            # utf-8-sig no cliente (BOM adicionado lá); aqui vai o texto puro
            mapa[cnpj] = g[colunas].to_csv(index=False)
        destino = DEST / f"{pref}.json.gz"
        with gzip.open(destino, "wt", encoding="utf-8") as fh:
            json.dump(mapa, fh, ensure_ascii=False, separators=(",", ":"))
        total_arq += 1
        if total_arq % 100 == 0:
            print(f"  {total_arq} fatias escritas...", flush=True)

    tam = sum(f.stat().st_size for f in DEST.glob("*.json.gz"))
    print(f"PRONTO: {total_arq} fatias, {tam/1e6:.1f} MB em {DEST}", flush=True)


if __name__ == "__main__":
    main()
