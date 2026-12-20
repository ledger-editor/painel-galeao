#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Painel Galeão — aviões (ADS-B), navios (AIS) e meteorologia (Windy + METAR).
Roda 100% no seu computador, só com a biblioteca padrão do Python.
Uso:  python painel.py   (abre http://localhost:8765 no navegador)
"""
import base64
import hashlib
import json
import math
import os
import socket
import sqlite3
import ssl
import struct
import sys
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE, "historico.db")
CONFIG_PATH = os.path.join(BASE, "config.json")

CONFIG = {
    "porta": 8765,
    "casa_lat": -22.833,      # Coelho, São Gonçalo (ajuste no config.json)
    "casa_lon": -42.998,
    "centro_lat": -22.81,     # Galeão
    "centro_lon": -43.25,
    "raio_nm": 100,           # raio de busca de aviões (milhas náuticas)
    "ais_key": "",            # chave gratuita do aisstream.io (opcional)
    "rede_local": True,       # True = celular na mesma Wi-Fi acessa o painel
    "historico_dias": 30,
}
if os.path.exists(CONFIG_PATH):
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            CONFIG.update(json.load(f))
    except Exception as e:
        print("Aviso: config.json inválido:", e)

UA = {"User-Agent": "PainelGaleao/1.0 (uso pessoal)"}
LOCK = threading.Lock()

# ---------------------------------------------------------------- banco ----
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS posicoes(
            ts INTEGER, hex TEXT, voo TEXT, matricula TEXT, tipo TEXT,
            lat REAL, lon REAL, alt_ft REAL, vel_kt REAL, rumo REAL)""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_pos_hex_ts ON posicoes(hex, ts)")
        c.execute("""CREATE TABLE IF NOT EXISTS navios_pos(
            ts INTEGER, mmsi TEXT, nome TEXT, lat REAL, lon REAL,
            vel_kt REAL, rumo REAL)""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_nav_mmsi_ts ON navios_pos(mmsi, ts)")
        limite = int(time.time()) - CONFIG["historico_dias"] * 86400
        c.execute("DELETE FROM posicoes WHERE ts < ?", (limite,))
        c.execute("DELETE FROM navios_pos WHERE ts < ?", (limite,))

_ultimo_registro = {}
def registrar_posicao(ac):
    """Grava no histórico no máximo 1 ponto a cada 20 s por aeronave."""
    agora = int(time.time())
    if agora - _ultimo_registro.get(ac["hex"], 0) < 20:
        return
    _ultimo_registro[ac["hex"]] = agora
    alt = ac.get("alt_baro")
    with db() as c:
        c.execute("INSERT INTO posicoes VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (agora, ac["hex"], (ac.get("flight") or "").strip(),
                   ac.get("r"), ac.get("t"), ac.get("lat"), ac.get("lon"),
                   alt if isinstance(alt, (int, float)) else None,
                   ac.get("gs"), ac.get("track")))

# ------------------------------------------------------------- utilidades --
def fetch_json(url, timeout=12):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))

def distancia_km(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = (0.5 - math.cos((lat2 - lat1) * p) / 2 +
         math.cos(lat1 * p) * math.cos(lat2 * p) *
         (1 - math.cos((lon2 - lon1) * p)) / 2)
    return 12742 * math.asin(math.sqrt(a))

# ---------------------------------------------------------------- aviões ---
_cache_avioes = {"ts": 0, "dados": []}
_cache_lol = {"ts": 0, "dados": []}

def buscar_avioes():
    agora = time.time()
    with LOCK:
        if agora - _cache_avioes["ts"] < 8 and _cache_avioes["dados"]:
            return _cache_avioes["dados"]
    lat, lon, raio = CONFIG["centro_lat"], CONFIG["centro_lon"], CONFIG["raio_nm"]
    por_hex = {}
    erros = []
    # Fonte principal: adsb.fi (grátis, sem chave, 1 req/s no máximo)
    try:
        d = fetch_json(f"https://opendata.adsb.fi/api/v3/lat/{lat}/lon/{lon}/dist/{raio}")
        for ac in d.get("ac", []):
            if ac.get("lat") is not None:
                ac["fonte"] = "adsb.fi"
                por_hex[ac["hex"]] = ac
    except Exception as e:
        erros.append(f"adsb.fi: {e}")
    # Fonte complementar: adsb.lol (limite diário menor -> só a cada 3 min)
    if agora - _cache_lol["ts"] > 180:
        try:
            d = fetch_json(f"https://api.adsb.lol/v2/lat/{lat}/lon/{lon}/dist/{raio}")
            _cache_lol.update(ts=agora, dados=d.get("ac", []))
        except Exception as e:
            erros.append(f"adsb.lol: {e}")
            _cache_lol["ts"] = agora
    for ac in _cache_lol["dados"]:
        if ac.get("lat") is not None and ac["hex"] not in por_hex:
            ac = dict(ac); ac["fonte"] = "adsb.lol"
            por_hex[ac["hex"]] = ac
    lista = list(por_hex.values())
    for ac in lista:
        ac["dist_casa_km"] = round(distancia_km(
            CONFIG["casa_lat"], CONFIG["casa_lon"], ac["lat"], ac["lon"]), 1)
        ac["flight"] = (ac.get("flight") or "").strip()
        registrar_posicao(ac)
    lista.sort(key=lambda a: a["dist_casa_km"])
    with LOCK:
        _cache_avioes.update(ts=agora, dados=lista)
    if erros:
        print("Aviso aviões:", "; ".join(erros))
    return lista

_cache_rota = {}
def buscar_rota(callsign):
    callsign = callsign.strip().upper()
    if callsign in _cache_rota:
        return _cache_rota[callsign]
    resultado = None
    try:
        d = fetch_json("https://api.adsbdb.com/v0/callsign/" +
                       urllib.parse.quote(callsign), timeout=8)
        r = (d.get("response") or {}).get("flightroute")
        if r:
            resultado = {
                "origem": (r.get("origin") or {}).get("iata_code"),
                "origem_nome": (r.get("origin") or {}).get("municipality"),
                "destino": (r.get("destination") or {}).get("iata_code"),
                "destino_nome": (r.get("destination") or {}).get("municipality"),
                "companhia": (r.get("airline") or {}).get("name"),
            }
    except Exception:
        pass
    _cache_rota[callsign] = resultado
    return resultado

# ---------------------------------------------------------------- METAR ----
_cache_metar = {"ts": 0, "dados": []}
def buscar_metar():
    agora = time.time()
    if agora - _cache_metar["ts"] < 300 and _cache_metar["dados"]:
        return _cache_metar["dados"]
    try:
        d = fetch_json("https://aviationweather.gov/api/data/metar"
                       "?ids=SBGL,SBRJ&format=json")
        _cache_metar.update(ts=agora, dados=d if isinstance(d, list) else [])
    except Exception as e:
        print("Aviso METAR:", e)
    return _cache_metar["dados"]

# ------------------------------------------------- tempo traduzido ---------
# Lê os modelos (ECMWF, GFS, ICON via Open-Meteo, grátis) e traduz os números
# avançados (mm, CAPE, rajada, pressão, ponto de orvalho) para português claro.
_cache_tempo = {"ts": 0, "dados": None}

def _serie(h, nome, modelo):
    return h.get(f"{nome}_{modelo}") or h.get(nome) or []

def _soma(valores):
    return round(sum(v for v in valores if isinstance(v, (int, float))), 1)

def _maximo(valores):
    v = [x for x in valores if isinstance(x, (int, float))]
    return max(v) if v else None

def _classe_chuva(mm):
    if mm < 1: return "quase nada de chuva"
    if mm < 5: return "chuva fraca, daquelas que molham devagar"
    if mm < 15: return "chuva moderada: guarda-chuva resolve, rua molhada"
    if mm < 30: return "chuva forte: transtorno em ponto baixo e trânsito lento"
    return "muita chuva: risco real de alagamento"

def _classe_vento(rajada):
    if rajada is None: return "vento sem dado"
    if rajada < 25: return "vento fraco, nem balança direito"
    if rajada < 40: return "vento moderado, balança árvore e placa"
    if rajada < 60: return "vento forte, cuidado com objeto solto e moto"
    return "vento muito forte, rajada de derrubar galho"

def buscar_tempo():
    agora = time.time()
    if agora - _cache_tempo["ts"] < 1800 and _cache_tempo["dados"]:
        return _cache_tempo["dados"]
    lat, lon = CONFIG["casa_lat"], CONFIG["casa_lon"]
    hourly = ("temperature_2m,apparent_temperature,relative_humidity_2m,"
              "dew_point_2m,precipitation,precipitation_probability,"
              "weather_code,cloud_cover,pressure_msl,wind_speed_10m,"
              "wind_gusts_10m,wind_direction_10m,cape,visibility,uv_index")
    daily = ("temperature_2m_max,temperature_2m_min,precipitation_sum,"
             "precipitation_probability_max,wind_gusts_10m_max,uv_index_max,"
             "sunrise,sunset")
    modelos = ["ecmwf_ifs025", "gfs_seamless", "icon_seamless"]
    url = ("https://api.open-meteo.com/v1/forecast"
           f"?latitude={lat}&longitude={lon}&hourly={hourly}&daily={daily}"
           f"&models={','.join(modelos)}&timezone=America%2FSao_Paulo"
           "&forecast_days=7&past_hours=6")
    try:
        d = fetch_json(url, timeout=20)
    except Exception as e:
        print("Aviso tempo:", e)
        return _cache_tempo["dados"] or {"erro": str(e), "frases": [], "dias": []}
    h, dia = d.get("hourly", {}), d.get("daily", {})
    tempos = h.get("time", [])
    # índice da hora atual
    agora_local = time.strftime("%Y-%m-%dT%H:00")
    i0 = next((i for i, t in enumerate(tempos) if t >= agora_local), 0)
    janela = slice(i0, i0 + 24)
    nomes = {"ecmwf_ifs025": "ECMWF", "gfs_seamless": "GFS", "icon_seamless": "ICON"}
    chuva_modelos = {}
    for m in modelos:
        s = _serie(h, "precipitation", m)
        if s:
            chuva_modelos[nomes[m]] = _soma(s[janela])
    principal = "ecmwf_ifs025" if _serie(h, "precipitation", "ecmwf_ifs025") else modelos[0]
    chuva = _serie(h, "precipitation", principal)[janela]
    prob = _serie(h, "precipitation_probability", principal)[janela]
    sensacao = _serie(h, "apparent_temperature", principal)[janela]
    temp = _serie(h, "temperature_2m", principal)[janela]
    orvalho = _serie(h, "dew_point_2m", principal)[janela]
    rajada = _serie(h, "wind_gusts_10m", principal)[janela]
    cape = _serie(h, "cape", principal)[janela]
    pressao = _serie(h, "pressure_msl", principal)
    total_chuva = _soma(chuva)
    pico = _maximo(chuva) or 0
    hora_pico = tempos[i0 + chuva.index(pico)][11:16] if chuva and pico > 0 else None
    prob_max = _maximo(prob)
    frases = []
    frases.append(f"Nas próximas 24 h em São Gonçalo: {_classe_chuva(total_chuva)} "
                  f"({total_chuva} mm no modelo ECMWF"
                  + (f", pico de {pico} mm por volta das {hora_pico}" if hora_pico else "")
                  + (f", chance máxima de {int(prob_max)}%" if prob_max is not None else "")
                  + ").")
    if len(chuva_modelos) > 1:
        valores = list(chuva_modelos.values())
        detalhe = ", ".join(f"{k} {v} mm" for k, v in chuva_modelos.items())
        if max(valores) - min(valores) <= max(3, 0.5 * max(valores)):
            frases.append(f"Os modelos concordam ({detalhe}): previsão mais confiável.")
        else:
            frases.append(f"Os modelos brigam ({detalhe}): trate o número com desconfiança "
                          "e olhe o radar do Windy perto da hora.")
    cape_max = _maximo(cape) or 0
    if cape_max >= 2500:
        frases.append(f"Ar muito instável (CAPE {int(cape_max)}): se chover, vem pancada "
                      "forte com trovão, não chuvinha mansa.")
    elif cape_max >= 1000:
        frases.append(f"Ar instável (CAPE {int(cape_max)}): chance de pancada com trovão "
                      "no fim da tarde.")
    sens_max = _maximo(sensacao)
    if sens_max is not None:
        orv = _maximo(orvalho) or 0
        abafado = " e abafado, daqueles de suar parado" if orv >= 22 else ""
        frases.append(f"Calor: máxima de {round(_maximo(temp))}°C, sensação de até "
                      f"{round(sens_max)}°C{abafado}.")
    raj_max = _maximo(rajada)
    if raj_max is not None:
        frases.append(f"{_classe_vento(raj_max).capitalize()} "
                      f"(rajada máxima de {round(raj_max)} km/h).")
    if len(pressao) > i0 + 12 and pressao[i0] and pressao[i0 + 12]:
        delta = pressao[i0 + 12] - pressao[i0]
        if delta <= -3:
            frases.append(f"Pressão caindo ({delta:.0f} hPa em 12 h): tempo mudando, "
                          "geralmente para pior.")
        elif delta >= 3:
            frases.append(f"Pressão subindo ({delta:+.0f} hPa em 12 h): tempo firmando.")
    # melhor janela seca nas próximas 24 h
    melhor, atual = (0, None), (0, None)
    for k in range(len(chuva)):
        seco = (chuva[k] or 0) < 0.2 and (prob[k] is None or prob[k] < 30)
        atual = (atual[0] + 1, atual[1]) if seco else (0, i0 + k + 1)
        if atual[0] > melhor[0]:
            melhor = atual
    if melhor[0] >= 3 and melhor[1] is not None:
        ini = tempos[melhor[1]][11:16]
        fim = tempos[min(melhor[1] + melhor[0], len(tempos) - 1)][11:16]
        frases.append(f"Melhor janela sem chuva: das {ini} às {fim} "
                      f"({melhor[0]} h seguidas).")
    dias = []
    for i, data in enumerate(dia.get("time", [])):
        def dv(nome):
            s = _serie(dia, nome, principal)
            return s[i] if i < len(s) else None
        mm = dv("precipitation_sum") or 0
        dias.append({
            "data": data,
            "min": dv("temperature_2m_min"), "max": dv("temperature_2m_max"),
            "chuva_mm": mm, "chuva_texto": _classe_chuva(mm),
            "prob": dv("precipitation_probability_max"),
            "rajada": dv("wind_gusts_10m_max"),
            "vento_texto": _classe_vento(dv("wind_gusts_10m_max")),
            "uv": dv("uv_index_max"),
        })
    resultado = {"frases": frases, "dias": dias, "chuva_modelos": chuva_modelos,
                 "atualizado": time.strftime("%H:%M")}
    _cache_tempo.update(ts=agora, dados=resultado)
    return resultado

# ---------------------------------------------------------------- navios ---
# Cliente WebSocket mínimo (só biblioteca padrão) para o aisstream.io.
NAVIOS = {}
_ultimo_navio = {}

def _ws_enviar(sock, texto):
    dados = texto.encode()
    mascara = os.urandom(4)
    cab = bytearray([0x81])
    n = len(dados)
    if n < 126:
        cab.append(0x80 | n)
    elif n < 65536:
        cab.append(0x80 | 126); cab += struct.pack(">H", n)
    else:
        cab.append(0x80 | 127); cab += struct.pack(">Q", n)
    cab += mascara
    sock.sendall(bytes(cab) + bytes(b ^ mascara[i % 4] for i, b in enumerate(dados)))

def _ws_receber(sock):
    def ler(n):
        buf = b""
        while len(buf) < n:
            parte = sock.recv(n - len(buf))
            if not parte:
                raise ConnectionError("conexão fechada")
            buf += parte
        return buf
    while True:
        b1, b2 = ler(2)
        opcode = b1 & 0x0F
        n = b2 & 0x7F
        if n == 126:
            n = struct.unpack(">H", ler(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", ler(8))[0]
        payload = ler(n) if n else b""
        if opcode == 0x8:
            raise ConnectionError("servidor fechou")
        if opcode in (0x1, 0x2):
            return payload.decode("utf-8", "replace")
        # ping/continuação: ignora e continua lendo

def _ais_loop():
    chave = CONFIG["ais_key"].strip()
    while True:
        try:
            ctx = ssl.create_default_context()
            bruto = socket.create_connection(("stream.aisstream.io", 443), timeout=20)
            sock = ctx.wrap_socket(bruto, server_hostname="stream.aisstream.io")
            ws_key = base64.b64encode(os.urandom(16)).decode()
            sock.sendall((
                "GET /v0/stream HTTP/1.1\r\nHost: stream.aisstream.io\r\n"
                "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {ws_key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
            ).encode())
            resposta = b""
            while b"\r\n\r\n" not in resposta:
                resposta += sock.recv(4096)
            if b"101" not in resposta.split(b"\r\n")[0]:
                raise ConnectionError("handshake recusado: " +
                                      resposta.split(b"\r\n")[0].decode("utf-8", "replace"))
            # Baía de Guanabara + litoral próximo (lat/lon)
            _ws_enviar(sock, json.dumps({
                "APIKey": chave,
                "BoundingBoxes": [[[-23.15, -43.75], [-22.65, -42.85]]],
                "FilterMessageTypes": ["PositionReport", "ShipStaticData"],
            }))
            print("AIS conectado (navios da Baía de Guanabara).")
            sock.settimeout(120)
            while True:
                msg = json.loads(_ws_receber(sock))
                meta = msg.get("MetaData") or {}
                corpo = (msg.get("Message") or {})
                mmsi = str(meta.get("MMSI") or "")
                if not mmsi:
                    continue
                navio = NAVIOS.setdefault(mmsi, {"mmsi": mmsi})
                if meta.get("ShipName"):
                    navio["nome"] = meta["ShipName"].strip()
                if msg.get("MessageType") == "PositionReport":
                    pr = corpo.get("PositionReport") or {}
                    navio.update(lat=meta.get("Latitude"), lon=meta.get("Longitude"),
                                 vel_kt=pr.get("Sog"), rumo=pr.get("Cog"),
                                 ts=int(time.time()))
                    agora = int(time.time())
                    if (navio.get("lat") is not None and
                            agora - _ultimo_navio.get(mmsi, 0) >= 60):
                        _ultimo_navio[mmsi] = agora
                        with db() as c:
                            c.execute("INSERT INTO navios_pos VALUES (?,?,?,?,?,?,?)",
                                      (agora, mmsi, navio.get("nome"), navio["lat"],
                                       navio["lon"], navio.get("vel_kt"),
                                       navio.get("rumo")))
                elif msg.get("MessageType") == "ShipStaticData":
                    sd = corpo.get("ShipStaticData") or {}
                    if sd.get("Name"):
                        navio["nome"] = sd["Name"].strip()
                    navio["destino"] = (sd.get("Destination") or "").strip()
                    navio["tipo_navio"] = sd.get("Type")
        except Exception as e:
            print("AIS caiu, reconectando em 30 s:", e)
            time.sleep(30)


# ------------------------------------------------------------------ HTML ---
HTML = r"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Painel Galeão — aviões, navios e tempo</title>
<meta name="theme-color" content="#0d1420">
<link rel="manifest" href="/manifest.json">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<style>
  :root{--fundo:#0d1420;--painel:#141e2e;--borda:#24334a;--texto:#e8eef6;
        --fraco:#93a5bd;--ambar:#f5b83d;--azul:#4da3ff;--verde:#3fce97;--vermelho:#ff6b6b}
  *{box-sizing:border-box} body{margin:0;font-family:system-ui,Segoe UI,Roboto,sans-serif;
    background:var(--fundo);color:var(--texto);height:100vh;display:flex;flex-direction:column}
  header{display:flex;align-items:center;gap:16px;padding:8px 14px;background:var(--painel);
    border-bottom:1px solid var(--borda);flex-wrap:wrap}
  header h1{font-size:17px;margin:0} header h1 span{color:var(--ambar)}
  .stat{font-size:13px;color:var(--fraco)} .stat b{color:var(--texto);font-size:15px}
  button{background:#1c2a42;color:var(--texto);border:1px solid var(--borda);border-radius:6px;
    padding:6px 12px;cursor:pointer;font-size:13px} button.ativo{background:var(--ambar);color:#141414;border-color:var(--ambar)}
  select,input{background:#1c2a42;color:var(--texto);border:1px solid var(--borda);border-radius:6px;padding:6px}
  main{flex:1;display:flex;min-height:0}
  #lateral{width:330px;background:var(--painel);border-right:1px solid var(--borda);
    display:flex;flex-direction:column;min-height:0}
  #busca{margin:10px} #lista{overflow-y:auto;flex:1}
  .item{padding:9px 12px;border-bottom:1px solid #1b2940;cursor:pointer}
  .item:hover{background:#1a2942} .item.sel{background:#22344f;border-left:3px solid var(--ambar)}
  .item .voo{font-weight:700} .item .sub{font-size:12px;color:var(--fraco)}
  .item .dir{float:right;text-align:right;font-size:12px;color:var(--fraco)}
  #mapa{flex:1;position:relative} #leaflet{position:absolute;inset:0}
  #windy{position:absolute;top:0;right:0;width:52%;height:100%;border:0;display:none;z-index:600}
  #detalhe{position:absolute;left:12px;bottom:12px;z-index:650;background:rgba(20,30,46,.96);
    border:1px solid var(--borda);border-radius:10px;padding:12px 14px;max-width:380px;display:none}
  #detalhe h2{margin:0 0 4px;font-size:18px} #detalhe .grade{display:grid;grid-template-columns:1fr 1fr;gap:3px 16px;font-size:13px}
  #detalhe .grade span{color:var(--fraco)} #grafico{margin-top:8px;background:#0d1420;border-radius:6px}
  #tempo{padding:10px 12px;border-bottom:1px solid var(--borda);font-size:13px;
    max-height:42%;overflow-y:auto;background:#101a2a}
  #tempo h3{margin:0 0 6px;font-size:13px;color:var(--ambar)}
  #tempo p{margin:0 0 6px;line-height:1.45}
  #tempo .dia{display:flex;justify-content:space-between;gap:8px;padding:4px 0;
    border-top:1px solid #1b2940;font-size:12px}
  #tempo .dia span{color:var(--fraco);text-align:right}
  #metar{padding:10px 12px;border-top:1px solid var(--borda);font-size:12px}
  #metar b{color:var(--ambar)} #metar .cru{font-family:Consolas,monospace;color:var(--fraco);word-break:break-all}
  .aviao-icone{font-size:19px;color:var(--ambar);text-shadow:0 0 4px #000;text-align:center;line-height:1}
  .aviao-icone.perto{color:var(--verde)} .navio-icone{font-size:15px;color:var(--azul);text-shadow:0 0 4px #000;text-align:center}
  .casa-icone{font-size:16px;text-align:center}
  footer{padding:5px 14px;font-size:12px;color:var(--fraco);background:var(--painel);border-top:1px solid var(--borda)}
  footer a{color:var(--azul)} .freq b{color:var(--texto)}
  @media(max-width:800px){
    main{flex-direction:column}
    #mapa{order:-1;height:52%;flex:none}
    #lateral{width:100%;flex:1;border-right:0;border-top:1px solid var(--borda)}
    #tempo{max-height:46%}
    #windy{width:100%}
    #detalhe{left:8px;right:8px;bottom:8px;max-width:none}
    header{gap:8px} header h1{font-size:15px}
  }
</style>
</head>
<body>
<header>
  <h1>Painel <span>Galeão</span></h1>
  <div class="stat"><b id="n-avioes">–</b> aviões</div>
  <div class="stat"><b id="n-navios">–</b> navios</div>
  <div class="stat">mais perto de casa: <b id="mais-perto">–</b></div>
  <div class="stat" id="relogio"></div>
  <span style="flex:1"></span>
  <button id="btn-navios" class="ativo">Navios</button>
  <button id="btn-trilhas" class="ativo">Trilhas</button>
  <select id="camada-windy" title="Camada do Windy">
    <option value="wind">Windy: vento</option><option value="rain">Windy: chuva</option>
    <option value="radar">Windy: radar</option><option value="temp">Windy: temperatura</option>
    <option value="clouds">Windy: nuvens</option><option value="waves">Windy: ondas</option>
  </select>
  <button id="btn-windy">Abrir Windy</button>
</header>
<main>
  <aside id="lateral">
    <input id="busca" placeholder="Buscar voo, matrícula ou tipo…">
    <div id="tempo">Traduzindo os modelos de tempo…</div>
    <div id="lista"></div>
    <div id="metar">Carregando METAR do Galeão…</div>
  </aside>
  <section id="mapa">
    <div id="leaflet"></div>
    <iframe id="windy" title="Windy"></iframe>
    <div id="detalhe"></div>
  </section>
</main>
<footer>
  <span class="freq">Torre <b>118.000</b> · Solo <b>121.650</b> · Aproximação Rio <b>119.350</b> ·
  Autorização <b>121.000</b> · ATIS <b>127.600</b></span> ·
  <a href="https://www.youtube.com/@avtv" target="_blank">AVTV ao vivo</a> ·
  Dados de aviões: <a href="https://adsb.fi" target="_blank">adsb.fi</a> e
  <a href="https://adsb.lol" target="_blank">adsb.lol</a> (uso pessoal) · Navios: aisstream.io ·
  Tempo: Windy + METAR NOAA
</footer>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
const CASA=[__CASA_LAT__,__CASA_LON__], GALEAO=[-22.81,-43.25];
const mapa=L.map('leaflet').setView([-22.86,-43.18],10);
L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png',
  {attribution:'© OpenStreetMap © CARTO',maxZoom:18}).addTo(mapa);
L.marker(CASA,{icon:L.divIcon({className:'',html:'<div class="casa-icone">⌂</div>',iconSize:[20,20]})})
  .addTo(mapa).bindTooltip('Sua casa (Coelho)');
L.circleMarker(GALEAO,{radius:6,color:'#f5b83d'}).addTo(mapa).bindTooltip('Galeão (SBGL)');
L.circle(CASA,{radius:10000,color:'#3fce97',weight:1,fill:false,dashArray:'4 6'}).addTo(mapa);
L.circle(CASA,{radius:25000,color:'#4da3ff',weight:1,fill:false,dashArray:'4 6'}).addTo(mapa);

let avioes=[], marcadores={}, trilhas={}, selecionado=null, mostrarNavios=true, mostrarTrilhas=true;
let navios={}, marcNavios={};
const $=id=>document.getElementById(id);
const fmt=(v,suf='')=>v==null||v===''?'–':v+suf;
function altTexto(a){return a.alt_baro==='ground'?'no solo':fmt(a.alt_baro?.toLocaleString('pt-BR'),' ft')}
function rumoSeta(r){return r==null?'':'<span style="display:inline-block;transform:rotate('+(r-90)+'deg)">➤</span>'}

async function atualizarAvioes(){
  try{
    const r=await fetch('/api/avioes'); avioes=await r.json();
  }catch(e){ return; }
  $('n-avioes').textContent=avioes.length;
  const perto=avioes[0];
  $('mais-perto').textContent=perto?`${perto.flight||perto.r||perto.hex} a ${perto.dist_casa_km} km`:'–';
  const vistos=new Set();
  for(const a of avioes){
    vistos.add(a.hex);
    const html=`<div class="aviao-icone ${a.dist_casa_km<15?'perto':''}" style="transform:rotate(${(a.track||0)-90}deg)">➤</div>`;
    const icone=L.divIcon({className:'',html,iconSize:[22,22],iconAnchor:[11,11]});
    if(marcadores[a.hex]){ marcadores[a.hex].setLatLng([a.lat,a.lon]).setIcon(icone); }
    else{
      marcadores[a.hex]=L.marker([a.lat,a.lon],{icon:icone}).addTo(mapa)
        .on('click',()=>selecionar(a.hex));
    }
    marcadores[a.hex].bindTooltip(`${a.flight||a.r||a.hex} · ${altTexto(a)}`);
    if(mostrarTrilhas){
      if(!trilhas[a.hex]) trilhas[a.hex]=L.polyline([],{color:'#f5b83d',weight:1,opacity:.45}).addTo(mapa);
      const pts=trilhas[a.hex].getLatLngs();
      if(!pts.length||mapa.distance(pts[pts.length-1],[a.lat,a.lon])>150){
        trilhas[a.hex].addLatLng([a.lat,a.lon]);
        if(pts.length>240) trilhas[a.hex].setLatLngs(pts.slice(-240));
      }
    }
  }
  for(const hex of Object.keys(marcadores)){
    if(!vistos.has(hex)){ mapa.removeLayer(marcadores[hex]); delete marcadores[hex];
      if(trilhas[hex]){mapa.removeLayer(trilhas[hex]);delete trilhas[hex];} }
  }
  desenharLista();
  if(selecionado) desenharDetalhe(false);
}
function desenharLista(){
  const q=$('busca').value.trim().toUpperCase();
  const itens=avioes.filter(a=>!q||(a.flight+' '+a.r+' '+a.t+' '+a.desc).toUpperCase().includes(q));
  $('lista').innerHTML=itens.map(a=>`
    <div class="item ${a.hex===selecionado?'sel':''}" onclick="selecionar('${a.hex}')">
      <div class="dir">${a.dist_casa_km} km<br>${altTexto(a)}</div>
      <div class="voo">${rumoSeta(a.track)} ${a.flight||a.r||a.hex}</div>
      <div class="sub">${a.desc||a.t||''} ${a.r?'· '+a.r:''} · ${fmt(a.gs?Math.round(a.gs*1.852):null,' km/h')}</div>
    </div>`).join('')||'<div class="item">Nenhum avião no raio agora. A cobertura gratuita no Rio é parcial; tente de novo em alguns minutos.</div>';
}
async function selecionar(hex){
  selecionado=hex; desenharLista(); desenharDetalhe(true);
  const a=avioes.find(x=>x.hex===hex); if(!a) return;
  mapa.panTo([a.lat,a.lon]);
  // trilha do histórico gravado no seu PC
  try{
    const h=await (await fetch('/api/historico?hex='+hex+'&horas=12')).json();
    if(h.length>1){
      if(trilhas[hex]) mapa.removeLayer(trilhas[hex]);
      trilhas[hex]=L.polyline(h.map(p=>[p.lat,p.lon]),{color:'#f5b83d',weight:2,opacity:.8}).addTo(mapa);
    }
    desenharGrafico(h);
  }catch(e){}
  if(a.flight){
    try{
      const rota=await (await fetch('/api/rota?callsign='+encodeURIComponent(a.flight))).json();
      const el=$('rota'); if(el&&rota) el.innerHTML=
        `<span>Rota provável</span><b>${rota.origem||'?'} (${rota.origem_nome||''}) → ${rota.destino||'?'} (${rota.destino_nome||''})</b>`;
    }catch(e){}
  }
}
function desenharDetalhe(abrir){
  const a=avioes.find(x=>x.hex===selecionado);
  const caixa=$('detalhe');
  if(!a){ caixa.style.display='none'; return; }
  caixa.style.display='block';
  caixa.innerHTML=`
    <h2>${a.flight||a.r||a.hex} <small style="color:var(--fraco)">${a.desc||a.t||''}</small></h2>
    <div class="grade">
      <span>Matrícula</span><b>${fmt(a.r)}</b>
      <span>Altitude</span><b>${altTexto(a)}</b>
      <span>Velocidade</span><b>${fmt(a.gs?Math.round(a.gs*1.852):null,' km/h')} (${fmt(a.gs?Math.round(a.gs):null,' kt')})</b>
      <span>Rumo</span><b>${fmt(a.track!=null?Math.round(a.track):null,'°')}</b>
      <span>Subindo/descendo</span><b>${fmt(a.baro_rate??a.geom_rate,' ft/min')}</b>
      <span>Distância de casa</span><b>${a.dist_casa_km} km</b>
      <span>Squawk</span><b>${fmt(a.squawk)}</b>
      <span>Fonte</span><b>${a.fonte||''}</b>
    </div>
    <div class="grade" id="rota" style="margin-top:4px"></div>
    <canvas id="grafico" width="340" height="80"></canvas>
    <div style="font-size:11px;color:var(--fraco)">Altitude no histórico gravado neste PC (últimas 12 h)</div>
    <button onclick="document.getElementById('detalhe').style.display='none';selecionado=null;desenharLista()" style="margin-top:6px">Fechar</button>`;
}
function desenharGrafico(h){
  const c=$('grafico'); if(!c||h.length<2) return;
  const ctx=c.getContext('2d'), W=c.width, H=c.height;
  const alts=h.map(p=>p.alt_ft).filter(v=>v!=null); if(alts.length<2) return;
  const min=Math.min(...alts), max=Math.max(...alts), faixa=(max-min)||1;
  ctx.strokeStyle='#f5b83d'; ctx.lineWidth=2; ctx.beginPath();
  h.forEach((p,i)=>{ if(p.alt_ft==null) return;
    const x=i/(h.length-1)*(W-8)+4, y=H-6-((p.alt_ft-min)/faixa)*(H-16);
    i===0?ctx.moveTo(x,y):ctx.lineTo(x,y); });
  ctx.stroke(); ctx.fillStyle='#93a5bd'; ctx.font='10px sans-serif';
  ctx.fillText(max.toLocaleString('pt-BR')+' ft',4,11);
  ctx.fillText(min.toLocaleString('pt-BR')+' ft',4,H-3);
}
async function atualizarNavios(){
  try{
    const d=await (await fetch('/api/navios')).json();
    if(!d.habilitado){ $('n-navios').textContent='sem chave'; return; }
    const lista=d.navios.filter(n=>n.lat!=null);
    $('n-navios').textContent=lista.length;
    const vistos=new Set();
    for(const n of lista){
      vistos.add(n.mmsi);
      const html=`<div class="navio-icone" style="transform:rotate(${(n.rumo||0)-90}deg)">➤</div>`;
      const icone=L.divIcon({className:'',html,iconSize:[18,18],iconAnchor:[9,9]});
      if(marcNavios[n.mmsi]) marcNavios[n.mmsi].setLatLng([n.lat,n.lon]).setIcon(icone);
      else marcNavios[n.mmsi]=L.marker([n.lat,n.lon],{icon:icone}).addTo(mapa);
      marcNavios[n.mmsi].bindTooltip(`⚓ ${n.nome||n.mmsi} · ${fmt(n.vel_kt,' kt')}${n.destino?' · destino '+n.destino:''}`);
      if(!mostrarNavios) mapa.removeLayer(marcNavios[n.mmsi]);
      else if(!mapa.hasLayer(marcNavios[n.mmsi])) marcNavios[n.mmsi].addTo(mapa);
    }
    for(const m of Object.keys(marcNavios)) if(!vistos.has(m)){
      mapa.removeLayer(marcNavios[m]); delete marcNavios[m]; }
  }catch(e){}
}
async function atualizarMetar(){
  try{
    const lista=await (await fetch('/api/metar')).json();
    if(!lista.length) return;
    $('metar').innerHTML=lista.map(m=>`
      <div><b>${m.icaoId==='SBGL'?'Galeão':'Santos Dumont'} (${m.icaoId})</b> ·
      vento ${fmt(m.wdir,'°')} a ${fmt(m.wspd,' kt')}${m.wgst?' rajada '+m.wgst+' kt':''} ·
      vis. ${fmt(m.visib,' mi')} · ${fmt(m.temp,'°C')} · QNH ${fmt(m.altim?Math.round(m.altim):null,' hPa')}
      <div class="cru">${m.rawOb||''}</div></div>`).join('');
  }catch(e){}
}
async function atualizarTempo(){
  try{
    const d=await (await fetch('/api/tempo')).json();
    if(!d.frases||!d.frases.length){ $('tempo').textContent='Tempo indisponível agora.'; return; }
    const nomes=['dom','seg','ter','qua','qui','sex','sáb'];
    $('tempo').innerHTML='<h3>Tempo traduzido — São Gonçalo (atualizado '+d.atualizado+')</h3>'
      +d.frases.map(f=>'<p>'+f+'</p>').join('')
      +d.dias.map(dia=>{
        const dt=new Date(dia.data+'T12:00');
        return '<div class="dia"><b>'+nomes[dt.getDay()]+' '+dt.getDate()+'/'+(dt.getMonth()+1)+'</b>'
          +'<span>'+Math.round(dia.min)+'–'+Math.round(dia.max)+'°C · '+dia.chuva_mm+' mm'
          +(dia.prob!=null?' ('+Math.round(dia.prob)+'%)':'')+'<br>'+dia.chuva_texto+'</span></div>';
      }).join('')
      +'<p style="color:var(--fraco);font-size:11px">Modelos ECMWF, GFS e ICON via Open-Meteo. '
      +'Tradução automática por regras: confira o radar do Windy antes de sair.</p>';
  }catch(e){ $('tempo').textContent='Tempo indisponível agora.'; }
}
function relogio(){ $('relogio').textContent=new Date().toLocaleTimeString('pt-BR'); }
$('busca').addEventListener('input',desenharLista);
$('btn-navios').onclick=e=>{mostrarNavios=!mostrarNavios;e.target.classList.toggle('ativo',mostrarNavios);atualizarNavios();};
$('btn-trilhas').onclick=e=>{mostrarTrilhas=!mostrarTrilhas;e.target.classList.toggle('ativo',mostrarTrilhas);
  for(const t of Object.values(trilhas)) mostrarTrilhas?t.addTo(mapa):mapa.removeLayer(t);};
function windySrc(){
  const camada=$('camada-windy').value;
  return 'https://embed.windy.com/embed2.html?lat=-22.86&lon=-43.18&detailLat=-22.81&detailLon=-43.25'
    +'&zoom=8&level=surface&overlay='+camada+'&product=ecmwf&menu=&message=&marker=&calendar=now'
    +'&pressure=&type=map&location=coordinates&detail=&metricWind=km%2Fh&metricTemp=%C2%B0C&radarRange=-1';
}
$('btn-windy').onclick=e=>{
  const f=$('windy'), abrir=f.style.display!=='block';
  if(abrir) f.src=windySrc();
  f.style.display=abrir?'block':'none';
  e.target.textContent=abrir?'Fechar Windy':'Abrir Windy';
  e.target.classList.toggle('ativo',abrir);
};
$('camada-windy').onchange=()=>{ if($('windy').style.display==='block') $('windy').src=windySrc(); };
atualizarAvioes(); atualizarNavios(); atualizarMetar(); atualizarTempo(); relogio();
setInterval(()=>{ if(!document.hidden) atualizarAvioes(); },8000);
setInterval(()=>{ if(!document.hidden) atualizarNavios(); },15000);
setInterval(atualizarMetar,300000); setInterval(atualizarTempo,1800000);
setInterval(relogio,1000);
</script>
</body>
</html>
"""

# --------------------------------------------------------------- servidor --
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def responder(self, corpo, tipo="application/json; charset=utf-8"):
        if isinstance(corpo, (dict, list)):
            corpo = json.dumps(corpo, ensure_ascii=False)
        dados = corpo.encode("utf-8") if isinstance(corpo, str) else corpo
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def do_GET(self):
        rota = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(rota.query)
        try:
            if rota.path == "/manifest.json":
                self.responder({"name": "Painel Galeão", "short_name": "Galeão",
                                "start_url": "/", "display": "standalone",
                                "background_color": "#0d1420",
                                "theme_color": "#0d1420", "icons": []})
            elif rota.path == "/":
                html = (HTML.replace("__CASA_LAT__", str(CONFIG["casa_lat"]))
                            .replace("__CASA_LON__", str(CONFIG["casa_lon"])))
                self.responder(html, "text/html; charset=utf-8")
            elif rota.path == "/api/avioes":
                self.responder(buscar_avioes())
            elif rota.path == "/api/navios":
                agora = int(time.time())
                lista = [n for n in NAVIOS.values()
                         if agora - n.get("ts", 0) < 3600]
                self.responder({"habilitado": bool(CONFIG["ais_key"].strip()),
                                "navios": lista})
            elif rota.path == "/api/tempo":
                self.responder(buscar_tempo())
            elif rota.path == "/api/metar":
                self.responder(buscar_metar())
            elif rota.path == "/api/rota":
                self.responder(buscar_rota(params.get("callsign", [""])[0]))
            elif rota.path == "/api/historico":
                hex_ = params.get("hex", [""])[0]
                horas = float(params.get("horas", ["12"])[0])
                limite = int(time.time() - horas * 3600)
                with db() as c:
                    linhas = c.execute(
                        "SELECT ts,lat,lon,alt_ft,vel_kt,rumo,voo FROM posicoes "
                        "WHERE hex=? AND ts>=? ORDER BY ts", (hex_, limite)).fetchall()
                self.responder([dict(l) for l in linhas])
            elif rota.path == "/api/resumo":
                limite = int(time.time() - 86400)
                with db() as c:
                    total = c.execute("SELECT COUNT(*) FROM posicoes WHERE ts>=?",
                                      (limite,)).fetchone()[0]
                    unicas = c.execute(
                        "SELECT COUNT(DISTINCT hex) FROM posicoes WHERE ts>=?",
                        (limite,)).fetchone()[0]
                    tipos = c.execute(
                        "SELECT tipo, COUNT(DISTINCT hex) n FROM posicoes "
                        "WHERE ts>=? AND tipo IS NOT NULL GROUP BY tipo "
                        "ORDER BY n DESC LIMIT 10", (limite,)).fetchall()
                self.responder({"pontos_24h": total, "aeronaves_24h": unicas,
                                "tipos": [dict(t) for t in tipos]})
            else:
                self.send_response(404); self.end_headers()
        except BrokenPipeError:
            pass
        except Exception as e:
            print("Erro:", e)
            try:
                self.responder({"erro": str(e)})
            except Exception:
                pass

def main():
    init_db()
    if CONFIG["ais_key"].strip():
        threading.Thread(target=_ais_loop, daemon=True).start()
    else:
        print("Navios desligados: cole sua chave gratuita do aisstream.io "
              "no config.json (campo ais_key) para ligar.")
    porta = int(CONFIG["porta"])
    host = "0.0.0.0" if CONFIG.get("rede_local") else "127.0.0.1"
    servidor = ThreadingHTTPServer((host, porta), Handler)
    url = f"http://localhost:{porta}"
    print(f"Painel Galeão no ar: {url}  (Ctrl+C para parar)")
    if CONFIG.get("rede_local"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip_local = s.getsockname()[0]
            s.close()
            print(f"No celular (mesma Wi-Fi): http://{ip_local}:{porta}")
            print("Dica: no Chrome do celular, menu > Adicionar à tela inicial.")
        except Exception:
            pass
    if "--sem-navegador" not in sys.argv:
        threading.Timer(1.0, webbrowser.open, args=[url]).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nAté logo!")

if __name__ == "__main__":
    main()
