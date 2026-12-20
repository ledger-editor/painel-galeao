# Painel Galeão

Painel ao vivo e gratuito da região do Galeão (Rio de Janeiro), juntando
numa tela só o que normalmente exige três serviços:

- **Aviões ao vivo** (ADS-B das redes comunitárias airplanes.live, adsb.lol
  e adsb.fi) num raio de 100 milhas náuticas do Galeão, ordenados pela
  distância da referência em Coelho, São Gonçalo. Clique num avião para ver
  foto, rota provável, altitude, velocidade, squawk e seguir no mapa.
  Busca por voo/matrícula no mundo todo, alerta de avião próximo e replay
  do histórico gravado no navegador.
- **Navios** (AIS) na Baía de Guanabara, coletados a cada 30 minutos pelo
  GitHub Actions a partir do aisstream.io.
- **Windy** embutido (vento, chuva, radar, temperatura, nuvens, ondas,
  pressão) e radar de chuva animado sobre o mapa.
- **Tempo traduzido**: os modelos ECMWF, GFS e ICON (via Open-Meteo)
  interpretados em linguagem simples — quanta chuva de verdade, se os
  modelos concordam, risco de pancada, sensação térmica, rajadas,
  tendência da pressão e a melhor janela seca.
- METAR do Galeão e de Santos Dumont, e as frequências da torre
  (118.000), solo (121.650), aproximação Rio (119.350) e ATIS (127.600).
  Escuta apenas: nunca transmita em frequência aeronáutica.

Site: https://ledger-editor.github.io/painel-galeao/

## Limites honestos

Isto não é o Flightradar24, o MarineTraffic nem o Windy Premium. A
posição de cada avião/navio exibido tem a mesma qualidade (é o mesmo sinal
ADS-B/AIS), mas a cobertura gratuita no Rio é parcial: sem satélite, sem
MLAT e sem os dados pagos de horários das companhias. Navios no site são
snapshot de até 30 minutos; a versão local (abaixo) mostra navios ao vivo.

## Versão local (PC + celular na mesma Wi-Fi)

Na pasta `local/` há um programa em Python (só biblioteca padrão) que roda
no seu computador, grava histórico em SQLite por 30 dias e recebe os
navios ao vivo. Requer Python 3.10+:

```
cd local
python painel.py        # ou dois cliques em iniciar.bat no Windows
```

Abre em http://localhost:8765 e imprime o endereço para o celular na mesma
Wi-Fi. Para os navios, crie uma conta gratuita em aisstream.io, copie
`config.exemplo.json` para `config.json` e cole sua chave em `ais_key`.
Nunca compartilhe o `config.json` nem abra a porta para a internet: o
painel não tem senha.

## Navios no site (GitHub Actions)

O workflow `.github/workflows/coletar-navios.yml` roda a cada 30 minutos e
grava `data/navios.json`. Ele usa a chave do aisstream.io guardada no
segredo `AIS_KEY` do repositório (Settings → Secrets and variables →
Actions). Sem o segredo, a coleta é pulada e o site mostra "sem coleta".

## Proxy de aviões (opcional)

As fontes ADS-B gratuitas não enviam cabeçalho CORS, então o navegador nem
sempre consegue lê-las direto. Em `worker/proxy.js` há um Cloudflare
Worker gratuito que resolve isso; depois de publicá-lo, cole a URL na
constante `PROXY` do `index.html`.

## Fontes e créditos

airplanes.live, adsb.lol (ODbL) e adsb.fi (uso pessoal, não comercial, com
citação) para aviões; adsbdb para rotas prováveis; planespotters.net para
fotos; aisstream.io para navios; Windy e RainViewer para mapas de tempo;
Open-Meteo (ECMWF/GFS/ICON) para a previsão traduzida; NOAA Aviation
Weather Center para METAR; OpenStreetMap/CARTO/Esri para o mapa base.
