#!/usr/bin/env python3
"""Snapshot de avioes ao redor do Galeao para data/avioes.json.

As fontes ADS-B gratuitas nao enviam CORS, entao o navegador nem sempre
consegue le-las direto; este coletor roda no GitHub Actions a cada
10 minutos como reserva. So biblioteca padrao.
"""
import json, os, urllib.request
from datetime import datetime, timezone

SAIDA = os.path.join(os.path.dirname(__file__), "..", "data", "avioes.json")
FONTES = [
    "https://api.airplanes.live/v2/point/-22.81/-43.25/100",
    "https://api.adsb.lol/v2/lat/-22.81/lon/-43.25/dist/100",
    "https://opendata.adsb.fi/api/v3/lat/-22.81/lon/-43.25/dist/100",
]

for url in FONTES:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "painel-galeao/1.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            dados = json.loads(r.read())
        lista = dados.get("ac") or dados.get("aircraft") or []
        if lista:
            with open(SAIDA, "w") as f:
                json.dump({"atualizado": datetime.now(timezone.utc).isoformat(),
                           "fonte": url.split("/")[2], "avioes": lista}, f)
            print(len(lista), "avioes de", url)
            break
    except Exception as e:
        print("fonte falhou:", url, e)
else:
    print("Nenhuma fonte respondeu; snapshot mantido.")
