#!/usr/bin/env python3
"""Coleta navios AIS da Baia de Guanabara por ~90 s e grava data/navios.json.

Roda no GitHub Actions com a chave gratuita do aisstream.io guardada no
segredo AIS_KEY do repositorio (nunca no codigo). Sem chave, nao faz nada.
So biblioteca padrao.
"""
import base64, json, os, socket, ssl, struct, sys, time
from datetime import datetime, timezone

CHAVE = os.environ.get("AIS_KEY", "").strip()
SAIDA = os.path.join(os.path.dirname(__file__), "..", "data", "navios.json")
JANELA_S = 90

def ws_enviar(sock, texto):
    dados = texto.encode(); mascara = os.urandom(4)
    cab = bytearray([0x81]); n = len(dados)
    if n < 126: cab.append(0x80 | n)
    elif n < 65536: cab.append(0x80 | 126); cab += struct.pack(">H", n)
    else: cab.append(0x80 | 127); cab += struct.pack(">Q", n)
    cab += mascara
    sock.sendall(bytes(cab) + bytes(b ^ mascara[i % 4] for i, b in enumerate(dados)))

def ws_receber(sock):
    def ler(n):
        buf = b""
        while len(buf) < n:
            parte = sock.recv(n - len(buf))
            if not parte: raise ConnectionError("conexao fechada")
            buf += parte
        return buf
    while True:
        b1, b2 = ler(2); opcode = b1 & 0x0F; n = b2 & 0x7F
        if n == 126: n = struct.unpack(">H", ler(2))[0]
        elif n == 127: n = struct.unpack(">Q", ler(8))[0]
        payload = ler(n) if n else b""
        if opcode == 0x8: raise ConnectionError("servidor fechou")
        if opcode in (0x1, 0x2): return payload.decode("utf-8", "replace")

def main():
    if not CHAVE:
        print("Sem AIS_KEY: coleta de navios pulada."); return 0
    navios = {}
    try:
        with open(SAIDA) as f:
            for n in json.load(f).get("navios", []):
                if time.time() - n.get("ts", 0) < 6 * 3600:
                    navios[str(n["mmsi"])] = n
    except Exception:
        pass
    ctx = ssl.create_default_context()
    bruto = socket.create_connection(("stream.aisstream.io", 443), timeout=20)
    sock = ctx.wrap_socket(bruto, server_hostname="stream.aisstream.io")
    ws_key = base64.b64encode(os.urandom(16)).decode()
    sock.sendall(("GET /v0/stream HTTP/1.1\r\nHost: stream.aisstream.io\r\n"
                  "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                  f"Sec-WebSocket-Key: {ws_key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
    resposta = b""
    while b"\r\n\r\n" not in resposta:
        resposta += sock.recv(4096)
    if b"101" not in resposta.split(b"\r\n")[0]:
        print("Handshake AIS recusado."); return 1
    ws_enviar(sock, json.dumps({
        "APIKey": CHAVE,
        "BoundingBoxes": [[[-23.15, -43.75], [-22.65, -42.85]]],
        "FilterMessageTypes": ["PositionReport", "ShipStaticData",
                               "StandardClassBPositionReport"],
    }))
    sock.settimeout(15)
    fim = time.time() + JANELA_S
    while time.time() < fim:
        try:
            msg = json.loads(ws_receber(sock))
        except socket.timeout:
            continue
        meta = msg.get("MetaData") or {}
        mmsi = str(meta.get("MMSI") or "")
        if not mmsi: continue
        navio = navios.setdefault(mmsi, {"mmsi": int(mmsi) if mmsi.isdigit() else mmsi})
        if meta.get("ShipName"): navio["nome"] = meta["ShipName"].strip()
        corpo = msg.get("Message") or {}
        tipo = msg.get("MessageType")
        if tipo in ("PositionReport", "StandardClassBPositionReport"):
            pr = corpo.get(tipo) or {}
            navio.update(lat=meta.get("Latitude"), lon=meta.get("Longitude"),
                         vel=pr.get("Sog"), rumo=pr.get("Cog"), ts=int(time.time()))
        elif tipo == "ShipStaticData":
            sd = corpo.get("ShipStaticData") or {}
            if sd.get("Name"): navio["nome"] = sd["Name"].strip()
            destino = (sd.get("Destination") or "").strip()
            if destino: navio["destino"] = destino
    lista = [n for n in navios.values() if n.get("lat") is not None]
    with open(SAIDA, "w") as f:
        json.dump({"atualizado": datetime.now(timezone.utc).isoformat(),
                   "navios": lista}, f, ensure_ascii=False)
    print(f"{len(lista)} navios gravados.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
