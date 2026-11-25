import type { Origin, Place } from "./explore"
import { kakaoRouteUrl, routeFacts, routeMode } from "./routeDetails"
import { Icon } from "./ui"
import "./RouteJourney.css"

type RouteJourneyProps = {
  origin: Origin
  place: Place
  districtName: string
  areaName?: string
  demo: boolean
  representative: boolean
  districtRank: number
  placeRank: number
}

function duration(seconds: number) {
  return Number.isFinite(seconds) && seconds >= 0
    ? `${Math.ceil(seconds / 60)}분`
    : "시간 미제공"
}

function distance(meters: number) {
  if (!Number.isFinite(meters) || meters < 0) return "거리 미제공"
  return meters < 1000
    ? `${Math.round(meters).toLocaleString("ko-KR")}m`
    : `${(meters / 1000).toLocaleString("ko-KR", { maximumFractionDigits: 1 })}km`
}

export function RouteJourney({
  origin,
  place,
  districtName,
  areaName,
  demo,
  representative,
  districtRank,
  placeRank,
}: RouteJourneyProps) {
  const facts = routeFacts(place)
  const mode = routeMode(place)
  const hasWalking = place.route_steps.some((step) => step.transport_mode === "walking")
  const validEndpoints = [origin.latitude, origin.longitude, place.destination_latitude, place.destination_longitude].every(Number.isFinite)
  const directionsUrl = !demo && validEndpoints ? kakaoRouteUrl(origin, place) : null

  return (
    <section
      className="route-journey"
      aria-label={`${origin.name}에서 ${districtName} ${place.place_name}까지 이동 안내`}
      data-district-rank={districtRank}
      data-place-rank={placeRank}
    >
      <div className="journey-heading">
        <span className="journey-heading-icon"><Icon name={mode === "walk" ? "walk" : "train"} size={18} /></span>
        <h4>{demo ? "이동 안내 미리보기" : "동네까지, 이렇게 가요"}</h4>
        <span className={`journey-status${demo ? " is-sample" : ""}`}>{demo ? "샘플" : "예상 경로"}</span>
      </div>

      <div className="journey-endpoints">
        <div className="journey-endpoint">
          <span className="journey-point is-origin" aria-hidden="true" />
          <div><span className="journey-label">출발</span><strong>{origin.name}</strong></div>
        </div>
        <div className="journey-endpoint">
          <span className="journey-point is-destination"><Icon name="pin" size={16} /></span>
          <div>
            <span className="journey-label">도착 · {districtName}</span>
            <strong>{place.place_name}</strong>
            <span className="journey-address">{place.address}</span>
          </div>
        </div>
      </div>

      <div className="journey-destination-note">
        <span>{representative ? areaName ? "상권 내 대표 점포 기준" : "동네 대표 장소 기준" : "선택한 장소 기준"}</span>
        <p>{demo
          ? "행정동 중심점이 아닌 대표 장소를 목적지로 삼는 화면 예시예요."
          : areaName
            ? `${areaName} 경계 안의 실제 점포까지 안내해요. 행정동명은 대표 점포 위치 기준이에요.`
          : representative
            ? "행정동 안의 실제 대표 장소까지 안내해요. 동네 중심점으로 향하는 경로가 아니에요."
            : "행정동 중심점이 아닌, 위에서 선택한 실제 장소까지 안내해요."}</p>
      </div>

      <div className="journey-summary">
        <span><Icon name="clock" size={15} />{demo ? "샘플 기준" : "총"} <strong>약 {duration(place.expected_travel_time_seconds)}</strong></span>
        <span className="journey-summary-divider" aria-hidden="true">·</span>
        <span>{distance(place.distance_meters)}</span>
      </div>

      {facts.hasSteps ? (
        <>
          <div className="journey-facts">
            {hasWalking && <span><Icon name="walk" size={13} />도보 구간 합계 {facts.walkingMinutes}분</span>}
            {facts.transitSegments > 0 && <span><Icon name="train" size={13} />제공된 대중교통 {facts.transitSegments}구간</span>}
          </div>
          {facts.transitSegments > 0 && <p className="journey-segment-note">제공된 구간 수이며, 환승 횟수를 뜻하지 않아요.</p>}
          {!hasWalking && facts.transitSegments > 0 && <p className="journey-segment-note">도보·대기시간은 별도 구간이 제공된 경우에만 표시해요.</p>}
          <ol className="journey-steps" aria-label="제공된 구간별 이동 안내">
            {place.route_steps.map((step, index) => {
              const walking = step.transport_mode === "walking"
              const transit = step.transport_mode === "transit"
              return (
                <li key={`${index}-${step.instruction}`}>
                  <span className={`journey-step-icon${walking ? " is-walking" : ""}`}><Icon name={walking ? "walk" : transit ? "train" : "arrow"} size={15} /></span>
                  <div>
                    <div className="journey-step-heading"><span>{walking ? "도보" : transit ? "대중교통" : "이동"}</span><span>{duration(step.duration_seconds)}</span></div>
                    <p>{step.instruction.trim() || "이 구간의 상세 안내가 제공되지 않았어요."}</p>
                  </div>
                </li>
              )
            })}
          </ol>
        </>
      ) : (
        <div className="journey-no-steps">
          <Icon name="location" size={18} />
          <p>{demo
            ? "샘플 장소예요. 실제 구간별 경로와 방문 장소는 추천 API 연결 후 확인할 수 있어요."
            : "제공된 구간별 경로가 없어요. 아래 카카오맵 길찾기에서 출발지와 목적지의 경로를 확인해 주세요."}</p>
        </div>
      )}

      {directionsUrl ? (
        <a
          className="map-link journey-map-link"
          href={directionsUrl}
          target="_blank"
          rel="noopener noreferrer"
          data-district-rank={districtRank}
          data-place-rank={placeRank}
          aria-label={`${origin.name}에서 ${place.place_name}까지 카카오맵 길찾기, 새 창`}
        >
          <span>카카오맵에서 {mode === "walk" ? "도보 " : ""}길찾기</span><Icon name="arrow" size={17} />
        </a>
      ) : (
        <div className="map-link journey-map-link is-disabled" role="link" aria-disabled="true">
          <span>{demo ? "실제 길찾기는 추천 API 연결 후" : "출발·도착 좌표 확인 필요"}</span><Icon name="arrow" size={17} />
        </div>
      )}
      <p className="journey-disclaimer">{demo ? "샘플 장소·시간으로는 외부 길찾기를 열지 않아요." : "추천 시점의 안내예요. 최신 운행 정보는 카카오맵에서 확인해 주세요."}</p>
    </section>
  )
}
