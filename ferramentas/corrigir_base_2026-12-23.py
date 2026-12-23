# -*- coding: utf-8 -*-
"""Correção pontual da base depois do rebuild de 22-23/12/2026.

1. Uma linha por Id Empenho (a mais recente), como o downloader passou a fazer.
2. Devolve à base os empenhos COM AUTOR que estavam na base anterior (v34) e
   sumiram de todos os arquivos diários porque o Portal perdeu a data de
   emissão deles (ex.: 135098000012022NE000031, Campina Grande, que no Portal
   aparece com data "sem informação"). Vão marcados na coluna
   'Nota Emendômetro'.
"""
import os, sys
import pandas as pd
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from baixar_despesas_diarias import dedup_por_id

D = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_dados_brutos")
BASE = os.path.join(D, "emendas_oficial_2015_2026.csv")
V34 = os.path.join(D, "emendas_oficial_2015_2026_v34_2026-12-22.csv")
NOTA = ("Mantido da versão anterior do Emendômetro: em dez/2026 o Portal perdeu a "
        "data de emissão deste empenho e ele saiu dos arquivos diários de despesas")

novo = pd.read_csv(BASE, dtype=str, low_memory=False)
v34 = pd.read_csv(V34, dtype=str, low_memory=False)
n0 = len(novo)

novo, n_dup = dedup_por_id(novo)
print(f"base do rebuild: {n0:,} linhas; cópias removidas: {n_dup:,}")

ids_novo = set(novo["Id Empenho"].dropna())
sumiram = v34[~v34["Id Empenho"].isin(ids_novo)]
sem_autor = sumiram["Autor Emenda"].fillna("").str.contains(
    "não disponível|SEM INFORMA|^$", case=False, regex=True)
volta = sumiram[~sem_autor].copy()
volta, _ = dedup_por_id(volta)
volta = volta[[c for c in novo.columns if c in volta.columns]]
volta["Nota Emendômetro"] = NOTA
print(f"sumiram do Portal: {len(sumiram):,} (sem autor, ficam fora: {sem_autor.sum():,}); "
      f"voltam: {len(volta):,}, R$ {pd.to_numeric(volta['Valor do Empenho Convertido pra R$']).sum()/1e6:,.1f} mi")

if "Nota Emendômetro" not in novo.columns:
    novo["Nota Emendômetro"] = ""
final = pd.concat([novo, volta], ignore_index=True, sort=False)
assert final["Id Empenho"].dropna().is_unique
v = pd.to_numeric(final["Valor do Empenho Convertido pra R$"], errors="coerce").sum()
print(f"base final: {len(final):,} linhas, R$ {v/1e9:,.3f} bi (todas as espécies, bruto da fonte)")
tmp = BASE + ".novo"
final.to_csv(tmp, index=False)
os.replace(tmp, BASE)
volta.to_csv(os.path.join(D, "empenhos_reincluidos_sem_data_no_portal.csv"), index=False)
print("gravado:", BASE)
