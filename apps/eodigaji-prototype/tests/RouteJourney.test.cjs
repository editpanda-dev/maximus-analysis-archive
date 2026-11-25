const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { createRequire } = require('node:module')
const base = path.resolve(__dirname, '..')
const localRequire = createRequire(`${base}/package.json`)
const ts = localRequire('typescript')
const React = localRequire('react')
const { renderToStaticMarkup } = localRequire('react-dom/server')
const cache = new Map()

function loadModule(filename) {
  if (cache.has(filename)) return cache.get(filename).exports
  const module = { exports: {} }
  cache.set(filename, module)
  const source = fs.readFileSync(filename, 'utf8')
  const code = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2020 },
  }).outputText
  const requireModule = (name) => {
    if (name.endsWith('.css')) return {}
    if (!name.startsWith('.')) return localRequire(name)
    const candidate = path.resolve(path.dirname(filename), name)
    return loadModule(['.tsx', '.ts', ''].map((ext) => candidate + ext).find((file) => fs.existsSync(file)))
  }
  new Function('require', 'module', 'exports', code)(requireModule, module, module.exports)
  return module.exports
}

const filename = `${base}/src/RouteJourney.tsx`
const origin = { name: '출발 / 정문', latitude: 37.5973, longitude: 127.0588 }
const place = {
  place_name: '실제 대표 장소', address: '서울 동대문구 회기동',
  destination_latitude: 37.585, destination_longitude: 127.04,
  expected_travel_time_seconds: 1260, distance_meters: 2200,
  route_steps: [
    { instruction: '회기역 방향으로 걸어요', transport_mode: 'walking', duration_seconds: 180 },
    { instruction: '제공된 교통 안내 그대로', transport_mode: 'transit', duration_seconds: 600 },
  ],
}
const props = { origin, place, districtName: '회기동', demo: false, representative: true, districtRank: 2, placeRank: 1 }
const render = (overrides = {}) => {
  const { RouteJourney } = loadModule(filename)
  return renderToStaticMarkup(React.createElement(RouteJourney, { ...props, ...overrides }))
}

test('renders the current actual endpoint, supplied instructions, and provided-segment metrics', () => {
  const html = render()
  assert.match(html, /출발 \/ 정문/)
  assert.match(html, /회기동/)
  assert.match(html, /실제 대표 장소/)
  assert.match(html, /행정동.*대표 장소/)
  assert.match(html, /중심점/)
  assert.match(html, /회기역 방향으로 걸어요/)
  assert.match(html, /제공된 교통 안내 그대로/)
  assert.match(html, /제공된 대중교통/)
  assert.match(html, /환승 횟수/)
  assert.match(html, /data-district-rank="2"/)
  assert.match(html, /data-place-rank="1"/)
  assert.match(html, /https:\/\/map.kakao.com\/link\/by\/traffic\//)
})

test('a repeated render follows changed origin and selected place without stale directions', () => {
  render()
  const html = render({
    origin: { name: '새 출발지', latitude: 37.55, longitude: 127.1 },
    place: { ...place, place_name: '다른 선택 장소', destination_latitude: 37.57 },
    representative: false,
  })
  assert.match(html, /새 출발지/)
  assert.match(html, /다른 선택 장소/)
  assert.doesNotMatch(html, /실제 대표 장소/)
  assert.match(html, /37.55,127.1/)
  assert.match(html, /37.57,127.04/)
})

test('demo is explicitly API-required and never navigates to invented fixtures', () => {
  const html = render({ demo: true })
  assert.match(html, /샘플/)
  assert.match(html, /API/)
  assert.match(html, /aria-disabled="true"/)
  assert.doesNotMatch(html, /href="https:\/\/map.kakao.com/)
  assert.doesNotMatch(html, /경로 개요/)
})

test('never draws an incomplete line-only map even when partial coordinates exist', () => {
  assert.doesNotMatch(render(), /경로 개요/)
  const withPath = {
    ...place,
    route_steps: [{
      ...place.route_steps[0],
      path_coordinates: [
        { latitude: 37.5973, longitude: 127.0588 },
        { latitude: 37.595, longitude: 127.05 },
        { latitude: 37.585, longitude: 127.04 },
      ],
    }],
  }
  const html = render({ place: withPath })
  assert.doesNotMatch(html, /경로 개요|polyline|배경지도 생략/)
  assert.match(html, /카카오맵에서/)
  assert.doesNotMatch(render({ place: withPath, demo: true }), /경로 개요/)
})

test('empty instructions never invent transit or fare details', () => {
  const html = render({ place: { ...place, route_steps: [] } })
  assert.match(html, /구간별 경로/)
  assert.doesNotMatch(html, /제공된 대중교통/)
  assert.doesNotMatch(html, /0회 환승/)
  assert.doesNotMatch(html, /[0-9,]+원/)
})

