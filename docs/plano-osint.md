# Expansão OSINT adotada (20/12/2026)

Plano de 9 fontes abertas avaliado e adotado. Estado:

## Implementado e no ar
- **7. Pistas ao vivo** — METAR oficial NOAA AWC (SBGL/SBRJ/SBJR/SBSC/SBAF) via
  `scripts/coletar_wx.py` → `data/wx_rj.json`; vento de proa/cruzado por cabeceira,
  cabeceira favorecida, semáforo VFR/IFR e contagem de SIGMETs da FIR.
- **5. Alertas INMET** — `scripts/coletar_inmet.py` → `data/alertas_inmet_rj.json`;
  polígonos oficiais que cobrem a região do Rio desenhados no mapa.
  (Pluviômetros Alerta Rio: pendente — tabela pública em
  websempre.rio.rj.gov.br/estacoes/ responde "Request Rejected" para IP de
  datacenter, testado em 20/12/2026; coordenadas das 33 estações estão no
  serviço ArcGIS aberto pgeo3.rio.rj.gov.br, falta fonte de leitura acessível.)
- **6. Ar e névoa seca** — Open-Meteo Air Quality (CAMS) direto no navegador:
  AQI, PM2.5 e AOD em 6 pontos da região. (Focos NASA FIRMS: pendente de MAP_KEY.)
- **8. Perfil vertical** — níveis de pressão Open-Meteo direto no navegador,
  com detecção de cisalhamento entre camadas.
- **9. Clima espacial** — NOAA SWPC (Kp e escala G) direto no navegador, chip no topo.
- **2. ANAC** — `scripts/coletar_anac.py`: índice RAB por matrícula
  (`data/rab_index.json`, dossiê ao clicar em avião brasileiro) e pontualidade
  VRA de SBGL/SBRJ por companhia (`data/vra_rio.json`).

- **3. Espaço aéreo e frequências** — camada OpenAIP (101 espaços no raio do Rio,
  via export público diário; conta e chave criadas e guardadas como segredo
  OPENAIP_KEY) ligável no controle de camadas + "Sintonize agora (só escuta)"
  com frequências OurAirports.
- **6b. Focos de calor** — NASA FIRMS com MAP_KEY guardada como segredo FIRMS_KEY.

## Pendente
- **1. NOTAMs** — API AISWEB/DECEA (apiKey/apiPass, aprovação do DECEA).
  Filtro obrigatório: descartar NOTAM náutico (EMBARCACAO, PLATAFORMA, FPSO).
- **4. Raios GOES-19 GLM** — imagem GLM FED3+GeoColor (setor sul da América
  do Sul) direto da CDN da NOAA no navegador, a cada 10 min, com GeoColor
  puro de reserva; sem NetCDF. Preparado localmente em 20/12/2026,
  aguardando publicação.

## Automação
`.github/workflows/coletar.yml` coleta aviões/METAR/INMET/FIRMS/espaço aéreo
a cada 10 min e ANAC semanalmente. Criado pelo editor web em 20/12/2026 e
primeira execução completa com sucesso no mesmo dia.
