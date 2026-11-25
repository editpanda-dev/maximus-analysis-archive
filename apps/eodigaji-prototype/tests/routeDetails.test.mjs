import test from 'node:test'
import assert from 'node:assert/strict'
import {kakaoRouteUrl,representativePlace,districtReason,routeFacts} from '../src/routeDetails.ts'

const origin={name:'한국외대 서울캠퍼스 / 정문',latitude:37.5973,longitude:127.0588}
const place={place_name:'상권 대표 장소, A',address:'서울',destination_latitude:37.585,destination_longitude:127.04,expected_travel_time_seconds:1260,distance_meters:2200,route_steps:[{instruction:'도보',transport_mode:'walking',duration_seconds:180},{instruction:'1호선',transport_mode:'transit',duration_seconds:600}]}
test('Kakao link contains both submitted endpoints in latitude-longitude order and transit mode',()=>{
 const url=kakaoRouteUrl(origin,place)
 assert.equal(url,`https://map.kakao.com/link/by/traffic/${encodeURIComponent(origin.name)},37.5973,127.0588/${encodeURIComponent(place.place_name)},37.585,127.04`)
 assert.ok(!url.includes('/link/to/'))
})
test('changing input origin changes origin endpoint',()=>assert.notEqual(kakaoRouteUrl(origin,place),kakaoRouteUrl({...origin,latitude:37.5897,name:'회기역'},place)))
test('all-walking route opens walking directions, unknown steps defaults to requested transit mode',()=>{
 assert.ok(kakaoRouteUrl(origin,{...place,route_steps:[place.route_steps[0]]}).includes('/by/walk/'))
 assert.ok(kakaoRouteUrl(origin,{...place,route_steps:[]}).includes('/by/traffic/'))
})
test('representative uses fastest actual place without mutating source candidates',()=>{
 const slow={...place,expected_travel_time_seconds:1500}
 const d={places:[slow,place]}
 assert.equal(representativePlace(d),place)
 assert.equal(d.places[0],slow)
 assert.equal(representativePlace({places:[]}),undefined)
})
test('reason distinguishes demo, backend explanation and old response fallback',()=>{
 const d={district_name:'회기동',place_count:2,fastest_travel_time_seconds:1260,places:[place]}
 assert.match(districtReason(d,origin,'카페',false),/약 21분/)
 assert.match(districtReason(d,origin,'카페',false),/2곳/)
 assert.match(districtReason(d,origin,'카페',true),/샘플/)
 assert.equal(districtReason({...d,recommendation_reason:'검증된 근거'},origin,'카페',false),'검증된 근거')
})
test('partial route metrics are explicitly counts of provided segments',()=>assert.deepEqual(routeFacts(place),{walkingMinutes:3,transitSegments:1,hasSteps:true}))
test('invalid coordinate does not generate a broken external route',()=>assert.throws(()=>kakaoRouteUrl({...origin,latitude:NaN},place)))
test('commercial title keeps administrative dong and actual area identity distinct', async () => {
  const { districtTitle } = await import('../src/routeDetails.ts')
  assert.equal(districtTitle({district_name:'회기동',area_name:'경희대학교앞',area_code:'A'}),'회기동 (경희대학교앞)')
  assert.equal(districtTitle({district_name:'회기동'}),'회기동')
})
