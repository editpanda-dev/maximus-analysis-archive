import { authConfigured, signInWithKakao, signOut, useUserId } from "./auth"

/** 첫 화면 상단의 로그인 버튼. 로그인 설정이 없는 빌드에서는 보이지 않는다. */
export function HeaderLogin() {
  const userId = useUserId()
  if (!authConfigured) return null
  return userId ? (
    <button type="button" className="header-login header-logout" onClick={() => void signOut()}>
      로그아웃
    </button>
  ) : (
    <button type="button" className="header-login" onClick={() => signInWithKakao("header")}>
      카카오 로그인
    </button>
  )
}
