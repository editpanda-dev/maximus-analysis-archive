let active: {id:string;base:string;district:number;place:number|null}|null=null
let observer: IntersectionObserver|null=null
let seen=new WeakSet<Element>()
let seenRanks=new Set<string>()
// 카드가 옆으로 흐르며 같은 카드가 두 번(복제본) 그려지므로 순위는 data-district-rank로 읽는다.
const cardRank=(card:Element)=>Number(card.getAttribute('data-district-rank'))||[...document.querySelectorAll('.card:not([data-clone])')].indexOf(card)+1
async function send(kind:string,district:number,place:number|null=null){
 if(!active)return
 const r=await fetch(`${active.base}/v1/feedback/events`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:crypto.randomUUID(),request_id:active.id,kind,district_rank:district,place_rank:place}),keepalive:true})
 if(!r.ok) console.error('학습 이벤트 저장 실패',r.status)
}
export function attachFeedback(id:string,base:string){
 active={id,base,district:1,place:null};seen=new WeakSet();seenRanks=new Set();observer?.disconnect()
 observer=new IntersectionObserver(entries=>{for(const e of entries){if(!e.isIntersecting||seen.has(e.target))continue;seen.add(e.target);const places=[...document.querySelectorAll('.place')];if(e.target.matches('.card')){const r=cardRank(e.target);if(!seenRanks.has('d'+r)){seenRanks.add('d'+r);void send('district_impression',r)}}else if(active)void send('place_impression',Number(e.target.getAttribute('data-district-rank'))||active.district,Number(e.target.getAttribute('data-place-rank'))||places.indexOf(e.target)+1)}},{threshold:.5})
 requestAnimationFrame(observe)
}
function observe(){document.querySelectorAll('.card,.place').forEach(e=>observer?.observe(e))}
new MutationObserver(()=>observe()).observe(document.documentElement,{childList:true,subtree:true})
document.addEventListener('click',e=>{
 if(!active||!(e.target instanceof Element))return
 const card=e.target.closest('.card'),place=e.target.closest('.place'),map=e.target.closest('.map-link')
 if(card){active.district=cardRank(card);active.place=null;void send('district_click',active.district)}
 if(place){active.place=Number(place.getAttribute('data-place-rank'))||[...document.querySelectorAll('.place')].indexOf(place)+1;active.district=Number(place.getAttribute('data-district-rank'))||active.district;void send('place_click',active.district,active.place)}
 if(map){
  const districtRank=Number(map.getAttribute('data-district-rank'))||active.district
  const placeRank=Number(map.getAttribute('data-place-rank'))||active.place
  if(placeRank)void send('map_open',districtRank,placeRank)
 }
})
export function stopFeedback(){active=null;observer?.disconnect()}
export function activeRequestId(){return active?.id??null}
