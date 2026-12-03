import { useEffect, useRef, useState, type CSSProperties, type PointerEvent as ReactPointerEvent } from "react"
import {
  apiBase,
  origins,
  purposes,
  searchOrigins,
  recommendations,
  attachPlacesToSnapshot,
  type Origin,
  type District,
  type Place,
  type BrowsePlace,
} from "./explore"
import { Icon, Logo, moodStories, purposeIcons } from "./ui"
import { StudyConsent } from "./StudyConsent"
import { HeaderLogin } from "./HeaderLogin"
import { SeedCard } from "./SeedCard"
import { authConfigured, isLoggedIn, loginError, loginReturnedFrom, signInWithKakao } from "./auth"
import { RouteJourney } from "./RouteJourney"
import {districtReason,representativePlace,routeMode,districtTitle,isRoutedPlace,districtTravelSeconds,kakaoRouteUrl} from './routeDetails'
import {createBrowseClient} from './planningClient'
import {PurposePlaceSection} from './PurposePlaceSection'
import {DistrictStrip} from './DistrictStrip'
import {photosFor} from './moodPhotos'
import { togglePurpose, purposeLabel as selectedPurposeLabel } from './purposeSelection'
import { groupPlacesByPurpose } from './placeGroups'

type Result = {
  districts: District[]
  demo: boolean
  notice: string
  details?: string
  live_route_enabled?: boolean
}
type SearchContext = {
  origin: Origin
  purpose: string[]
  time: number
}

function Hero() {
  return (
    <section className="hero" aria-labelledby="hero-title">
      <div className="hero-copy">
        <div className="edition">
          <span />
          당신의 일상 반경을 조금 더 넓게
        </div>
        <h1 id="hero-title">
          떠나고 싶은 마음,
          <br />
          그다음은{" "}
          <span className="hero-word">
            어디가지
            <svg viewBox="0 0 280 12" aria-hidden="true">
              <path d="M3 9C80 1 190 0 277 6" />
            </svg>
          </span>
          <span className="hero-question">?</span>
        </h1>
        <p>
          하고 싶은 것과 갈 수 있는 시간만 알려주세요.
          <br />
          아직 몰랐던, 오늘의 동네를 찾아드릴게요.
        </p>
        <div className="hero-caption">
          <span className="little-route">
            <i />
            <i />
            <i />
          </span>
          동네부터 고르면, 새로운 하루가 시작돼요.
        </div>
      </div>
      <div
        className="hero-visual"
        aria-label="새로운 동네에서의 카페와 산책을 표현한 분위기 이미지"
      >
        <div className="hero-blob" />
        <svg
          className="hero-dotted-path"
          viewBox="0 0 520 330"
          aria-hidden="true"
        >
          <path d="M35 210C-10 110 165 25 209 74S174 212 258 254 413 294 479 154" />
        </svg>
        <div className="hero-photo-main">
          <img
            src="/images/cafe.jpg"
            alt="식물과 햇빛이 있는 여유로운 카페 분위기"
            fetchPriority="high"
          />
          <div className="photo-bottom">
            <span>오늘의 작은 여행</span>
            <Icon name="arrow" size={20} />
          </div>
        </div>
        <div className="hero-photo-small">
          <img src="/images/walk.jpg" alt="햇빛이 드는 초록 산책길 분위기" />
          <span>
            <Icon name="leaf" size={14} />
            잠깐의 리프레시
          </span>
        </div>
        <div className="hero-floating">
          <span className="floating-icon">
            <Icon name="pin" size={22} />
          </span>
          <div>
            <small>멀리 가지 않아도</small>
            <strong>새로운 곳은 있어요.</strong>
          </div>
          <span className="floating-spark">✦</span>
        </div>
        <span className="visual-note">분위기 참고 이미지</span>
        <div className="hero-star" aria-hidden="true">
          ✳
        </div>
      </div>
    </section>
  )
}

// 카드 위에서 마우스를 움직이면 커서 쪽으로 살짝 기울어진다. 터치와 '동작 줄이기'에서는 기울이지 않는다.
const reduceMotion = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches
function tiltCard(e: ReactPointerEvent<HTMLElement>) {
  if (e.pointerType !== "mouse" || reduceMotion) return
  const el = e.currentTarget
  const r = el.getBoundingClientRect()
  const x = (e.clientX - r.left) / r.width - 0.5
  const y = (e.clientY - r.top) / r.height - 0.5
  el.style.setProperty("--ry", `${(x * 8).toFixed(2)}deg`)
  el.style.setProperty("--rx", `${(-y * 6).toFixed(2)}deg`)
  el.style.setProperty("--gx", `${((x + 0.5) * 100).toFixed(0)}%`)
  el.style.setProperty("--gy", `${((y + 0.5) * 100).toFixed(0)}%`)
}
function resetTilt(e: ReactPointerEvent<HTMLElement>) {
  const el = e.currentTarget
  el.style.setProperty("--ry", "0deg")
  el.style.setProperty("--rx", "0deg")
}

export default function App() {
  const [origin, setOrigin] = useState<Origin>(origins[0])
  const [query, setQuery] = useState(origins[0].name)
  const [matches, setMatches] = useState<Origin[]>([])
  const [purpose, setPurpose] = useState<string[]>(["cafe"])
  const [time, setTime] = useState(30)
  const [busy, setBusy] = useState(false)
  const [searching, setSearching] = useState(false)
  const [locating, setLocating] = useState(false)
  const [error, setError] = useState("")
  const [result, setResult] = useState<Result | null>(null)
  // 검색 직후에는 어떤 카드도 펼치지 않는다. 다섯 자리가 같은 조건이어야 클릭 기록을 비교할 수 있다.
  const [selected, setSelected] = useState<number | null>(null)
  const [place, setPlace] = useState<BrowsePlace | null>(null)
  const [placesBusy, setPlacesBusy] = useState(false)
  const [routeBusy, setRouteBusy] = useState(false)
  const [detailError, setDetailError] = useState('')
  const browseClient = useRef<ReturnType<typeof createBrowseClient> | null>(null)
  const contextVersion = useRef(0)
  const latestDistricts = useRef<District[]>([])
  const detailVersion = useRef(0)
  const [snapshot, setSnapshot] = useState<SearchContext | null>(null)
  const routeTopRef = useRef<HTMLDivElement>(null)
  const resultRef = useRef<HTMLElement>(null)
  const searchRef = useRef<HTMLElement>(null)
  const searchVersion = useRef(0)
  const previousSelected = useRef<number | null>(null)
  const previousResult = useRef<Result | null>(null)

  useEffect(() => {
    if (result)
      resultRef.current?.scrollIntoView({ behavior: "smooth", block: "start" })
  }, [snapshot])
  useEffect(() => {
    if (
      previousResult.current === result &&
      previousSelected.current !== selected &&
      window.matchMedia("(max-width:600px)").matches
    ) {
      document
        .querySelector(".district-detail")
        ?.scrollIntoView({ behavior: "smooth", block: "start" })
    }
    previousSelected.current = selected
    previousResult.current = result
  }, [selected, result])
  useEffect(() => {
    if (place) document.querySelector('.route-journey')?.scrollIntoView({behavior:'smooth',block:'center'})
  }, [place])
  // 추천받기를 누르다 로그인하고 돌아온 경우, 조건 입력 자리로 다시 데려다 준다.
  useEffect(() => {
    if (loginReturnedFrom() !== "gate") return
    document.getElementById("explore")?.scrollIntoView({ block: "start" })
    if (loginError()) setError(loginError())
    else if (isLoggedIn()) setError("")
  }, [])
  function choose(o: Origin) {
    searchVersion.current++
    setOrigin(o)
    setQuery(o.name)
    setMatches([])
    setError("")
  }
  async function search() {
    if (!query.trim()) {
      setError("출발할 장소를 입력해 주세요.")
      return
    }
    const version = ++searchVersion.current
    setSearching(true)
    setError("")
    try {
      const found = await searchOrigins(query.trim())
      if (version !== searchVersion.current) return
      setMatches(found)
      if (!found.length)
        setError(
          apiBase
            ? "검색 결과가 없어요. 역 이름이나 주소로 다시 찾아보세요."
            : "미리보기에서는 아래 파일럿 출발지를 선택해 주세요.",
        )
    } catch (e) {
      if (version === searchVersion.current) setError((e as Error).message)
    } finally {
      setSearching(false)
    }
  }
  function locate() {
    if (!navigator.geolocation) {
      setError("이 브라우저에서는 현재 위치를 사용할 수 없어요.")
      return
    }
    const version = ++searchVersion.current
    setLocating(true)
    setError("")
    navigator.geolocation.getCurrentPosition(
      (p) => {
        if (version === searchVersion.current)
          choose({
            name: "현재 위치",
            latitude: p.coords.latitude,
            longitude: p.coords.longitude,
          })
        setLocating(false)
      },
      () => {
        if (version === searchVersion.current)
          setError("위치 권한을 확인하거나 출발지를 직접 검색해 주세요.")
        setLocating(false)
      },
      { timeout: 10000 },
    )
  }
  async function submit() {
    if (!purpose.length) {
      setError('하고 싶은 것을 하나 이상 선택해 주세요.')
      return
    }
    if (query !== origin.name) {
      setError("검색 결과에서 출발지를 선택해 주세요.")
      return
    }
    // 실제 추천은 로그인한 사람만 받는다. 로그인 전이면 카카오 로그인으로 보낸다.
    if (apiBase && authConfigured && !isLoggedIn()) {
      signInWithKakao("gate")
      return
    }
    setBusy(true)
    setResult(null)
    contextVersion.current++
    detailVersion.current++
    browseClient.current = null
    setPlacesBusy(false)
    setRouteBusy(false)
    setDetailError('')
    setError("")
    const context = { origin, purpose, time }
    try {
      const next = await recommendations(origin, purpose, time)
      browseClient.current = createBrowseClient(apiBase, {
        origin_name:origin.name, origin_latitude:origin.latitude,
        origin_longitude:origin.longitude,purposes:purpose,max_travel_time_minutes:time,
      })
      setResult(next)
      latestDistricts.current=next.districts
      setSelected(null)
      setPlace(null)
      setSnapshot(context)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  async function browseArea(index:number) {
    const area=result?.districts[index]
    setSelected(index)
    setPlace(null)
    setRouteBusy(false)
    setDetailError('')
    const version=++detailVersion.current
    const generation=contextVersion.current
    if (!area || result?.demo || area.places_loaded) { setPlacesBusy(false); return }
    const client=browseClient.current
    if (!client || !area.area_code) return
    setPlacesBusy(true)
    try {
      const places:BrowsePlace[]=await client.places(area.area_code)
      if(generation!==contextVersion.current)return
      const updated=latestDistricts.current.map(d=>d.area_code===area.area_code?{...d,places,place_count:places.length,places_loaded:true}:d)
      latestDistricts.current=updated
      setResult(current=>current ? {...current,districts:updated}:current)
      if(snapshot) {
        const loggingNotice=await attachPlacesToSnapshot(index+1,area.area_code,places)
        if(generation===contextVersion.current && version===detailVersion.current && loggingNotice)setDetailError('학습 기록 저장 실패 — 점포 탐색과 길찾기는 이용할 수 있어요.')
      }
    } catch(e) {
      if(version===detailVersion.current)setDetailError((e as Error).message)
    } finally {
      if(version===detailVersion.current)setPlacesBusy(false)
    }
  }
  async function selectPlace(p:BrowsePlace) {
    setPlace(p)
    // 점포를 고르면 상세 위쪽의 경로·카카오맵 길찾기 칸으로 다시 올라간다.
    requestAnimationFrame(() => routeTopRef.current?.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" }))
    setDetailError('')
    const version=++detailVersion.current
    setRouteBusy(false)
    if(!result?.live_route_enabled || !district?.area_code || !browseClient.current)return
    setRouteBusy(true)
    try {
      const route:Place=await browseClient.current.route(district.area_code,p)
      if(version===detailVersion.current)setPlace({...p,...route,address:p.address})
    } catch(e) {
      if(version===detailVersion.current)setDetailError((e as Error).message)
    } finally {
      if(version===detailVersion.current)setRouteBusy(false)
    }
  }
  function pickMood(id: string) {
    setPurpose([id])
    searchRef.current?.scrollIntoView({ behavior: "smooth", block: "center" })
  }
  const district = selected === null ? undefined : result?.districts[selected]
  const selectedIndex = selected ?? 0
  const resultPurpose = snapshot?.purpose ?? purpose
  const cardPhotos = result && !result.demo ? photosFor(result.districts.map((d, i) => ({ key: d.area_code ?? `${i}-${d.district_name}`, purpose: d.matched_purposes?.[0] ?? resultPurpose[0] }))) : []
  const resultOrigin = snapshot?.origin ?? origin
  const routePlace = place && isRoutedPlace(place) ? place : result?.demo && district ? representativePlace(district) : undefined
  const purposeLabel = selectedPurposeLabel(resultPurpose)

  return (
    <div className="app-shell">
      <a className="skip-link" href="#explore">
        조건 입력으로 바로가기
      </a>
      <header className="site-header">
        <div className="header-inner">
          <a className="brand" href="#top" aria-label="어디가지 홈">
            <Logo />
          </a>
          <nav aria-label="주요 메뉴">
            <a className="nav-active" href="#explore">
              동네 찾기
            </a>
            <a href="#inspiration">오늘의 영감</a>
            <a href="#how-it-works">이용 방법</a>
            <HeaderLogin />
          </nav>
          <span className="pilot-label">
            <span />
            동대문구 파일럿 <span className="beta-label">BETA</span>
          </span>
        </div>
      </header>
      <main id="top">
        <div className="page-width">
          <Hero />
          <section
            id="explore"
            ref={searchRef}
            className="search-section"
            aria-labelledby="search-title"
          >
            <div className="search-intro">
              <h2 id="search-title">
                <Icon name="spark" size={17} />
                오늘의 목적지를 찾아볼까요?
              </h2>
              <span>목적지는 몰라도 괜찮아요.</span>
            </div>
            <div className="search-card">
              <div className="search-upper">
                <div className="origin-field">
                  <div className="field-heading">
                    <label htmlFor="origin">
                      <span className="field-number">01</span>출발지
                    </label>
                    <button
                      className="location-button"
                      onClick={locate}
                      disabled={locating}
                    >
                      <Icon name="location" size={14} />
                      {locating ? "확인 중…" : "현재 위치"}
                    </button>
                  </div>
                  <div className="origin-control">
                    <Icon name="pin" />
                    <input
                      id="origin"
                      value={query}
                      placeholder="역, 학교 또는 주소 검색"
                      onChange={(e) => {
                        searchVersion.current++
                        setQuery(e.target.value)
                        setMatches([])
                      }}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") {
                          e.preventDefault()
                          void search()
                        }
                      }}
                      autoComplete="off"
                      aria-expanded={matches.length > 0}
                      aria-controls="origin-options"
                    />
                    <button
                      aria-label="출발지 검색"
                      onClick={() => void search()}
                      disabled={searching}
                    >
                      {searching ? (
                        <span className="spinner small" />
                      ) : (
                        <Icon name="search" size={19} />
                      )}
                    </button>
                  </div>
                  {matches.length > 0 && (
                    <ul
                      className="origin-options"
                      id="origin-options"
                      aria-label="출발지 검색 결과"
                    >
                      {matches.map((o) => (
                        <li key={`${o.name}-${o.latitude}`}>
                          <button onClick={() => choose(o)}>
                            <Icon name="pin" size={16} />
                            <span>{o.name}</span>
                            <Icon name="arrow" size={15} />
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                  <div className="origin-hint">
                    <span>{apiBase ? "추천 출발지" : "미리보기 출발지"}</span>
                    {origins.slice(0, 2).map((o) => (
                      <button key={o.name} onClick={() => choose(o)}>
                        {o.name}
                      </button>
                    ))}
                  </div>
                </div>
                <fieldset className="time-field">
                  <legend>
                    <span className="field-number">02</span>이동할 수 있는 시간
                  </legend>
                  <div className="time-options">
                    {[10, 20, 30].map((n) => (
                      <button
                        key={n}
                        type="button"
                        onClick={() => setTime(n)}
                        className={time === n ? "active" : ""}
                        aria-pressed={time === n}
                      >
                        {n-10}–{n}
                        <span>분</span>
                      </button>
                    ))}
                  </div>
                  <span className="time-hint">
                    <Icon name="train" size={12} />
                    기존 교통모형 기준 · 실시간 경로는 점포 선택 후 확인
                  </span>
                </fieldset>
                <div className="search-submit">
                  <button
                    className="submit-button"
                    onClick={() => void submit()}
                    disabled={busy}
                  >
                    {busy ? (
                      <>
                        <span className="spinner" />
                        찾고 있어요
                      </>
                    ) : (
                      <>
                        동네 추천받기
                        <Icon name="arrow" size={20} />
                      </>
                    )}
                  </button>
                  <span>어디로든 떠나볼 준비 완료</span>
                </div>
              </div>
              <div className="search-lower">
                <div className="purpose-heading">
                  <span className="field-number">03</span>
                  <span>오늘 하고 싶은 것</span>
                  <small>여러 개 선택 가능</small>
                </div>
                <div
                  className="purpose-options"
                  role="group"
                  aria-label="방문 목적"
                >
                  {purposes.map((p) => (
                    <button
                      key={p.id}
                      className={purpose.includes(p.id) ? "active" : ""}
                      aria-pressed={purpose.includes(p.id)}
                      onClick={() => setPurpose(current => togglePurpose(current, p.id))}
                    >
                      <Icon name={purposeIcons[p.id]} size={17} />
                      {p.label}
                      {purpose.includes(p.id) && <Icon name="check" size={14} />}
                    </button>
                  ))}
                </div>
              </div>
            </div>
            {error && (
              <div className="error-message" role="alert">
                <span>{error}</span>
                <button
                  aria-label="오류 메시지 닫기"
                  onClick={() => setError("")}
                >
                  <Icon name="close" size={16} />
                </button>
              </div>
            )}
            {!apiBase && (
              <p className="preview-note">
                <span />
                지금은 디자인 미리보기입니다. 추천 결과는 샘플로 표시돼요.
              </p>
            )}
            <SeedCard />
          </section>

          {busy && !result && (
            <section className="results-section results-loading" aria-busy="true" aria-label="추천을 찾는 중">
              <div className="section-heading">
                <div>
                  <span className="section-eyebrow">A PLACE FOR YOUR DAY</span>
                  <h2>동네를 고르고 있어요<span>…</span></h2>
                  <p>이동 시간과 목적에 맞는 상권을 찾는 중이에요.</p>
                </div>
              </div>
              <div className="skeleton-strip" aria-hidden="true">
                {Array.from({ length: 5 }, (_, i) => (
                  <div className="skeleton-card" key={i} style={{ "--i": i } as CSSProperties}>
                    <span className="skeleton-image" />
                    <span className="skeleton-line short" />
                    <span className="skeleton-line" />
                    <span className="skeleton-line" />
                  </div>
                ))}
              </div>
            </section>
          )}

          {result && (
            <section
              className="results-section"
              ref={resultRef}
              aria-labelledby="results-title"
              aria-live="polite"
            >
              <div className="section-heading">
                <div>
                  <span className="section-eyebrow">A PLACE FOR YOUR DAY</span>
                  <h2 id="results-title">
                    오늘, 이 동네 어때요<span>?</span>
                  </h2>
                  <p>
                    {snapshot?.origin.name}에서 {(snapshot?.time??30)-10}–{snapshot?.time}분 ·{" "}
                    {purposeLabel} 목적의
                    동네
                  </p>
                </div>
                <span
                  className={`result-status ${result.demo ? "sample" : ""}`}
                >
                  <span />
                  {result.demo ? "샘플 결과" : "데이터 기반 추천"}
                </span>
              </div>
              <p className="result-notice">{result.notice}</p>
              {result.details && <details className="result-details"><summary>경로 정보 안내</summary><p>{result.details}</p></details>}
              {result.districts.length === 0 ? (
                <div className="empty-results">
                  <Icon name="search" size={32} />
                  <h3>조금만 더 멀리 가볼까요?</h3>
                  <p>
                    조건에 맞는 동네를 찾지 못했어요. 이동시간이나 출발지를
                    바꿔보세요.
                  </p>
                  <button
                    onClick={() =>
                      searchRef.current?.scrollIntoView({
                        behavior: "smooth",
                        block: "center",
                      })
                    }
                  >
                    조건 바꾸기
                    <Icon name="arrow" size={16} />
                  </button>
                </div>
              ) : (
                <div className="results-layout">
                  <DistrictStrip count={result.districts.length} stopped={selected !== null} renderCard={(i, clone) => {
                    const d = result.districts[i]
                    return (
                      <button
                        key={`${clone ? 'c-' : ''}${d.area_code ?? `${i}-${d.district_name}`}`}
                        className={`card district-card ${
                          selected === i ? "selected" : ""
                        }`}
                        onClick={() => void browseArea(i)}
                        onPointerMove={tiltCard}
                        onPointerLeave={resetTilt}
                        style={{ "--i": i } as CSSProperties}
                        aria-pressed={clone ? undefined : selected === i}
                        aria-hidden={clone || undefined}
                        tabIndex={clone ? -1 : undefined}
                        data-clone={clone || undefined}
                        data-district-rank={i + 1}
                      >
                        <div className="district-image">
                          <img
                            src={cardPhotos[i] ?? moodStories[i % moodStories.length].image}
                            alt="동네 탐색을 위한 분위기 참고 이미지"
                            loading="lazy"
                          />
                          <span className="image-disclaimer">
                            분위기 이미지
                          </span>
                        </div>
                        <div className="district-copy">
                          <span className="district-kicker">
                            {result.demo ? "동네 탐색 예시" : "추천 동네"}
                          </span>
                          <h3>
                            <span className="district-name">{districtTitle(d)}</span>
                            <Icon name="arrow" size={20} />
                          </h3>
                          <p className="district-reason">
                            {districtReason(d,resultOrigin,purposeLabel,result.demo)}
                          </p>
                          <span className="district-time">
                            <Icon name={representativePlace(d) && routeMode(representativePlace(d)!)==='walk'?'walk':'train'} size={14} />약{" "}
                            {Math.ceil(districtTravelSeconds(d) / 60)}분
                            <span>·</span>
                            {result.demo ? "샘플 시간" : "교통모형 추정"}
                          </span>
                        </div>
                      </button>
                    )
                  }} />
                  {!district && (
                    <section className="district-detail district-detail-empty" aria-label="동네 상세">
                      <div className="planning-summary">
                        <strong>동네를 골라 주세요</strong>
                        <p>위 카드에서 마음에 드는 동네를 누르면 가는 길과 목적에 맞는 점포 목록을 보여드려요.</p>
                      </div>
                    </section>
                  )}
                  {district && (
                    <section
                      className="district-detail"
                      key={`${selected}-${district.area_code ?? district.district_name}`}
                      aria-label={`${districtTitle(district)} 상세`}
                    >
                      <div className="detail-cover">
                        <div className="detail-cover-copy">
                          <span>YOUR NEXT STOP</span>
                          <h3>{districtTitle(district)}</h3>
                          <p>동네를 골랐다면, 마음에 드는 장소로.</p>
                        </div>
                        <span className="detail-pin" aria-hidden="true">
                          <Icon name="pin" size={37} />
                        </span>
                        <div
                          className="detail-cover-route"
                          aria-hidden="true"
                        />
                      </div>
                      <div ref={routeTopRef} className="route-anchor" key={place ? `${place.place_name}-${place.address}` : "none"}>
                      {!routePlace && !place && <div className="planning-summary">
                        <strong>상권 접근 약 {Math.ceil(districtTravelSeconds(district)/60)}분</strong>
                        <p>기존 교통모형으로 상권 대표 지점까지 추정한 시간이에요. 개별 점포까지의 현재 경로는 카카오맵에서 확인해 주세요.</p>
                      </div>}
                      {routePlace && <RouteJourney
                        origin={resultOrigin}
                        place={routePlace}
                        districtName={districtTitle(district)}
                        areaName={district.area_name}
                        demo={result.demo}
                        representative={!place}
                        districtRank={selectedIndex+1}
                        placeRank={Math.max(1,district.places.findIndex(p=>p.place_name===routePlace.place_name)+1)}
                      />}
                      {place && !routePlace && <div className="planning-summary">
                        <strong>{place.place_name}</strong><p>{place.address}</p>
                        {routeBusy && <p role="status">선택한 장소의 경로를 확인하고 있어요…</p>}
                        <a className="planning-action map-link" href={kakaoRouteUrl(resultOrigin,place)} target="_blank" rel="noreferrer" data-district-rank={selectedIndex+1} data-place-rank={district.places.findIndex(p=>p===place)+1}>카카오맵 대중교통 길찾기 ↗</a>
                      </div>}
                      </div>
                      {detailError && <p className="area-membership-note" role="alert">{detailError}</p>}
                      <div className="places-heading">
                        <h4>이 상권의 {selectedPurposeLabel(resultPurpose)} 점포 목록</h4>
                        <span>{district.place_count===null?'선택 후 조회':`${district.place_count}곳`}</span>
                      </div>
                      {!result.demo && !district.places_loaded && <div className="planning-summary"><p>저장된 공공 점포 데이터에서 목적에 맞는 점포를 이름순으로 보여드려요. 점포별 추천 순위는 없어요.</p><button className="planning-action" disabled={placesBusy} onClick={()=>void browseArea(selectedIndex)}>{placesBusy?'점포를 불러오고 있어요…':'목적에 맞는 점포 목록 보기'}</button></div>}
                      {district.places_loaded && !district.places.length && <p className="area-membership-note">조건에 맞는 점포를 찾지 못했어요. 다른 상권이나 목적을 선택해 주세요.</p>}
                      {district.area_name && <p className="area-membership-note">{district.area_name} 경계 안의 목적별 등록 점포예요. 공공데이터 2026년 6월 기준이에요. 식사 점포는 리뷰 태그가 붙은 곳을 먼저, 나머지는 이름순으로 보여줘요. 현재 영업 여부는 미확인이에요. 방문 전 카카오맵에서 확인해 주세요.</p>}
                      {(district.places_loaded || result.demo) && groupPlacesByPurpose(district.places,resultPurpose).map(group=>(
                        <PurposePlaceSection key={`${district.area_code}-${group.purpose}`} label={selectedPurposeLabel([group.purpose])} count={group.entries.length} multiple={resultPurpose.length>1}>
                        {district.places_loaded && !group.entries.length && <p className="area-membership-note">저장된 자료에 이 상권의 {selectedPurposeLabel([group.purpose])} 점포가 없어요. 실제 점포가 없다는 뜻은 아니에요.</p>}
                        {group.entries.map(({place:p,rank}) => (
                          <button
                            key={`${group.purpose}-${rank}`}
                            className={`place place-button ${
                              place === p ? "chosen" : ""
                            }`}
                            onClick={() => void selectPlace(p)}
                            aria-pressed={place === p}
                            data-place-rank={rank}
                            data-district-rank={selectedIndex+1}
                          >
                            <span className="place-symbol">
                              <Icon name={purposeIcons[group.purpose] ?? 'pin'} />
                            </span>
                            <div className="place-copy">
                              <strong>{p.place_name}{p.subcategory ? ` (${p.subcategory})` : ''}</strong>
                              {p.category_name ? <span>{p.category_name}</span> : null}
                              <span>{p.address}{p.location_detail ? ` · ${p.location_detail}` : ''}</span>
                              {p.matched_purposes?.length ? <span>{selectedPurposeLabel(p.matched_purposes)}</span> : null}
                              {p.review_tags?.length ? <span className="place-tags" aria-label="리뷰 태그">{p.review_tags.map(t=><em key={t}>{t}</em>)}</span> : null}
                            </div>
                            <Icon name="chevron" size={17} />
                          </button>
                        ))}
                      </PurposePlaceSection>))}
                      {!place && (
                        <div className="place-prompt">
                          <Icon name="pin" size={16} />
                          <p>장소를 고르면 출발지부터의 카카오맵 길찾기를 열 수 있어요.</p>
                        </div>
                      )}
                    </section>
                  )}
                </div>
              )}
            </section>
          )}

          <section
            id="inspiration"
            className="inspiration-section"
            aria-labelledby="inspiration-title"
          >
            <div className="section-heading">
              <div>
                <span className="section-eyebrow">FOLLOW YOUR MOOD</span>
                <h2 id="inspiration-title">
                  오늘은 이런 기분 어때요<span>?</span>
                </h2>
                <p>거창한 계획 대신, 작은 이유 하나면 충분해요.</p>
              </div>
              <span className="section-side-note">
                마음이 가는 쪽으로
                <Icon name="arrow" size={16} />
              </span>
            </div>
            <div className="story-grid">
              {moodStories.map((story) => (
                <button
                  className={`story-card ${story.color}`}
                  key={story.purpose}
                  onClick={() => pickMood(story.purpose)}
                  aria-label={`${purposes.find((p) => p.id === story.purpose)?.label} 목적으로 동네 찾기`}
                >
                  <div className="story-image">
                    <img
                      src={story.image}
                      alt={story.description + " · 분위기 참고 이미지"}
                      loading="lazy"
                    />
                    <span className="story-tag">
                      <Icon name={purposeIcons[story.purpose]} size={13} />
                      {story.tag}
                    </span>
                    <span className="story-arrow">
                      <Icon name="arrow" size={22} />
                    </span>
                  </div>
                  <div className="story-copy">
                    <span>{story.eyebrow}</span>
                    <h3>{story.title}</h3>
                    <p>{story.description}</p>
                  </div>
                </button>
              ))}
            </div>
            <span className="atmosphere-note">
              사진은 분위기를 위한 참고 이미지입니다.
            </span>
          </section>
          <section id="how-it-works" className="how-section">
            <div className="how-intro">
              <span className="section-eyebrow">
                LESS SEARCHING, MORE DISCOVERING
              </span>
              <h2>
                목적지가 없어도,
                <br />
                떠날 수 있도록.
              </h2>
              <p>
                복잡한 검색은 줄이고
                <br />
                새로운 동네를 만나는 데 집중하세요.
              </p>
            </div>
            <div className="how-steps">
              {[
                {
                  n: "01",
                  icon: "location" as const,
                  title: "지금의 조건을 알려주세요",
                  copy: "출발지, 하고 싶은 것, 이동할 수 있는 시간.",
                },
                {
                  n: "02",
                  icon: "spark" as const,
                  title: "나에게 맞는 동네를 발견해요",
                  copy: "장소부터 고르기 어려울 땐 동네부터 차근차근.",
                },
                {
                  n: "03",
                  icon: "arrow" as const,
                  title: "마음에 드는 장소로 떠나요",
                  copy: "동네 안의 장소를 살펴보고 지도에서 길을 확인해요.",
                },
              ].map((step) => (
                <div className="how-step" key={step.n}>
                  <span className="how-icon">
                    <Icon name={step.icon} size={22} />
                  </span>
                  <div>
                    <span className="how-number">STEP {step.n}</span>
                    <h3>{step.title}</h3>
                    <p>{step.copy}</p>
                  </div>
                </div>
              ))}
            </div>
            <span className="how-decoration" aria-hidden="true">
              ↗
            </span>
          </section>
        </div>
      </main>
      <footer className="site-footer">
        <div className="page-width">
          <div className="footer-main">
            <div>
              <a href="#top" className="footer-brand" aria-label="어디가지 홈">
                <Logo />
              </a>
              <p>모두에게, 떠날 이유를 만듭니다.</p>
            </div>
            <div className="footer-meta">
              <span>동대문구 대학 생활권에서 시작합니다.</span>
              <span>
                © {new Date().getFullYear()} MAXIMUS. All rights reserved.
              </span>
            </div>
          </div>
          <StudyConsent />
        </div>
      </footer>
    </div>
  )
}
