// Shared measuring code: where places sit on the picture, how cloudy each one is, and when Sentinel-2 comes over.
import jpeg from 'jpeg-js'
import * as sat from 'satellite.js'

/** The picture's box in web-mercator metres (EPSG:3857), 2:3. */
export const BOX = { w: -930000, s: 6390000, e: 230000, n: 8130000 }
export const PLACES = [
  { id: 'inverness', name: 'Inverness', lat: 57.478, lon: -4.225 },
  { id: 'glasgow', name: 'Glasgow', lat: 55.861, lon: -4.251 },
  { id: 'belfast', name: 'Belfast', lat: 54.597, lon: -5.93 },
  { id: 'newcastle', name: 'Newcastle', lat: 54.978, lon: -1.618 },
  { id: 'manchester', name: 'Manchester', lat: 53.481, lon: -2.242 },
  { id: 'norwich', name: 'Norwich', lat: 52.63, lon: 1.297 },
  { id: 'cardiff', name: 'Cardiff', lat: 51.482, lon: -3.179 },
  { id: 'london', name: 'London', lat: 51.509, lon: -0.126 },
]
const R = 6378137, rad = Math.PI / 180
/** Position on the picture, 0..1 from the top left. */
export function project(lat, lon) {
  const x = R * lon * rad, y = R * Math.log(Math.tan(Math.PI / 4 + (lat * rad) / 2))
  return [(x - BOX.w) / (BOX.e - BOX.w), (BOX.n - y) / (BOX.n - BOX.s)]
}
/** Darkest channel above which a pixel reads as cloud, per source: Meteosat's land is paler than NASA's. */
export const THRESH = { meteosat: 122, nasa: 95 }
/** Share of cloud within ~15 km of each place (0..1), or null where the picture has no data. */
export function measure(buf, source) {
  const im = jpeg.decode(buf, { useTArray: true, maxMemoryUsageInMB: 512 }), out = {}
  const r = Math.round(im.width * 0.0225)
  for (const p of PLACES) {
    const [u, v] = project(p.lat, p.lon), cx = Math.round(u * im.width), cy = Math.round(v * im.height)
    let n = 0, cloud = 0, black = 0
    for (let y = cy - r; y <= cy + r; y++) for (let x = cx - r; x <= cx + r; x++) {
      if ((x - cx) ** 2 + (y - cy) ** 2 > r * r || x < 0 || y < 0 || x >= im.width || y >= im.height) continue
      const i = (y * im.width + x) * 4, m = Math.min(im.data[i], im.data[i + 1], im.data[i + 2])
      n++; if (m > THRESH[source]) cloud++
      if (Math.max(im.data[i], im.data[i + 1], im.data[i + 2]) < 6) black++
    }
    out[p.id] = !n || black / n > 0.5 ? null : Math.round((cloud / n) * 100) / 100
  }
  return out
}
/** Cloud share to magnet: 0 clear, 1 mixed, 2 cloudy. */
export const magnet = (c) => (c === null ? null : c < 0.25 ? 0 : c < 0.75 ? 1 : 2)
/** Met Office significant weather code to magnet. Rain, snow and thunder "showers" by day have breaks; the rest do not. */
export function codeToMagnet(code) {
  if (code === 0 || code === 1) return 0
  if ([2, 3, 9, 10, 13, 14, 16, 17, 19, 20, 22, 23, 25, 26, 28, 29].includes(code)) return 1
  if ([5, 6, 7, 8, 11, 12, 15, 18, 21, 24, 27, 30].includes(code)) return 2
  return null
}
/** Daylight passes whose 290 km swath covers the place. `elements`: CelesTrak OMM records. */
export function passes(elements, lat, lon, from, days) {
  const Re = 6371, g = [Math.cos(lat * rad) * Math.cos(lon * rad), Math.cos(lat * rad) * Math.sin(lon * rad), Math.sin(lat * rad)]
  const found = []
  for (const o of elements) {
    const rec = sat.json2satrec(o)
    const dist = (t) => {
      const d = new Date(t), pv = sat.propagate(rec, d)
      if (!pv?.position) return Infinity
      const q = sat.eciToGeodetic(pv.position, sat.gstime(d)), a = q.latitude, b = q.longitude
      return Re * Math.acos(Math.min(1, g[0] * Math.cos(a) * Math.cos(b) + g[1] * Math.cos(a) * Math.sin(b) + g[2] * Math.sin(a)))
    }
    let a = Infinity, b = Infinity
    for (let t = from; t < from + days * 864e5; t += 30000) {
      const c = dist(t)
      if (b < a && b <= c && b < 400) {
        let lo = t - 60000, hi = t
        for (let k = 0; k < 24; k++) { const m1 = lo + (hi - lo) / 3, m2 = hi - (hi - lo) / 3; dist(m1) < dist(m2) ? (hi = m2) : (lo = m1) }
        const m = (lo + hi) / 2, km = dist(m), h = new Date(m).getUTCHours()
        if (km <= 145 && h >= 8 && h < 15) found.push({ sat: o.OBJECT_NAME.replace(/^SENTINEL/i, 'Sentinel'), t: new Date(m).toISOString().slice(0, 16) + 'Z', km: Math.round(km) })
      }
      a = b; b = c
    }
  }
  return found.sort((x, y) => x.t.localeCompare(y.t))
}
/** The teletext picture: 48 x 72 blocks, 1 = cloud, packed four to a hex digit. */
export function mosaic(buf, source) {
  const im = jpeg.decode(buf, { useTArray: true, maxMemoryUsageInMB: 512 }), W = 48, H = 72
  let bits = ''
  for (let r = 0; r < H; r++) for (let c = 0; c < W; c++) {
    let n = 0, k = 0
    for (let y = Math.floor((r * im.height) / H); y < Math.floor(((r + 1) * im.height) / H); y += 2)
      for (let x = Math.floor((c * im.width) / W); x < Math.floor(((c + 1) * im.width) / W); x += 2) {
        const i = (y * im.width + x) * 4
        n++; if (Math.min(im.data[i], im.data[i + 1], im.data[i + 2]) > THRESH[source]) k++
      }
    bits += k / n > 0.5 ? 1 : 0
  }
  return bits.match(/.{4}/g).map((b) => parseInt(b, 2).toString(16)).join('')
}
export const day = (buf, date, source) => ({ date, img: `img/${date}.jpg`, source, cloud: measure(buf, source), blocks: mosaic(buf, source) })
export const placeList = () => PLACES.map((p) => { const [x, y] = project(p.lat, p.lon); return { id: p.id, name: p.name, x: +x.toFixed(4), y: +y.toFixed(4) } })
export const addDays = (d, n) => new Date(Date.parse(d + 'T00:00Z') + n * 864e5).toISOString().slice(0, 10)
