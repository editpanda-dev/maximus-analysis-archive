import { activeRequestId, attachFeedback, stopFeedback } from "./feedback"
import { fetchWithLogin } from "./auth"
import { purposeOptions } from './purposeSelection'
export type Origin = {
  name: string
  latitude: number
  longitude: number
}
export type BrowsePlace = {
  location_detail?: string
  source_place_ids?: string[]
  category_name?: string
  subcategory?: string
  place_id?: string
  matched_purposes?: string[]
  review_tags?: string[]
  place_name: string
  address: string
  destination_latitude: number
  destination_longitude: number
}
export type Place = BrowsePlace & {
  expected_travel_time_seconds: number
  distance_meters: number
  route_steps: {
    instruction: string
    duration_seconds: number
    transport_mode: string
    path_coordinates?: {latitude: number; longitude: number}[]
  }[]
}
export type District = {
  area_code?: string
  area_name?: string
  membership_basis?: string
  matched_purposes?: string[]
  district_name: string
  fastest_travel_time_seconds?: number
  estimated_access_seconds?: number
  time_basis?: string
  places_loaded?: boolean
  place_count: number | null
  places: BrowsePlace[]
  recommendation_reason?: string
}
export const origins: Origin[] = [
  { name: "외대앞역", latitude: 37.5955, longitude: 127.0596 },
  { name: "회기역", latitude: 37.5897, longitude: 127.0578 },
  { name: "한국외대 서울캠퍼스", latitude: 37.5973, longitude: 127.0588 },
]
export const purposes = purposeOptions
export const apiBase = (
  import.meta.env.VITE_RECOMMENDATION_API_URL ||
  (import.meta.env.DEV ? "/api" : "")
).replace(/\/$/, "")
let feedbackSnapshotVersion = 0
export async function searchOrigins(query: string): Promise<Origin[]> {
  if (!apiBase) return origins.filter((o) => o.name.includes(query))
  const r = await fetch(
    `${apiBase}/v1/origin-search?q=${encodeURIComponent(query)}`,
    { signal: AbortSignal.timeout(10000) },
  )
  if (!r.ok)
    throw new Error(
      "출발지 검색에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.",
    )
  return (await r.json()).places
}
export async function recommendations(
  origin: Origin,
  selectedPurposes: string[],
  time: number,
): Promise<{
  districts: District[]
  demo: boolean
  notice: string
  details?: string
  live_route_enabled?: boolean
}> {
  stopFeedback()
  feedbackSnapshotVersion++
  if (!selectedPurposes.length) throw new Error('하고 싶은 것을 하나 이상 선택해 주세요.')
  if (!apiBase) return sample(selectedPurposes[0], time)
  let r: Response
  try {
    r = await fetch(`${apiBase}/v1/area-recommendations`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        origin_name: origin.name,
        origin_latitude: origin.latitude,
        origin_longitude: origin.longitude,
        purposes: selectedPurposes,
        max_travel_time_minutes: time,
      }),
      signal: AbortSignal.timeout(10000),
    })
  } catch {
    throw new Error(
      "추천 서버에 연결하지 못했습니다. API 서버 실행 상태를 확인해 주세요.",
    )
  }
  if (r.status === 429)
    throw new Error('교통 API 조회 한도를 초과했어요. 한도 복구 후 다시 이용해 주세요.')
  if (r.status === 503)
    throw new Error(
      "추천 제공자가 연결되지 않았거나 일시적으로 사용할 수 없습니다.",
    )
  if (r.status===422) {
    const issue=await r.json()
    throw new Error(typeof issue.detail==='string'?issue.detail:'출발지와 목적 조건을 확인해 주세요.')
  }
  if (!r.ok)
    throw new Error("추천을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.")
  const data = await r.json()
  if (data.grouping_unit !== 'commercial_area')
    throw new Error('상권 경계 기반 추천 응답을 확인하지 못했습니다.')
  const loggingNotice = await registerFeedbackSnapshot(origin,selectedPurposes,time,data.districts)
  return {
    districts: data.districts,
    demo: false,
    live_route_enabled: data.live_route_enabled,
    notice: `방문 목적과 이동시간을 반영한 추천 · 실시간 교통정보 아님${loggingNotice}`,
    details: `${new Date(data.queried_at).toLocaleString("ko-KR")} 조회 · ${data.model_hour}시 모형 / 기준 출발지: ${data.source_origin_name} · ${data.limitations}`,
  }
}
export async function registerFeedbackSnapshot(origin:Origin,selectedPurposes:string[],time:number,districts:District[]) {
  stopFeedback()
  const version=++feedbackSnapshotVersion
  let loggingNotice = ''
  if (localStorage.getItem("eodigaji-study-consent") === "yes") {
    try {
      let participant = localStorage.getItem("eodigaji-participant")
      if (!participant) {
        participant = crypto.randomUUID()
        localStorage.setItem("eodigaji-participant", participant)
      }
      const saved = await fetchWithLogin(`${apiBase}/v1/feedback/requests`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          participant,
          context: {
            origin_name: origin.name,
            origin_latitude: origin.latitude,
            origin_longitude: origin.longitude,
            purposes: selectedPurposes,
            max_travel_time_minutes: time,
          },
          districts,
        }),
      })
      if (!saved.ok) throw new Error("저장 실패")
      const requestId = (await saved.json()).request_id
      if (version===feedbackSnapshotVersion && localStorage.getItem("eodigaji-study-consent") === "yes")
        attachFeedback(requestId, apiBase)
    } catch {
      loggingNotice = " · 학습 기록 저장 실패"
    }
  }
  return loggingNotice
}
// 카드를 눌러 불러온 점포 목록을 지금 추천 요청에 붙인다. 새 요청을 만들지 않으므로 추천 한 번 = 요청 한 행이다.
export async function attachPlacesToSnapshot(districtRank:number,areaCode:string,places:BrowsePlace[]) {
  const id=activeRequestId()
  if (!id || localStorage.getItem("eodigaji-study-consent") !== "yes") return ''
  try {
    const r=await fetch(`${apiBase}/v1/feedback/requests/${encodeURIComponent(id)}/places`,{
      method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({district_rank:districtRank,area_code:areaCode,places}),
    })
    if (!r.ok) throw new Error("저장 실패")
    return ''
  } catch {
    return " · 학습 기록 저장 실패"
  }
}
function sample(purpose: string, time: number) {
  const names =
    purpose === "leisure"
      ? ["이문동", "회기동", "청량리동"]
      : purpose === "food"
        ? ["회기동", "용신동", "이문동"]
        : ["이문동", "회기동", "전농동"]
  const districts: District[] = names.map((name, i) => ({
    district_name: name,
    fastest_travel_time_seconds: (time - 8 + i * 2) * 60,
    place_count: 2,
    places: [0, 1].map((j) => ({
      place_name: `${name} ${purposes.find((p) => p.id === purpose)?.label} 공간 ${j + 1} (샘플)`,
      address: `서울 동대문구 ${name} · 예시 점포`,
      destination_latitude: 37.59 + i * 0.005,
      destination_longitude: 127.05 + i * 0.006,
      expected_travel_time_seconds: (time - 8 + i * 2 + j) * 60,
      distance_meters: 2000 + i * 1000,
      route_steps: [],
    })),
  }))
  return {
    districts,
    demo: true,
    notice:
      "인터랙션을 확인하는 샘플입니다. 동네 순위·점포·이동시간은 실제 추천이 아닙니다.",
  }
}
