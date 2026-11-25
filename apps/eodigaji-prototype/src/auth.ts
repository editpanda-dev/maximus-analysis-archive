/**
 * 카카오 로그인 (Supabase Auth). 선택 기능이며, 설정이 없으면 로그인 버튼이 보이지 않고 이전처럼 익명으로만 동작한다.
 *
 * 설정: VITE_SUPABASE_URL, VITE_SUPABASE_ANON_KEY (둘 다 공개돼도 되는 값)
 * 흐름: signInWithKakao() → Supabase → 카카오 → 이 페이지로 돌아옴(#access_token=...) → 세션 저장
 * 서버로는 Authorization: Bearer <access_token> 만 보낸다. 서버가 Supabase에 확인해 사용자 번호로 바꾼다.
 */
import { useSyncExternalStore } from "react"
import {
  authorizeUrl,
  needsRefresh,
  parseAuthRedirect,
  readStoredSession,
  sessionFromTokens,
  type Session,
} from "./authSession"

const supabaseUrl = (import.meta.env.VITE_SUPABASE_URL || "").replace(/\/$/, "")
const supabaseKey = import.meta.env.VITE_SUPABASE_ANON_KEY || ""
export const authConfigured = Boolean(supabaseUrl && supabaseKey)

const SESSION_KEY = "eodigaji-auth"
/** 이 탭에서 로그인을 시작했다는 표시. 표시가 없으면 주소에 붙어 온 토큰을 받지 않는다(남이 만든 링크로 로그인되는 것 방지). */
const PENDING_KEY = "eodigaji-auth-pending"
/** 로그인을 어디서 시작했는지. 돌아왔을 때 보던 자리로 데려다 주는 데 쓴다. */
const FROM_KEY = "eodigaji-auth-from"
export type LoginSource = "study" | "header" | "gate"

const now = () => Math.floor(Date.now() / 1000)
const listeners = new Set<() => void>()
let session: Session | null = null
let lastError = ""
let returnedFrom: LoginSource | null = null
let refreshing: Promise<Session | null> | null = null

function setSession(next: Session | null) {
  session = next
  try {
    if (next) localStorage.setItem(SESSION_KEY, JSON.stringify(next))
    else localStorage.removeItem(SESSION_KEY)
  } catch {
    /* 저장이 막힌 브라우저에서는 이 탭에서만 로그인 상태를 유지한다 */
  }
  listeners.forEach((listener) => listener())
}

function start() {
  if (!authConfigured || typeof window === "undefined") return
  try {
    session = readStoredSession(localStorage.getItem(SESSION_KEY))
  } catch {
    session = null
  }
  const result = parseAuthRedirect(window.location.hash, window.location.search, now())
  if (result.kind === "none") return
  let started = false
  try {
    started = sessionStorage.getItem(PENDING_KEY) === "yes"
    sessionStorage.removeItem(PENDING_KEY)
    if (started) returnedFrom = (sessionStorage.getItem(FROM_KEY) as LoginSource | null) ?? "header"
    sessionStorage.removeItem(FROM_KEY)
  } catch {
    started = false
  }
  // 토큰이나 오류 문구가 주소창·방문 기록에 남지 않게 바로 지운다.
  const url = new URL(window.location.href)
  url.hash = ""
  for (const key of ["error", "error_code", "error_description"]) url.searchParams.delete(key)
  window.history.replaceState(null, "", url.pathname + url.search)
  if (!started) return
  if (result.kind === "session") setSession(result.session)
  else lastError = "로그인을 완료하지 못했어요. 다시 시도해 주세요."
}
start()

export function signInWithKakao(from: LoginSource = "header") {
  if (!authConfigured) return
  try {
    sessionStorage.setItem(PENDING_KEY, "yes")
    sessionStorage.setItem(FROM_KEY, from)
  } catch {
    /* 표시를 남기지 못하면 돌아왔을 때 로그인되지 않는다 */
  }
  window.location.assign(authorizeUrl(supabaseUrl, window.location.origin + window.location.pathname))
}

export async function signOut() {
  const current = session
  setSession(null)
  if (!current) return
  try {
    await fetch(`${supabaseUrl}/auth/v1/logout?scope=local`, {
      method: "POST",
      headers: { apikey: supabaseKey, Authorization: `Bearer ${current.access_token}` },
    })
  } catch {
    /* 이 기기에서는 이미 로그아웃됐다 */
  }
}

async function refresh(current: Session): Promise<Session | null> {
  try {
    const response = await fetch(`${supabaseUrl}/auth/v1/token?grant_type=refresh_token`, {
      method: "POST",
      headers: { apikey: supabaseKey, "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: current.refresh_token }),
    })
    if (response.status >= 400 && response.status < 500) {
      // 로그인이 만료됐거나 취소됐다. 다른 탭이 이미 새 세션을 저장했다면 그것을 쓴다.
      const stored = readStoredSession(localStorage.getItem(SESSION_KEY))
      if (stored && stored.refresh_token !== current.refresh_token) {
        session = stored
        return stored
      }
      setSession(null)
      return null
    }
    if (!response.ok) return null
    const next = sessionFromTokens(await response.json(), now())
    if (next) setSession(next)
    return next
  } catch {
    return null // 네트워크 문제: 로그인은 유지하고 이번 요청만 익명으로 보낸다
  }
}

/** 지금 쓸 수 있는 토큰. 로그아웃 상태이거나 새로 받지 못하면 null. */
export async function getAccessToken(): Promise<string | null> {
  if (!authConfigured || !session) return null
  if (!needsRefresh(session, now())) return session.access_token
  refreshing ??= refresh(session).finally(() => {
    refreshing = null
  })
  return (await refreshing)?.access_token ?? null
}

/**
 * 로그인 상태면 토큰을 붙여 보낸다. 서버가 토큰을 받아 주지 않으면(401·503) 토큰 없이 한 번 더 보내
 * 익명 기록으로라도 남긴다. 로그인 문제로 연구 기록이 사라지지 않게 하기 위해서다.
 */
export async function fetchWithLogin(url: string, init: RequestInit = {}): Promise<Response> {
  const token = await getAccessToken()
  if (!token) return fetch(url, init)
  const response = await fetch(url, { ...init, headers: { ...(init.headers as Record<string, string>), Authorization: `Bearer ${token}` } })
  if (response.status !== 401 && response.status !== 503) return response
  return fetch(url, init)
}

/** 이번 페이지가 로그인에서 막 돌아온 것이면, 로그인을 시작했던 자리. 아니면 null. */
export const loginReturnedFrom = () => returnedFrom

/** 지금 로그인 상태인지 (화면 밖 로직용. 화면에서는 useUserId를 쓴다). */
export const isLoggedIn = () => Boolean(session)

export const loginError = () => lastError

const subscribe = (listener: () => void) => {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

/** 로그인한 사용자 번호. 로그아웃 상태면 null. */
export function useUserId(): string | null {
  return useSyncExternalStore(subscribe, () => session?.user_id ?? null, () => null)
}
