// Proxy gratuito (Cloudflare Worker) para as fontes ADS-B comunitárias,
// que não enviam cabeçalho CORS e por isso não podem ser lidas direto
// pelo navegador. Depois de publicar o Worker, cole a URL dele na
// constante PROXY do index.html.
//
// Publicar: dash.cloudflare.com -> Workers & Pages -> Create -> Worker,
// cole este código e faça Deploy. O plano gratuito sobra para uso pessoal.

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, OPTIONS",
};

export default {
  async fetch(request) {
    if (request.method === "OPTIONS") return new Response(null, { headers: CORS });
    const url = new URL(request.url);
    const m = url.pathname.match(/^\/v2\/point\/(-?\d+(?:\.\d+)?)\/(-?\d+(?:\.\d+)?)\/(\d+)$/);
    if (!m) return new Response("rota inválida", { status: 400, headers: CORS });
    const [, lat, lon, nm] = m;
    const fontes = [
      `https://api.airplanes.live/v2/point/${lat}/${lon}/${nm}`,
      `https://api.adsb.lol/v2/lat/${lat}/lon/${lon}/dist/${nm}`,
      `https://opendata.adsb.fi/api/v3/lat/${lat}/lon/${lon}/dist/${nm}`,
    ];
    for (const fonte of fontes) {
      try {
        const r = await fetch(fonte, { cf: { cacheTtl: 5, cacheEverything: true } });
        if (!r.ok) continue;
        const corpo = await r.text();
        const dados = JSON.parse(corpo);
        if ((dados.ac || dados.aircraft || []).length) {
          return new Response(corpo, {
            headers: { ...CORS, "Content-Type": "application/json" },
          });
        }
      } catch (e) { /* tenta a próxima fonte */ }
    }
    return new Response(JSON.stringify({ ac: [] }), {
      headers: { ...CORS, "Content-Type": "application/json" },
    });
  },
};
