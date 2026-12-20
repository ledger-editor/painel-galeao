# Expansão OSINT adotada (20/12/2026)

Plano de 9 fontes abertas avaliado e adotado. Estado:

## Implementado e no ar
- **7. Pistas ao vivo** — METAR oficial NOAA AWC (SBGL/SBRJ/SBJR/SBSC/SBAF) via
  `scripts/coletar_wx.py` → `data/wx_rj.json`; vento de proa/cruzado por cabeceira,
  cabeceira favorecida, semáforo VFR/IFR e contagem de SIGMETs da FIR.
- **5. Alertas INMET** — `scripts/coletar_inmet.py` → `data/alertas_inmet_rj.json`;
  polígonos oficiais que cobrem a região do Rio desenhados no mapa.
  (Pluviômetros Alerta Rio: pendente, fonte exige raspagem do portal.)
- **6. Ar e névoa seca** — Open-Meteo Air Quality (CAMS) direto no navegador:
  AQI, PM2.5 e AOD em 6 pontos da região. (Focos NASA FIRMS: pendente de MAP_KEY.)
- **8. Perfil vertical** — níveis de pressão Open-Meteo direto no navegador,
  com detecção de cisalhamento entre camadas.
- **9. Clima espacial** — NOAA SWPC (Kp e escala G) direto no navegador, chip no topo.
- **2. ANAC** — `scripts/coletar_anac.py`: índice RAB por matrícula
  (`data/rab_index.json`, dossiê ao clicar em avião brasileiro) e pontualidade
  VRA de SBGL/SBRJ por companhia (`data/vra_rio.json`).

## Pendente de chave gratuita (cadastro do dono)
- **1. NOTAMs** — API AISWEB/DECEA (apiKey/apiPass, aprovação do DECEA).
  Filtro obrigatório: descartar NOTAM náutico (EMBARCACAO, PLATAFORMA, FPSO).
- **3. Espaço aéreo** — OpenAIP (chave gratuita) + OurAirports (sem chave):
  camada TMA/CTR e painel de frequências "sintonize agora (só escuta)".
- **6b. Focos de calor** — NASA FIRMS MAP_KEY gratuita.
- **4. Raios GOES-19 GLM** — sem chave, mas esforço alto (NetCDF4 no Actions);
  imagens GeoColor/IR da CDN NOAA podem entrar direto no navegador.

## Automação
`.github/workflows/coletar.yml` coleta aviões/METAR/INMET a cada 10 min e
ANAC semanalmente. Aguarda liberação da permissão `workflow` no token para subir.
