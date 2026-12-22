/**
 * The daily job (.github/workflows/daily.yml). Once a day it asks for:
 *   - one midday Meteosat picture of Britain from EUMETSAT (one request a day; visitors only ever read our copy)
 *   - the Sentinel-2 orbits from CelesTrak (at most once a day; it asks for no more than one every 2 hours)
 *   - tomorrow's midday forecast for each place from the Met Office, if METOFFICE_API_KEY is set (8 requests)
 * and writes site/data/state.json and site/img/<date>.jpg. A part that fails keeps yesterday's answer; a missing
 * picture fails the run, so the next scheduled run tries again.
 */
import { readFileSync, writeFileSync, rmSync, existsSync } from 'node:fs'
import { BOX, PLACES, addDays, codeToMagnet, day, passes, placeList } from './lib.mjs'

const env = process.env, ROOT = env.SITE_DIR ?? new URL('../site/', import.meta.url).pathname
const EUM = env.EUMETSAT_URL ?? 'https://view.eumetsat.int/geoserver/wms'
const CEL = env.CELESTRAK_URL ?? 'https://celestrak.org/NORAD/elements/gp.php'
const MET = env.METOFFICE_URL ?? 'https://data.hub.api.metoffice.gov.uk/sitespecific/v0/point/hourly'
const KEEP = 30, now = env.NOW ? new Date(env.NOW) : new Date()
const today = now.toISOString().slice(0, 10), statePath = ROOT + 'data/state.json'
const state = JSON.parse(readFileSync(statePath, 'utf8'))
const have = state.days.some((d) => d.date === (now.getUTCHours() * 60 + now.getUTCMinutes() >= 745 ? today : addDays(today, -1)))
const nextDay = addDays(now.getUTCHours() * 60 + now.getUTCMinutes() >= 745 ? today : addDays(today, -1), 1)
if (state.live && have && state.passesFetched === today && (!env.METOFFICE_API_KEY || state.forecasts?.[nextDay])) {
  console.log('Everything is up to date.')
  process.exit(0)
}
const get = async (url, headers = {}) => {
  const r = await fetch(url, { headers: { 'user-agent': 'fair-to-middling daily job', ...headers }, signal: AbortSignal.timeout(60000) })
  if (!r.ok) throw new Error(`${r.status} from ${new URL(url).host}`)
  return r
}

async function picture(date) {
  const q = new URLSearchParams({
    service: 'WMS', version: '1.3.0', request: 'GetMap', layers: 'mtg_fd:rgb_geocolour', styles: '', format: 'image/jpeg',
    crs: 'EPSG:3857', bbox: [BOX.w, BOX.s, BOX.e, BOX.n].join(), width: 800, height: 1200, bgcolor: '0x000000', time: `${date}T12:00:00.000Z`,
  })
  const r = await get(`${EUM}?${q}`)
  if (!/image\/jpeg/.test(r.headers.get('content-type') ?? '')) throw new Error(`no picture for ${date} yet`)
  const buf = Buffer.from(await r.arrayBuffer()), d = day(buf, date, 'meteosat')
  if (Object.values(d.cloud).some((c) => c === null)) throw new Error(`the picture for ${date} has gaps`)
  writeFileSync(`${ROOT}img/${date}.jpg`, buf)
  return d
}
async function forecast(date) {
  const out = {}
  for (const p of PLACES) {
    const q = new URLSearchParams({ latitude: p.lat, longitude: p.lon, excludeParameterMetadata: 'true' })
    const j = await (await get(`${MET}?${q}`, { apikey: env.METOFFICE_API_KEY, accept: 'application/json' })).json()
    const noon = j.features[0].properties.timeSeries.find((s) => s.time.startsWith(`${date}T12:00`))
    if (!noon) throw new Error(`no midday forecast for ${p.name}`)
    out[p.id] = codeToMagnet(noon.significantWeatherCode)
  }
  return out
}
const attempt = async (what, fn) => { try { return await fn() } catch (e) { console.warn(`${what}: ${e.message}`) } }

// The picture is taken at 12:00 UTC and published about half an hour later.
const target = now.getUTCHours() * 60 + now.getUTCMinutes() >= 745 ? today : addDays(today, -1)
let missing = false
for (const date of [addDays(target, -1), target]) {
  if (state.days.some((d) => d.date === date)) continue
  const d = await attempt('picture', () => picture(date))
  if (d) state.days.push(d); else if (date === target) missing = true
}
state.days.sort((a, b) => a.date.localeCompare(b.date))
const old = state.days.filter((d) => !d.keep)
for (const d of old.slice(0, Math.max(0, old.length - KEEP))) {
  state.days.splice(state.days.indexOf(d), 1)
  if (existsSync(ROOT + d.img)) rmSync(ROOT + d.img)
}
state.forecasts ??= {}
// A forecast is kept as first issued, so the Met Office is marked on the same day's notice as the player.
const next = addDays(target, 1)
if (env.METOFFICE_API_KEY && !state.forecasts[next] && now < new Date(`${next}T12:00Z`)) {
  const f = await attempt('Met Office', () => forecast(next))
  if (f) state.forecasts[next] = f
}
for (const d of Object.keys(state.forecasts)) if (d < addDays(today, -KEEP)) delete state.forecasts[d]
if (state.passesFetched !== today) {
  const p = await attempt('orbits', async () => {
    const all = await (await get(`${CEL}?NAME=SENTINEL-2&FORMAT=json`)).json()
    const s2 = all.filter((o) => /^SENTINEL-2[A-D]$/.test(o.OBJECT_NAME))
    if (!s2.length) throw new Error('no Sentinel-2 in the answer')
    return passes(s2, 51.509, -0.126, now.getTime(), 12)
  })
  if (p) { state.passes = p; state.passesFetched = today }
}
Object.assign(state, { live: true, updated: now.toISOString(), places: placeList() })
writeFileSync(statePath, JSON.stringify(state))
console.log(`days to ${state.days.at(-1)?.date}, forecast ${state.forecasts[next] ? 'yes' : 'no'}, passes ${state.passes.length}`)
if (missing) { console.error(`No picture for ${target} yet: the next run will ask again.`); process.exitCode = 1 }
