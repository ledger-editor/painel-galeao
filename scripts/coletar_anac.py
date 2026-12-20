#!/usr/bin/env python3
"""ANAC: índice RAB por matrícula + pontualidade VRA (SBGL/SBRJ)."""
import csv, io, json, os, re, urllib.request
from collections import defaultdict
from datetime import datetime, timezone
UA = {"User-Agent": "painel-galeao/1.0 (uso pessoal)"}
def baixar(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180) as r:
        return r.read().decode("utf-8-sig", "replace")
# --- RAB ---
texto = baixar("https://sistemas.anac.gov.br/dadosabertos/Aeronaves/RAB/dados_aeronaves.csv")
linhas = texto.splitlines()
atualizado_rab = linhas[0].strip()
indice = {}
for row in csv.DictReader(io.StringIO("\n".join(linhas[1:])), delimiter=";"):
    marca = (row.get("MARCAS") or "").strip().upper()
    if not marca or row.get("DT_CANC"): continue
    def nome_operador():
        try:
            ops = json.loads(row.get("OPERADORES") or "[]")
            n = ops[0].get("NOME", "") if ops else ""
            return "" if n == "Indisponível" else n.title()
        except Exception: return ""
    indice[marca] = [row.get("NM_FABRICANTE", "").title(), row.get("DS_MODELO", ""),
                     row.get("CD_TIPO_ICAO", ""), row.get("NR_ANO_FABRICACAO", ""),
                     nome_operador(), row.get("DS_CATEGORIA_HOMOLOGACAO", "").title(),
                     row.get("TP_OPERACAO", "").title()]
os.makedirs("data", exist_ok=True)
json.dump({"atualizado": atualizado_rab, "aeronaves": indice},
          open("data/rab_index.json", "w"), ensure_ascii=False, separators=(",", ":"))
print("RAB:", len(indice), "aeronaves")
# --- VRA: mês fechado mais recente ---
base = ("https://sistemas.anac.gov.br/dadosabertos/Voos%20e%20opera%C3%A7%C3%B5es%20a%C3%A9reas/"
        "Voo%20Regular%20Ativo%20(VRA)")
meses = ["01%20-%20Janeiro","02%20-%20Fevereiro","03%20-%20Mar%C3%A7o","04%20-%20Abril",
         "05%20-%20Maio","06%20-%20Junho","07%20-%20Julho","08%20-%20Agosto",
         "09%20-%20Setembro","10%20-%20Outubro","11%20-%20Novembro","12%20-%20Dezembro"]
ano = datetime.now(timezone.utc).year
vra = None
for a in (ano, ano - 1):
    for i in range(11, -1, -1):
        try:
            html = baixar(f"{base}/{a}/{meses[i]}/")
        except Exception: continue
        m = re.search(r'href="(VRA_\d+\.csv)"', html)
        if m:
            vra = (a, i + 1, f"{base}/{a}/{meses[i]}/{m.group(1)}"); break
    if vra: break
if not vra: raise SystemExit("VRA não encontrado")
a, mes, url = vra
texto = baixar(url); linhas = texto.splitlines()
stats = defaultdict(lambda: {"voos": 0, "cancelados": 0, "atraso30": 0})
def dt(s):
    s = (s or "").strip()
    if not s: return None
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M"):
        try: return datetime.strptime(s, fmt)
        except ValueError: pass
    return None
for row in csv.DictReader(io.StringIO("\n".join(linhas[1:])), delimiter=";"):
    orig = (row.get("ICAO Aeródromo Origem") or "").strip()
    dest = (row.get("ICAO Aeródromo Destino") or "").strip()
    if orig not in ("SBGL", "SBRJ") and dest not in ("SBGL", "SBRJ"): continue
    aero = orig if orig in ("SBGL", "SBRJ") else dest
    cia = (row.get("ICAO Empresa Aérea") or "").strip()
    s = stats[(aero, cia)]; s["voos"] += 1
    if (row.get("Situação Voo") or "").strip().upper() == "CANCELADO":
        s["cancelados"] += 1; continue
    prev, real = dt(row.get("Partida Prevista")), dt(row.get("Partida Real"))
    if prev and real and (real - prev).total_seconds() > 1800: s["atraso30"] += 1
saida = [{"aeroporto": k[0], "companhia": k[1], **v} for k, v in
         sorted(stats.items(), key=lambda kv: -kv[1]["voos"]) if v["voos"] >= 20]
json.dump({"atualizado": datetime.now(timezone.utc).isoformat(), "ano": a, "mes": mes,
           "linhas": saida}, open("data/vra_rio.json", "w"), ensure_ascii=False)
print("VRA", a, mes, ":", len(saida), "linhas aeroporto/companhia")
