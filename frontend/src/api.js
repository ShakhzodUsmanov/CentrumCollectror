async function asJson(resp) {
  const data = await resp.json();
  if (!resp.ok || data.error) {
    throw new Error(data.error || `Error ${resp.status}`);
  }
  return data;
}

let _airportsPromise = null;

export async function getAirports() {
  if (!_airportsPromise) {
    _airportsPromise = fetch('/api/airports')
      .then((resp) => {
        if (!resp.ok) throw new Error(`Error ${resp.status}`);
        return resp.json();
      })
      .catch((e) => {
        _airportsPromise = null;
        throw e;
      });
  }
  return _airportsPromise;
}

export async function getStoredRoutes() {
  const resp = await fetch('/api/stored/routes');
  return asJson(resp);
}

export async function getStoredData(origin, destination) {
  const resp = await fetch(`/api/stored/data/${origin}/${destination}`);
  return asJson(resp);
}

export function storedExportUrl(origin, destination) {
  return `/api/stored/export/${origin}/${destination}`;
}

export async function startSearch({ origin, destination, date_from, date_to }) {
  const resp = await fetch('/api/search', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ origin, destination, date_from, date_to }),
  });
  return asJson(resp);
}

export function subscribeProgress(jobId, onEvent, onError) {
  const source = new EventSource(`/api/progress/${jobId}`);
  source.onmessage = (e) => onEvent(JSON.parse(e.data));
  source.onerror = () => onError && onError();
  return () => source.close();
}

export async function getResults(jobId) {
  const resp = await fetch(`/api/results/${jobId}`);
  return asJson(resp);
}

export function liveExportUrl(jobId) {
  return `/api/export/${jobId}`;
}

export async function getStatsOverview() {
  return asJson(await fetch('/api/stats/overview'));
}

export async function getRouteStats(origin, destination) {
  return asJson(await fetch(`/api/stats/route/${origin}/${destination}`));
}

// Connecting (transit) routes — directional origin → hub → destination.

export async function getTransitRoutes() {
  return asJson(await fetch('/api/transit/routes'));
}

export async function getTransitOverview() {
  return asJson(await fetch('/api/stats/transit/overview'));
}

export async function getTransitRouteStats(origin, destination) {
  return asJson(await fetch(`/api/stats/transit/route/${origin}/${destination}`));
}

export function transitExportUrl(origin, destination) {
  return `/api/transit/export/${origin}/${destination}`;
}

// Russia tab — competitor comparison, proxied from the local price_monitor
// app via /api/russia/* (the browser never talks to price_monitor directly).

// Like asJson, but keeps the backend's `offline` flag (price_monitor not
// running) on the thrown error so the tab can show a dedicated state.
async function russiaJson(resp) {
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok || data.error) {
    const err = new Error(data.error || `Error ${resp.status}`);
    err.offline = Boolean(data.offline);
    throw err;
  }
  return data;
}

export async function getRussiaRuns() {
  return russiaJson(await fetch('/api/russia/runs'));
}

// fare: 'min' (cheapest tariff, default) or 'baggage' (tariffs that include
// checked baggage only). Baggage prices only exist in collections run after
// 2026-07-17 — older runs come back empty in that mode, not an error.
export async function getRussiaDashboard(runId, fare = 'min') {
  const params = new URLSearchParams({ fare });
  if (runId) params.set('run_id', runId);
  return russiaJson(await fetch(`/api/russia/dashboard?${params}`));
}

export async function getRussiaRoute(route, runId, fare = 'min') {
  const params = new URLSearchParams({ fare });
  if (runId) params.set('run_id', runId);
  return russiaJson(await fetch(`/api/russia/route/${route}?${params}`));
}

export async function getRussiaHistory(route, departure, fare = 'min') {
  const params = new URLSearchParams({ fare });
  if (departure) params.set('departure', departure);
  return russiaJson(await fetch(`/api/russia/history/${route}?${params}`));
}
