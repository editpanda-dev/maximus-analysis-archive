import type {District,Origin,Place,BrowsePlace} from './explore'

export function isRoutedPlace(p: BrowsePlace): p is Place {
  return 'route_steps' in p && 'expected_travel_time_seconds' in p
}

export function districtTravelSeconds(d:District):number {
  return d.estimated_access_seconds ?? d.fastest_travel_time_seconds ?? NaN
}

export function districtTitle(d: Pick<District, 'district_name'|'area_name'>): string {
  return d.area_name ? `${d.district_name} (${d.area_name})` : d.district_name
}

export function representativePlace(district:District):Place|undefined {
  return district.places.filter(isRoutedPlace).reduce<Place|undefined>((best,p)=>!best||p.expected_travel_time_seconds<best.expected_travel_time_seconds?p:best,undefined)
}

export function routeMode(place:BrowsePlace):'walk'|'traffic' {
  return isRoutedPlace(place)&&place.route_steps.length>0&&place.route_steps.every(s=>s.transport_mode==='walking')?'walk':'traffic'
}

export function kakaoRouteUrl(origin:Origin,place:BrowsePlace):string {
  const coords=[origin.latitude,origin.longitude,place.destination_latitude,place.destination_longitude]
  if(!coords.every(Number.isFinite))throw new Error('길찾기 좌표를 확인해 주세요.')
  const point=(name:string,latitude:number,longitude:number)=>`${encodeURIComponent(name)},${latitude},${longitude}`
  return `https://map.kakao.com/link/by/${routeMode(place)}/${point(origin.name,origin.latitude,origin.longitude)}/${point(place.place_name,place.destination_latitude,place.destination_longitude)}`
}

export function districtReason(d:District,origin:Origin,purposeLabel:string,demo:boolean):string {
  const minutes=Math.ceil(districtTravelSeconds(d)/60)
  if(demo)return `샘플 기준 약 ${minutes}분 이동해 ${purposeLabel} 공간 ${d.place_count}곳을 둘러보는 예시 동네예요.`
  if(d.recommendation_reason?.trim())return d.recommendation_reason
  return `${origin.name}에서 대표 장소까지 약 ${minutes}분이며, ${purposeLabel} 검색 후보 중 이동시간 조건을 충족한 장소 ${d.place_count}곳이 있어요.`
}

export function routeFacts(place:Place){
 const walking=place.route_steps.filter(s=>s.transport_mode==='walking').reduce((sum,s)=>sum+s.duration_seconds,0)
 return {walkingMinutes:Math.ceil(walking/60),transitSegments:place.route_steps.filter(s=>s.transport_mode==='transit').length,hasSteps:place.route_steps.length>0}
}
