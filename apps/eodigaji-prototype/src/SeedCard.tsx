import { useEffect, useRef, useState } from "react"
import { apiBase } from "./explore"
import { authConfigured, signInWithKakao, useUserId } from "./auth"
import { SeedAreas } from "./SeedAreas"

const SEEDS_KEY = "eodigaji-seeds-v2"
const DISMISSED_KEY = "eodigaji-seeds-popup-dismissed"

function read(key: string) {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

/**
 * "자주 가는 상권" 입력. 로그인한 사람에게 팝업으로 한 번 띄우고,
 * 조건 입력 아래에는 다시 열 수 있는 한 줄만 둔다. 로그인 전에는 그 한 줄이 로그인으로 이어진다.
 */
export function SeedCard() {
  const userId = useUserId()
  const dialog = useRef<HTMLDialogElement>(null)
  const [open, setOpen] = useState(false)
  const [saved, setSaved] = useState(() => Boolean(read(SEEDS_KEY)))

  // 로그인했고, 아직 입력한 적도 닫은 적도 없으면 한 번 자동으로 띄운다.
  useEffect(() => {
    if (userId && !read(SEEDS_KEY) && read(DISMISSED_KEY) !== "yes") setOpen(true)
  }, [userId])

  useEffect(() => {
    const el = dialog.current
    if (!el) return
    if (open && !el.open) el.showModal()
    if (!open && el.open) el.close()
  }, [open])

  if (!apiBase || !authConfigured) return null

  const close = () => {
    try {
      localStorage.setItem(DISMISSED_KEY, "yes")
    } catch {
      /* 저장이 막힌 브라우저에서는 다음 방문 때 다시 뜬다 */
    }
    setOpen(false)
  }

  return (
    <>
      <p className="seed-trigger">
        <span>자주 가는 상권을 알려 주시면 추천 개선에 쓰여요 (선택)</span>
        <button type="button" onClick={() => (userId ? setOpen(true) : signInWithKakao("gate"))}>
          {!userId ? "로그인하고 입력하기" : saved ? "입력한 상권 고치기" : "입력하기"}
        </button>
      </p>
      <dialog
        ref={dialog}
        className="seed-dialog"
        aria-labelledby="seed-dialog-title"
        onClose={close}
        onClick={(e) => {
          if (e.target === dialog.current) close() // 바깥 어두운 부분을 누르면 닫힌다
        }}
      >
        {open && (
          <div className="seed-dialog-body">
            <div className="seed-card-head">
              <strong id="seed-dialog-title">자주 가는 상권을 알려 주세요</strong>
              <span>선택</span>
              <button type="button" className="seed-dialog-close" aria-label="닫기" onClick={close}>
                ×
              </button>
            </div>
            <p className="seed-card-note">
              목적별로 자주 가는 곳을 1~2곳 적어 주시면 추천을 개선하는 연구에 쓰입니다. 입력한 상권은 계정 번호와 함께
              저장됩니다. 건너뛰어도 추천은 그대로 받을 수 있어요.
            </p>
            <SeedAreas
              onSaved={() => {
                setSaved(true)
                close()
              }}
            />
            <button type="button" className="seed-dialog-skip" onClick={close}>
              나중에 할게요
            </button>
          </div>
        )}
      </dialog>
    </>
  )
}
