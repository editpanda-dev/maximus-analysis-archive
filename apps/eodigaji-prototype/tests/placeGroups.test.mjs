import test from 'node:test'
import assert from 'node:assert/strict'
import { groupPlacesByPurpose } from '../src/placeGroups.ts'

test('multiple purposes keep separate union lists and canonical click ranks',()=>{
  const places=[{place_name:'식당',matched_purposes:['food']},{place_name:'카페',matched_purposes:['cafe']},{place_name:'복합점포',matched_purposes:['food','cafe']}]
  const groups=groupPlacesByPurpose(places,['food','cafe'])
  assert.deepEqual(groups.map(g=>[g.purpose,g.entries.map(e=>[e.place.place_name,e.rank])]),[
    ['food',[['식당',1],['복합점포',3]]],['cafe',[['카페',2],['복합점포',3]]],
  ])
})
test('empty purpose is retained without relabeling unclassified places as matches',()=>{
  assert.deepEqual(groupPlacesByPurpose([{place_name:'분류없음'}],['food','cafe']).map(g=>[g.purpose,g.entries.length]),[['food',0],['cafe',0]])
})
