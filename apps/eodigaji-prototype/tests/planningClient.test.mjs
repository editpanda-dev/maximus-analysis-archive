import test from 'node:test'
import assert from 'node:assert/strict'
import { createBrowseClient } from '../src/planningClient.ts'

test('place browsing is lazy, deduplicated and never triggers route lookup',async()=>{
  const calls=[]
  const fetcher=async(url,options)=>{calls.push({url,options});return {ok:true,json:async()=>({places:[{place_name:'내부 점포'}]})}}
  const client=createBrowseClient('https://api.example',{purposes:['food','cafe']},fetcher)
  assert.equal(calls.length,0)
  await Promise.all([client.places('A'),client.places('A')])
  await client.places('A')
  assert.equal(calls.length,1)
  assert.equal(calls[0].url,'https://api.example/v1/areas/A/places')
  assert.deepEqual(JSON.parse(calls[0].options.body).purposes,['food','cafe'])
})

test('failed place query can be retried without permanently caching failure',async()=>{
  let count=0
  const client=createBrowseClient('/api',{},async()=>({ok:++count>1,status:503,json:async()=>({places:[]})}))
  await assert.rejects(client.places('A'))
  assert.deepEqual(await client.places('A'),[])
  assert.equal(count,2)
})

test('route is only requested explicitly and repeated destination lookup is deduplicated',async()=>{
  const calls=[]
  const client=createBrowseClient('/api',{},async(url)=>{calls.push(url);return {ok:true,json:async()=>({route_steps:[]})}})
  const place={place_name:'가게',destination_latitude:37.59,destination_longitude:127.05}
  await Promise.all([client.route('A',place),client.route('A',place)])
  assert.deepEqual(calls,['/api/v1/route'])
})
