import { useEffect, useRef, useState } from "react"
import centers from "./areaCenters.json"
import { kakaoJsKey, loadKakaoMaps } from "./kakaoMaps"

// 상권 카드 사진 자리에 그 상권 중심 근처의 실제 거리 모습(카카오 로드뷰)을 띄운다.
// - 화면에 보일 때만 불러온다. 상권 중심에서 가장 가까운 로드뷰 지점을 150m → 400m 안에서 찾는다.
// - 키가 없거나, 로드뷰 지점이 없거나, 불러오지 못하면 분위기 사진을 그대로 둔다.
// - 카드 전체가 버튼이라 로드뷰는 드래그하지 않고 보기만 한다.
const centerOf = centers as unknown as Record<string, [number, number]>

export function AreaRoadview({ areaCode, fallback }: { areaCode?: string; fallback: string }) {
  const box = useRef<HTMLDivElement>(null)
  const view = useRef<HTMLDivElement>(null)
  const [state, setState] = useState<"photo" | "loading" | "roadview">("photo")
  const center = areaCode ? centerOf[areaCode] : undefined

  useEffect(() => {
    if (!kakaoJsKey || !center || !box.current || typeof IntersectionObserver !== "function") return
    let cancelled = false
    const io = new IntersectionObserver(entries => {
      if (!entries.some(e => e.isIntersecting)) return
      io.disconnect()
      setState("loading")
      loadKakaoMaps().then(kakao => {
        if (cancelled || !view.current) return
        const pos = new kakao.maps.LatLng(center[0], center[1])
        const client = new kakao.maps.RoadviewClient()
        const show = (panoId: number | null) => {
          if (cancelled || !view.current) return
          if (!panoId) { setState("photo"); return }
          const rv = new kakao.maps.Roadview(view.current)
          rv.setPanoId(panoId, pos)
          kakao.maps.event.addListener(rv, "init", () => { if (!cancelled) setState("roadview") })
        }
        client.getNearestPanoId(pos, 150, (id: number | null) => id ? show(id) : client.getNearestPanoId(pos, 400, show))
      }).catch(() => { if (!cancelled) setState("photo") })
    }, { rootMargin: "200px" })
    io.observe(box.current)
    return () => { cancelled = true; io.disconnect() }
  }, [areaCode, center])

  return (
    <div ref={box} className={`area-visual is-${state}`}>
      <img src={fallback} alt="" loading="lazy" />
      <div ref={view} className="area-roadview" aria-hidden="true" />
      <span className="image-disclaimer">{state === "roadview" ? "로드뷰 · 카카오맵" : "분위기 이미지"}</span>
    </div>
  )
}
