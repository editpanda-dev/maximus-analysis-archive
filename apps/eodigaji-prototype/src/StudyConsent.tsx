import { useEffect, useRef, useState } from "react"
import { apiBase } from "./explore"
import { stopFeedback } from "./feedback"
import { Icon } from "./ui"
import { SeedAreas } from "./SeedAreas"
import { authConfigured, loginError, loginReturnedFrom, signInWithKakao, signOut, useUserId } from "./auth"

export function StudyConsent() {
  const [enabled, setEnabled] = useState(
    () => localStorage.getItem("eodigaji-study-consent") === "yes",
  )
  const userId = useUserId()
  // 카카오 로그인에서 돌아오면 페이지가 새로 열리므로, 보던 패널을 다시 펼쳐 준다.
  const returned = loginReturnedFrom() === "study"
  const panel = useRef<HTMLDetailsElement>(null)
  useEffect(() => {
    if (returned) panel.current?.scrollIntoView({ block: "center" })
  }, [returned])
  const participating = Boolean(apiBase) && enabled
  return (
    <details className="study-consent" ref={panel} open={returned || undefined}>
      <summary>
        <span>더 나은 추천을 함께 만들어요</span>
        <span>
          {!apiBase
            ? "미리보기에서는 수집하지 않아요"
            : enabled
              ? "연구 참여 중"
              : "선택 참여"}
          <Icon name="chevron" size={12} />
        </span>
      </summary>
      <div className="study-content">
        <p>
          동의하면 익명 브라우저 ID, 목적·이동시간·반올림한 출발 좌표, 추천
          후보와 노출·클릭·지도 열기, 직접 입력한 자주 가는 상권을 저장합니다. 로그인하지 않으면 이름과 연락처는 수집하지
          않습니다.
        </p>
        <label>
          <input
            type="checkbox"
            disabled={!apiBase}
            checked={participating}
            onChange={(e) => {
              const yes = e.target.checked
              setEnabled(yes)
              localStorage.setItem("eodigaji-study-consent", yes ? "yes" : "no")
              if (!yes) stopFeedback()
            }}
          />
          추천 개선 연구에 참여할게요 (선택)
        </label>
        <p>다음 추천부터 적용됩니다. 체크를 해제하면 이후 수집이 중단됩니다.</p>
        {participating && authConfigured && (
          <div className="study-login">
            {userId ? (
              <>
                <span>카카오 계정으로 로그인했어요. 이 계정의 기록이 기기가 바뀌어도 이어집니다.</span>
                <button type="button" className="study-logout" onClick={() => void signOut()}>
                  로그아웃
                </button>
              </>
            ) : (
              <>
                <button type="button" className="kakao-login" onClick={() => signInWithKakao("study")}>
                  카카오로 로그인 (선택)
                </button>
                <span>
                  로그인하면 다른 기기에서도 기록이 이어집니다. 계정 확인을 위해 카카오 닉네임·프로필 사진·이메일이 로그인
                  서비스(Supabase)에 저장되고, 연구 기록에는 계정 번호만 연결됩니다.
                </span>
                {returned && loginError() && <span className="seed-error">{loginError()}</span>}
              </>
            )}
          </div>
        )}
        {/* 로그인을 쓰는 빌드에서는 조건 입력 아래 카드(SeedCard)에서 입력받는다. */}
        {participating && !authConfigured && <SeedAreas />}
      </div>
    </details>
  )
}
