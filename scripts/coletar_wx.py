#!/usr/bin/env python3
"""METAR oficial (NOAA AWC) dos aeródromos do Rio -> data/wx_rj.json"""
import json, os, urllib.request
from datetime import datetime, timezone
UA = {"User-Agent": "painel-galeao/1.0 (uso pessoal; github.com/ledger-editor/painel-galeao)"}
def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        return json.loads(r.read().decode("utf-8", "replace"))
metars = get("https://aviationweather.gov/api/data/metar?ids=SBGL,SBRJ,SBJR,SBSC,SBAF&format=json")
try:
    sigmets = get("https://aviationweather.gov/api/data/sigmet?format=json")
    sigmets = [s for s in sigmets if s.get("firId") in ("SBCW", "SBRE") or "SBCW" in str(s.get("rawSigmet", ""))]
except Exception as e:
    print("sigmet falhou:", e); sigmets = []
os.makedirs("data", exist_ok=True)
json.dump({"atualizado": datetime.now(timezone.utc).isoformat(), "metars": metars, "sigmets": sigmets},
          open("data/wx_rj.json", "w"), ensure_ascii=False)
print(len(metars), "METARs,", len(sigmets), "SIGMETs")
