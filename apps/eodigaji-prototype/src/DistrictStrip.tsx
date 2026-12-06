import { useEffect, useRef, useState, type ReactNode } from 'react'

// 추천 카드 5장을 옆으로 천천히 흘려 보낸다. 맨 앞 칸이 계속 바뀌어 "1순위" 인상을 줄인다.
// - 카드 묶음을 한 번 더 그려(복제본) 끝에서 처음으로 끊김 없이 이어진다. 복제본은 보조기기와 탭 이동에서 숨긴다.
// - 마우스를 올리거나, 손가락으로 잡거나, 키보드로 카드에 들어오면 멈춘다. 손을 떼면 잠시 뒤 다시 흐른다.
// - 카드를 하나 고르면(상세를 보는 동안) 흐름을 멈춘다.
// - '동작 줄이기' 설정이면 흐르지 않고 복제본도 그리지 않는다.
const SPEED = 24 // px/s
const RESUME_MS = 3500

export function DistrictStrip({ renderCard, count, stopped }: { renderCard: (index: number, clone: boolean) => ReactNode; count: number; stopped: boolean }) {
  const list = useRef<HTMLDivElement>(null)
  const [reduce] = useState(() => typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches)
  const hold = useRef({ hover: false, touch: false, focus: false, until: 0 })
  const flowing = !reduce && count > 1

  useEffect(() => {
    if (!flowing || stopped) return
    const el = list.current
    if (!el) return
    let frame = 0, last = performance.now(), carry = 0
    const step = (now: number) => {
      const dt = Math.min(now - last, 64); last = now
      const h = hold.current
      if (!h.hover && !h.touch && !h.focus && now >= h.until) {
        const firstClone = el.querySelector<HTMLElement>('[data-clone="true"]')
        const first = el.firstElementChild as HTMLElement | null
        const span = firstClone && first ? firstClone.offsetLeft - first.offsetLeft : 0
        carry += SPEED * dt / 1000
        const move = Math.floor(carry); carry -= move
        if (move) el.scrollLeft += move
        if (span > 0 && el.scrollLeft >= span) el.scrollLeft -= span
      }
      frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
    return () => cancelAnimationFrame(frame)
  }, [flowing, stopped, count])

  const release = () => { hold.current.touch = false; hold.current.until = performance.now() + RESUME_MS }
  return (
    <div
      ref={list}
      className={`district-list${flowing && !stopped ? ' flowing' : ''}`}
      onPointerEnter={e => { if (e.pointerType === 'mouse') hold.current.hover = true }}
      onPointerLeave={e => { if (e.pointerType === 'mouse') hold.current.hover = false }}
      onPointerDown={() => { hold.current.touch = true }}
      onPointerUp={release}
      onPointerCancel={release}
      onWheel={() => { hold.current.until = performance.now() + RESUME_MS }}
      onFocus={() => { hold.current.focus = true }}
      onBlur={() => { hold.current.focus = false }}
    >
      {Array.from({ length: count }, (_, i) => renderCard(i, false))}
      {flowing && Array.from({ length: count }, (_, i) => renderCard(i, true))}
    </div>
  )
}
