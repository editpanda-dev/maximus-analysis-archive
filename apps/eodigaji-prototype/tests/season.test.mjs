import test from 'node:test'
import assert from 'node:assert/strict'
import { currentSeason, seasonFor } from '../src/season.ts'
import { loadingSteps } from '../src/loadingSteps.ts'

const id=(...d)=>seasonFor(new Date(...d))?.id ?? null
test('season follows the date and shows one or none',()=>{
  assert.equal(id(2026,11,19),'exam')
  assert.equal(id(2026,11,20),'xmas')
  assert.equal(id(2026,11,25,23,59),'xmas')
  assert.equal(id(2026,11,26),null)
  assert.equal(id(2027,6,10,16,59),null)
  assert.equal(id(2027,6,10,17),'night')
  assert.equal(id(2027,2,10),null)
})
test('season in the address wins, unknown names fall back to the date',()=>{
  const spring=new Date(2027,2,10)
  assert.equal(currentSeason('?season=rain',spring).id,'rain')
  assert.equal(currentSeason('?season=toString',spring),null)
  assert.equal(currentSeason('',spring),null)
})
test('loading copy names the method used for one or several purposes',()=>{
  assert.match(loadingSteps(['식사'],30)[1].detail,/^백분위 점수화 기법/)
  assert.match(loadingSteps(['카페','식사'],30)[1].detail,/^조화평균 기법을 활용해서 카페·식사/)
  assert.match(loadingSteps(['카페'],10)[0].title,/^0–10분/)
})
