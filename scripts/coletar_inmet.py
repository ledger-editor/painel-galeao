#!/usr/bin/env python3
"""Alertas INMET que cobrem a região do Rio -> data/alertas_inmet_rj.json"""
import json, os, urllib.request
from datetime import datetime, timezone
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) painel-galeao/1.0"}
# caixa da região metropolitana do Rio + entorno
LAT0, LAT1, LON0, LON1 = -23.4, -22.3, -44.2, -42.4
def cobre(poligono):
    try:
        geo = json.loads(poligono)
        coords = geo["coordinates"][0]
        return any(LAT0 <= c[1] <= LAT1 and LON0 <= c[0] <= LON1 for c in coords)
    except Exception:
        return False
req = urllib.request.Request("https://apiprevmet3.inmet.gov.br/avisos/ativos", headers=UA)
with urllib.request.urlopen(req, timeout=40) as r:
    dados = json.loads(r.read().decode("utf-8", "replace"))
alertas = []
for grupo in dados.values():
    if not isinstance(grupo, list): continue
    for a in grupo:
        if cobre(a.get("poligono", "")):
            alertas.append({k: a.get(k) for k in
                ("id", "descricao", "severidade", "data_inicio", "hora_inicio",
                 "data_fim", "hora_fim", "riscos", "instrucoes", "poligono")})
os.makedirs("data", exist_ok=True)
json.dump({"atualizado": datetime.now(timezone.utc).isoformat(), "alertas": alertas},
          open("data/alertas_inmet_rj.json", "w"), ensure_ascii=False)
print(len(alertas), "alertas cobrindo a região do Rio")
