#!/usr/bin/env python3
"""Focos de calor NASA FIRMS (VIIRS) no raio do Rio -> data/focos_calor_rj.json
Chave gratuita no segredo FIRMS_KEY (nunca no código)."""
import csv, io, json, os, urllib.request
from datetime import datetime, timezone
chave = os.environ.get("FIRMS_KEY", "")
if not chave:
    print("sem FIRMS_KEY, pulando"); raise SystemExit(0)
# caixa ~100 NM do Galeão: oeste,sul,leste,norte
url = (f"https://firms.modaps.eosdis.nasa.gov/api/area/csv/{chave}/"
       "VIIRS_SNPP_NRT/-45.0,-24.5,-41.5,-21.1/2")
req = urllib.request.Request(url, headers={"User-Agent": "painel-galeao/1.0"})
with urllib.request.urlopen(req, timeout=60) as r:
    texto = r.read().decode("utf-8", "replace")
focos = []
for row in csv.DictReader(io.StringIO(texto)):
    if (row.get("confidence") or "").lower() == "low": continue
    try:
        focos.append({"lat": float(row["latitude"]), "lon": float(row["longitude"]),
                      "frp": float(row.get("frp") or 0), "data": row.get("acq_date"),
                      "hora": row.get("acq_time"), "confianca": row.get("confidence")})
    except (KeyError, ValueError): pass
os.makedirs("data", exist_ok=True)
json.dump({"atualizado": datetime.now(timezone.utc).isoformat(), "focos": focos},
          open("data/focos_calor_rj.json", "w"), ensure_ascii=False)
print(len(focos), "focos de calor")
