import { useEffect, useState } from "react"
import { apiBase } from "./explore"
import { fetchWithLogin, getAccessToken, useUserId } from "./auth"
import { purposeOptions } from "./purposeSelection"

type AreaHit = {
  area_code: string
  area_name: string
  district_name: string
  /** 이름이 비슷한 상권(예: 외대앞역 1번/2번)을 구분하도록 서버가 함께 주는 설명 */
  roads?: string[]
  examples?: string[]
}

/** "휘경로·이문로 · 공차한국외대점, 더벤티외대역점 등" */
function hitHint(hit: AreaHit): string {
  const roads = (hit.roads ?? []).join("·")
  const examples = (hit.examples ?? []).join(", ")
  return [roads, examples && `${examples} 등`].filter(Boolean).join(" · ")
}
type Entry = { typed_text: string; area_code?: string; label: string; latitude?: number; longitude?: number }
type PlaceHit = { name: string; address: string; latitude: number; longitude: number; place_id: string }
type Resolved = { status: "inside" | "near" | "out_of_range"; distance_meters?: number; area?: { area_code: string; area_name: string; district_name: string } }
type Picked = Record<string, Entry[]>
type SavedEntry = { purpose: string | null; area_code: string | null; area_name: string | null; typed_text: string }

const PER_PURPOSE = 2
const LOCAL_KEY = "eodigaji-seeds-v2"

function participantId() {
  let id = localStorage.getItem("eodigaji-participant")
  if (!id) {
    id = crypto.randomUUID()
    localStorage.setItem("eodigaji-participant", id)
  }
  return id
}

function readLocal(): Picked {
  try {
    const value = JSON.parse(localStorage.getItem(LOCAL_KEY) || "{}")
    const picked: Picked = {}
    for (const { id } of purposeOptions)
      if (Array.isArray(value[id]))
        picked[id] = value[id]
          .filter((e: Entry) => typeof e?.typed_text === "string" && typeof e?.label === "string")
          .slice(0, PER_PURPOSE)
    return picked
  } catch {
    return {}
  }
}

const count = (picked: Picked) => Object.values(picked).reduce((n, list) => n + list.length, 0)

/** 연구 참여자에게 목적마다 자주 가는 상권을 1~2곳 입력받는다. 클릭이 없는 사용자의 개인화 출발점으로 쓴다. */
export function SeedAreas({ onSaved }: { onSaved?: () => void } = {}) {
  const userId = useUserId()
  const [picked, setPicked] = useState<Picked>(readLocal)
  const [texts, setTexts] = useState<Record<string, string>>({})
  const [active, setActive] = useState("")
  const [hits, setHits] = useState<AreaHit[]>([])
  // 목록에 없을 때: 카카오 장소 검색 결과와, 고른 장소를 상권으로 바꾼 결과 안내
  const [places, setPlaces] = useState<PlaceHit[] | null>(null)
  const [placeNote, setPlaceNote] = useState("")
  const [status, setStatus] = useState<"editing" | "saving" | "saved" | "error">(() =>
    count(readLocal()) > 0 ? "saved" : "editing",
  )

  // 로그인하면 계정에 저장해 둔 가장 최근 입력을 불러온다(다른 기기에서 저장한 것 포함).
  useEffect(() => {
    if (!apiBase || !userId) return
    let cancelled = false
    void (async () => {
      try {
        const token = await getAccessToken()
        if (!token) return
        const r = await fetch(`${apiBase}/v1/feedback/seeds/me`, { headers: { Authorization: `Bearer ${token}` } })
        if (!r.ok) return
        const entries: SavedEntry[] = (await r.json()).entries
        const next: Picked = {}
        for (const e of entries) {
          if (!e.purpose || !purposeOptions.some((p) => p.id === e.purpose)) continue
          const list = (next[e.purpose] ??= [])
          if (list.length < PER_PURPOSE)
            list.push({ typed_text: e.typed_text, area_code: e.area_code ?? undefined, label: e.area_name ?? e.typed_text })
        }
        if (cancelled || count(next) === 0) return
        setPicked(next)
        setStatus("saved")
      } catch {
        /* 불러오지 못하면 이 기기에 남은 값으로 계속한다 */
      }
    })()
    return () => {
      cancelled = true
    }
  }, [userId])

  const text = texts[active] ?? ""
  useEffect(() => {
    const q = text.trim()
    if (!apiBase || !q) {
      setHits([])
      return
    }
    const ctrl = new AbortController()
    const t = setTimeout(async () => {
      try {
        const r = await fetch(`${apiBase}/v1/areas/search?q=${encodeURIComponent(q)}&purpose=${encodeURIComponent(active)}`, { signal: ctrl.signal })
        if (r.ok) setHits((await r.json()).areas)
      } catch {
        /* 자동완성 실패 시 직접 입력만 허용 */
      }
    }, 200)
    return () => {
      clearTimeout(t)
      ctrl.abort()
    }
  }, [active, text])

  const add = (purpose: string, entry: Entry) => {
    const list = picked[purpose] ?? []
    if (list.length >= PER_PURPOSE || list.some((e) => e.label === entry.label)) return
    setPicked({ ...picked, [purpose]: [...list, entry] })
    setTexts({ ...texts, [purpose]: "" })
    setHits([])
    setPlaces(null)
  }

  // "목록에 없어요" → 장소 검색 → 고른 장소의 좌표를 가장 가까운 상권(300m 안)으로 바꾼다.
  const searchPlaces = async (q: string) => {
    setPlaceNote("")
    try {
      const r = await fetch(`${apiBase}/v1/origin-search?q=${encodeURIComponent(q)}`)
      setPlaces(r.ok ? ((await r.json()).places as PlaceHit[]).slice(0, 6) : [])
    } catch {
      setPlaces([])
    }
  }
  const pickPlace = async (purpose: string, place: PlaceHit) => {
    try {
      const r = await fetch(`${apiBase}/v1/areas/resolve?latitude=${place.latitude}&longitude=${place.longitude}`)
      if (!r.ok) throw new Error()
      const found: Resolved = await r.json()
      if (found.area) {
        add(purpose, { typed_text: place.name.slice(0, 40), area_code: found.area.area_code, label: found.area.area_name })
        setPlaceNote(`'${place.name}'을(를) ${found.area.area_name} 상권으로 넣었어요${found.status === "near" ? ` (상권에서 ${Math.round(found.distance_meters ?? 0)}m)` : ""}.`)
      } else {
        add(purpose, { typed_text: place.name.slice(0, 40), label: `${place.name} (추천 범위 밖)`, latitude: place.latitude, longitude: place.longitude })
        setPlaceNote(`'${place.name}' 근처에는 추천하는 상권이 없어요. 서비스 범위 밖이지만 취향 정보로 저장해 둘게요.`)
      }
    } catch {
      setPlaceNote("상권을 찾지 못했어요. 잠시 후 다시 시도해 주세요.")
    }
  }

  const remove = (purpose: string, entry: Entry) =>
    setPicked({ ...picked, [purpose]: (picked[purpose] ?? []).filter((e) => e !== entry) })

  const save = async () => {
    setStatus("saving")
    try {
      const entries = purposeOptions.flatMap(({ id }) =>
        (picked[id] ?? []).map(({ typed_text, area_code, latitude, longitude }) => ({ typed_text, area_code, latitude, longitude, purpose: id })),
      )
      const r = await fetchWithLogin(`${apiBase}/v1/feedback/seeds`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ participant: participantId(), entries }),
      })
      if (!r.ok) throw new Error()
      localStorage.setItem(LOCAL_KEY, JSON.stringify(picked))
      setStatus("saved")
      onSaved?.()
    } catch {
      setStatus("error")
    }
  }

  if (!apiBase) return null
  if (status === "saved")
    return (
      <div className="seed-areas">
        <p className="seed-done">자주 가는 상권을 저장했어요. 추천을 개선하는 연구에 쓰여요.</p>
        <ul className="seed-summary">
          {purposeOptions
            .filter(({ id }) => (picked[id] ?? []).length > 0)
            .map(({ id, label }) => (
              <li key={id}>
                <b>{label}</b> {(picked[id] ?? []).map((e) => e.label).join(", ")}
              </li>
            ))}
        </ul>
        <button type="button" className="seed-edit" onClick={() => setStatus("editing")}>
          고치기
        </button>
      </div>
    )

  return (
    <div className="seed-areas">
      <p className="seed-title">자주 가는 상권이나 동네를 목적별로 알려 주세요 (목적마다 최대 {PER_PURPOSE}곳, 선택)</p>
      <div className="seed-rows">
        {purposeOptions.map(({ id, label }) => {
          const list = picked[id] ?? []
          const value = texts[id] ?? ""
          return (
            <div className="seed-row" key={id}>
              <span className="seed-row-label">{label}</span>
              <div className="seed-row-body">
                {list.map((e) => (
                  <button key={e.label} type="button" className="seed-chip" aria-label={`${e.label} 지우기`} onClick={() => remove(id, e)}>
                    {e.label} ×
                  </button>
                ))}
                {list.length < PER_PURPOSE && (
                  <div className="seed-input">
                    <input
                      value={value}
                      maxLength={40}
                      aria-label={`${label} 하러 자주 가는 상권`}
                      placeholder={list.length === 0 ? "예: 경희대, 성수동카페거리" : "한 곳 더"}
                      onFocus={() => { if (active !== id) setPlaces(null); setActive(id) }}
                      onChange={(e) => {
                        setActive(id)
                        setPlaces(null)
                        setTexts({ ...texts, [id]: e.target.value })
                      }}
                      onKeyDown={(e) => {
                        if (e.key !== "Enter" || !value.trim() || e.nativeEvent.isComposing) return
                        e.preventDefault()
                        const exact = hits.find((h) => h.area_name.replace(/\s/g, "") === value.replace(/\s/g, ""))
                        add(
                          id,
                          exact
                            ? { typed_text: value.trim(), area_code: exact.area_code, label: exact.area_name }
                            : { typed_text: value.trim(), label: value.trim() },
                        )
                      }}
                    />
                    {active === id && places && (
                      <ul className="seed-hits seed-places">
                        {places.length === 0 && <li className="seed-empty">장소를 찾지 못했어요. 이름을 조금 바꿔 보세요.</li>}
                        {places.map((pl) => (
                          <li key={pl.place_id}>
                            <button type="button" onClick={() => void pickPlace(id, pl)}>
                              {pl.name} <small>{pl.address}</small>
                            </button>
                          </li>
                        ))}
                      </ul>
                    )}
                    {active === id && !places && value.trim().length >= 2 && (
                      <ul className="seed-hits">
                        {hits.map((h) => (
                          <li key={h.area_code}>
                            <button type="button" onClick={() => add(id, { typed_text: value.trim(), area_code: h.area_code, label: h.area_name })}>
                              {h.area_name} <span>{h.district_name}</span>
                              {hitHint(h) && <small>{hitHint(h)}</small>}
                            </button>
                          </li>
                        ))}
                        <li className="seed-more">
                          <button type="button" onClick={() => void searchPlaces(value.trim())}>
                            찾는 상권이 없나요? '{value.trim()}' 장소로 찾기
                          </button>
                        </li>
                      </ul>
                    )}
                  </div>
                )}
              </div>
            </div>
          )
        })}
      </div>
      <button type="button" className="seed-save" disabled={status === "saving" || count(picked) === 0} onClick={save}>
        {status === "saving" ? "저장 중" : "저장"}
      </button>
      {placeNote && <p className="seed-note">{placeNote}</p>}
      {status === "error" && <p className="seed-error">저장하지 못했어요. 잠시 후 다시 시도해 주세요.</p>}
    </div>
  )
}
