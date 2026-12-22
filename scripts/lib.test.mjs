import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { codeToMagnet, magnet, measure, passes, placeList } from './lib.mjs'
const pic = (d) => readFileSync(new URL(`../site/img/${d}.jpg`, import.meta.url))
test('reads the clear day and the cloudy day', () => {
  const a = measure(pic('2026-11-16'), 'nasa'), b = measure(pic('2026-11-17'), 'nasa')
  assert.equal(magnet(a.london), 0); assert.equal(magnet(a.belfast), 2); assert.equal(magnet(b.glasgow), 2)
})
test('cities sit on the picture', () => placeList().forEach((p) => assert.ok(p.x > 0 && p.x < 1 && p.y > 0 && p.y < 1)))
test('weather codes', () => { assert.equal(codeToMagnet(1), 0); assert.equal(codeToMagnet(3), 1); assert.equal(codeToMagnet(8), 2); assert.equal(codeToMagnet(-1), null) })
test('Sentinel-2 passes over London match the published ones', () => {
  const s2 = JSON.parse(readFileSync(new URL('./sentinel2.fixture.json', import.meta.url)))
  assert.deepEqual(passes(s2, 51.509, -0.126, Date.parse('2026-12-15T12:00Z'), 7).map((p) => p.t.slice(5)), ['12-16T11:16Z', '12-18T11:06Z', '12-20T11:06Z', '12-21T11:16Z'])
})
