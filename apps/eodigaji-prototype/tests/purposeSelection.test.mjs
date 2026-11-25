import test from 'node:test'
import assert from 'node:assert/strict'
import { togglePurpose, purposeLabel, purposeOptions } from '../src/purposeSelection.ts'

test('five data-aligned purposes exclude invented date and split culture/rest',()=>{
  assert.deepEqual(purposeOptions.map(p=>p.id),['cafe','food','study','leisure','shopping'])
})
test('toggle selects multiple and deselects without mutating a result snapshot',()=>{
  const before=['cafe']
  const two=togglePurpose(before,'food')
  assert.deepEqual(two,['cafe','food'])
  assert.deepEqual(before,['cafe'])
  assert.deepEqual(togglePurpose(two,'cafe'),['food'])
  assert.deepEqual(togglePurpose(['food'],'food'),[])
  assert.equal(purposeLabel(two),'카페 + 식사')
})
