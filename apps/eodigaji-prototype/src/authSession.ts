/**
 * 로그인 세션을 다루는 순수 함수. 브라우저 전역(window, localStorage)을 쓰지 않아 node 테스트로 검증한다.
 * 로그인은 Supabase Auth(카카오)이고, 로그인 후 주소 뒤(#...)에 붙어 돌아오는 값을 여기서 읽는다.
 */
export type Session = {
  access_token: string
  refresh_token: string
  /** 만료 시각 (1970년부터 초) */
  expires_at: number
  user_id: string
}

export type RedirectResult =
  | { kind: "none" }
  | { kind: "session"; session: Session }
  | { kind: "error"; message: string }

/** 만료 60초 전부터는 새 토큰으로 바꾼다. */
export const REFRESH_MARGIN_SECONDS = 60

function decodeBase64Url(value: string): string {
  const padded = value.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(value.length / 4) * 4, "=")
  const binary = atob(padded)
  const bytes = Uint8Array.from(binary, (c) => c.charCodeAt(0))
  return new TextDecoder().decode(bytes)
}

/** 토큰에 적힌 사용자 번호(sub). 화면 표시용이며, 진짜 검증은 서버가 Supabase에 물어서 한다. */
export function userIdFromToken(token: string): string | null {
  const parts = token.split(".")
  if (parts.length !== 3) return null
  try {
    const payload = JSON.parse(decodeBase64Url(parts[1]))
    return typeof payload.sub === "string" && payload.sub ? payload.sub : null
  } catch {
    return null
  }
}

/** Supabase가 돌려준 토큰 묶음을 세션으로 바꾼다. 형식이 맞지 않으면 null. */
export function sessionFromTokens(
  tokens: { access_token?: unknown; refresh_token?: unknown; expires_at?: unknown; expires_in?: unknown },
  nowSeconds: number,
): Session | null {
  const { access_token, refresh_token } = tokens
  if (typeof access_token !== "string" || typeof refresh_token !== "string" || !access_token || !refresh_token) return null
  const user_id = userIdFromToken(access_token)
  if (!user_id) return null
  const expiresAt = Number(tokens.expires_at)
  const expiresIn = Number(tokens.expires_in)
  const expires_at =
    Number.isFinite(expiresAt) && expiresAt > 0
      ? expiresAt
      : nowSeconds + (Number.isFinite(expiresIn) && expiresIn > 0 ? expiresIn : 3600)
  return { access_token, refresh_token, expires_at, user_id }
}

/**
 * 로그인에서 돌아온 주소를 읽는다.
 * @param hash   location.hash   (성공하면 #access_token=...&refresh_token=...)
 * @param search location.search (실패하면 ?error=...&error_description=...)
 */
export function parseAuthRedirect(hash: string, search: string, nowSeconds: number): RedirectResult {
  const fromHash = new URLSearchParams(hash.replace(/^#/, ""))
  const fromSearch = new URLSearchParams(search.replace(/^\?/, ""))
  const error = fromHash.get("error_description") || fromSearch.get("error_description") || fromHash.get("error") || fromSearch.get("error")
  if (error) return { kind: "error", message: error }
  if (!fromHash.has("access_token")) return { kind: "none" }
  const session = sessionFromTokens(
    {
      access_token: fromHash.get("access_token"),
      refresh_token: fromHash.get("refresh_token"),
      expires_at: fromHash.get("expires_at"),
      expires_in: fromHash.get("expires_in"),
    },
    nowSeconds,
  )
  return session ? { kind: "session", session } : { kind: "error", message: "로그인 응답을 읽지 못했어요." }
}

export function needsRefresh(session: Session, nowSeconds: number): boolean {
  return session.expires_at - nowSeconds <= REFRESH_MARGIN_SECONDS
}

/** 카카오 로그인 시작 주소. redirectTo는 Supabase의 Redirect URLs에 등록돼 있어야 한다. */
export function authorizeUrl(supabaseUrl: string, redirectTo: string): string {
  const query = new URLSearchParams({ provider: "kakao", redirect_to: redirectTo })
  return `${supabaseUrl.replace(/\/$/, "")}/auth/v1/authorize?${query}`
}

/** 저장해 둔 세션 글자를 읽는다. 깨졌거나 형식이 다르면 null. */
export function readStoredSession(raw: string | null): Session | null {
  if (!raw) return null
  try {
    const value = JSON.parse(raw)
    if (
      typeof value?.access_token === "string" &&
      typeof value?.refresh_token === "string" &&
      typeof value?.user_id === "string" &&
      typeof value?.expires_at === "number"
    )
      return { access_token: value.access_token, refresh_token: value.refresh_token, expires_at: value.expires_at, user_id: value.user_id }
  } catch {
    /* 깨진 값은 로그아웃 상태로 본다 */
  }
  return null
}
