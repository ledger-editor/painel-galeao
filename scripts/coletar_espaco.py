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
# --- espaço aéreo OpenAIP (export público diário, sem chave) ---
try:
    dados = json.loads(get("https://storage.openaip.net/openaip-system-exports/br_asp.geojson"))
    def dentro(geo):
        def pontos(c):
            if isinstance(c[0], (int, float)): yield c
            else:
                for x in c: yield from pontos(x)
        return any(-45.0 <= p[0] <= -41.5 and -24.5 <= p[1] <= -21.1
                   for p in pontos(geo.get("coordinates", [])))
    features = []
    for f in dados.get("features", []):
        if not dentro(f.get("geometry") or {}): continue
        p = f.get("properties", {})
        features.append({"type": "Feature", "geometry": f["geometry"], "properties": {
            "nome": p.get("name"), "tipo": p.get("type"), "classe": p.get("icaoClass"),
            "teto": (p.get("upperLimit") or {}).get("value"),
            "piso": (p.get("lowerLimit") or {}).get("value")}})
    json.dump({"type": "FeatureCollection",
               "atualizado": datetime.now(timezone.utc).isoformat(), "features": features},
              open("data/espaco_aereo_rj.geojson", "w"), ensure_ascii=False)
    print(len(features), "espaços aéreos no raio do Rio")
except Exception as e:
    print("OpenAIP export falhou (mantém anterior):", e)
