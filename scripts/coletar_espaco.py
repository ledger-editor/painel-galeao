#!/usr/bin/env python3
"""Espaço aéreo OpenAIP (TMA/CTR/restritas) + frequências OurAirports -> data/
Chave no segredo OPENAIP_KEY. Sem chave, coleta só frequências."""
import csv, io, json, os, urllib.request
from datetime import datetime, timezone
UA = {"User-Agent": "painel-galeao/1.0 (uso pessoal)"}
def get(url, headers=None):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8", "replace")
os.makedirs("data", exist_ok=True)
# --- frequências (OurAirports, domínio público) ---
alvos = {"SBGL", "SBRJ", "SBJR", "SBSC", "SBAF", "SBCB", "SBMI"}
freq = {}
try:
    texto = get("https://davidmegginson.github.io/ourairports-data/airport-frequencies.csv")
    for row in csv.DictReader(io.StringIO(texto)):
        if row.get("airport_ident") in alvos:
            freq.setdefault(row["airport_ident"], []).append(
                {"tipo": row.get("type"), "descricao": row.get("description"),
                 "mhz": row.get("frequency_mhz")})
except Exception as e:
    print("OurAirports falhou:", e)
json.dump({"atualizado": datetime.now(timezone.utc).isoformat(), "frequencias": freq},
          open("data/frequencias_rj.json", "w"), ensure_ascii=False)
print("frequências:", {k: len(v) for k, v in freq.items()})
# --- espaço aéreo OpenAIP ---
chave = os.environ.get("OPENAIP_KEY", "")
if not chave:
    print("sem OPENAIP_KEY, pulando espaço aéreo"); raise SystemExit(0)
# bbox ao redor do Galeão (lon/lat), raio ~100 NM
url = ("https://api.core.openaip.net/api/airspaces?bbox=-45.0,-24.5,-41.5,-21.1"
       "&limit=500")
dados = json.loads(get(url, {"x-openaip-api-key": chave}))
itens = dados.get("items", dados if isinstance(dados, list) else [])
features = []
for a in itens:
    geo = a.get("geometry")
    if not geo: continue
    features.append({"type": "Feature", "geometry": geo, "properties": {
        "nome": a.get("name"), "tipo": a.get("type"), "classe": a.get("icaoClass"),
        "teto": (a.get("upperLimit") or {}).get("value"),
        "teto_unidade": (a.get("upperLimit") or {}).get("unit"),
        "piso": (a.get("lowerLimit") or {}).get("value"),
        "piso_unidade": (a.get("lowerLimit") or {}).get("unit")}})
json.dump({"type": "FeatureCollection", "atualizado": datetime.now(timezone.utc).isoformat(),
           "features": features}, open("data/espaco_aereo_rj.geojson", "w"), ensure_ascii=False)
print(len(features), "espaços aéreos")
