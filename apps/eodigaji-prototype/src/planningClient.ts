// A screen-scoped in-flight/result memo, not a persistent provider-data cache.
export function createBrowseClient(base:string,context:Record<string,unknown>,fetcher:typeof fetch=fetch) {
  const requests=new Map<string,Promise<any>>()
  function post(path:string,extra:Record<string,unknown>) {
    const key=JSON.stringify([path,extra])
    if(!requests.has(key)) {
      const pending=fetcher(base+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...context,...extra}),signal:AbortSignal.timeout(20000)})
        .then(async r=>{
          if(!r.ok) {
            if(r.status===429)throw new Error('API 조회 한도를 초과했어요. 카카오맵에서 길을 확인해 주세요.')
            if(r.status===503)throw new Error('상세 조회가 비활성 상태이거나 잠시 사용할 수 없어요. 카카오맵 길찾기를 이용해 주세요.')
            throw new Error('상세 정보를 불러오지 못했어요.')
          }
          return r.json()
        }).catch(error=>{requests.delete(key);throw error})
      requests.set(key,pending)
    }
    return requests.get(key)!
  }
  return {
    places:(code:string)=>post(`/v1/areas/${encodeURIComponent(code)}/places`,{}).then(data=>data.places),
    route:(code:string,place:{place_name:string;destination_latitude:number;destination_longitude:number})=>post('/v1/route',{area_code:code,place_name:place.place_name,destination_latitude:place.destination_latitude,destination_longitude:place.destination_longitude}),
  }
}
