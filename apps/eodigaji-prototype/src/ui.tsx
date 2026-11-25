import type { CSSProperties } from "react"

export type IconName = "arrow" | "pin" | "search" | "location" | "clock" | "coffee" | "food" | "book" | "heart" | "culture" | "leaf" | "bag" | "train" | "check" | "chevron" | "close" | "spark" | "walk"
const paths: Record<IconName, string> = {
  arrow: "M5 12h14m-6-6 6 6-6 6",
  pin: "M20 10c0 6-8 11-8 11S4 16 4 10a8 8 0 1 1 16 0ZM12 7a3 3 0 1 0 0 6 3 3 0 0 0 0-6",
  search: "m21 21-5-5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0",
  location:
    "M12 2v4m0 12v4M2 12h4m12 0h4M19 12a7 7 0 1 1-14 0 7 7 0 0 1 14 0M14 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0",
  clock: "M12 7v5l3 2M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0",
  coffee:
    "M4 8h12v7a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5ZM16 9h2a3 3 0 1 1 0 6h-2M7 2v3m4-3v3M2 22h18",
  food: "M5 3v7m3-7v7M2 3v7a3 3 0 0 0 6 0M5 13v9M19 3c-4 2-5 8-1 10h2M20 3v19",
  book: "M12 5c-3-2-6-2-10-1v16c4-1 7-1 10 1 3-2 6-2 10-1V4c-4-1-7-1-10 1Zm0 0v16",
  heart:
    "M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1.1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8",
  culture:
    "M3 21h18M4 10h16M5 10v11m5-11v11m4-11v11m5-11v11M2 7l10-5 10 5v3H2Z",
  leaf: "M5 20c7 1 15-3 15-16-12-1-17 5-15 12M3 22 15 10",
  bag: "M4 7h16l1 15H3ZM8 8V6a4 4 0 0 1 8 0v2",
  train:
    "M5 17h14V5c0-4-14-4-14 0ZM5 9h14M8 17l-3 5m11-5 3 5M8 13h.01M16 13h.01",
  check: "m5 12 4 4L19 6",
  chevron: "m9 5 7 7-7 7",
  close: "m6 6 12 12M6 18 18 6",
  spark: "m12 2 2.8 7.2L22 12l-7.2 2.8L12 22l-2.8-7.2L2 12l7.2-2.8Z",
  walk: "M14 3a1 1 0 1 0 0 .1M7 21l4-6m5 6-3-8 1-6-3 1-3 5m6-6 3 5 4 1",
}
export function Icon({
  name,
  size = 20,
  className = "",
  style,
}: {
  name: IconName
  size?: number
  className?: string
  style?: CSSProperties
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style}
      aria-hidden="true"
    >
      <path d={paths[name]} />
    </svg>
  )
}
export function Logo() {
  return (
    <span className="brand-lockup">
      <svg
        viewBox="0 0 40 44"
        width="33"
        height="36"
        fill="none"
        aria-hidden="true"
      >
        <path
          d="M20 3C10 3 4 9 4 17c0 11 16 24 16 24s16-13 16-24C36 9 30 3 20 3Z"
          fill="currentColor"
        />
        <path
          d="M12 19h15m-6-6 6 6-6 6"
          stroke="white"
          strokeWidth="3"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      <span>
        어디가지<span className="logo-dot">.</span>
      </span>
    </span>
  )
}
export const purposeIcons: Record<string, IconName> = {
  cafe: "coffee",
  food: "food",
  study: "book",
  leisure: "culture",
  shopping: "bag",
}
export const moodStories = [
  {
    purpose: "cafe",
    image: "/images/cafe.jpg",
    eyebrow: "COFFEE & A LITTLE PAUSE",
    title: "커피 한 잔, 낯선 동네에서",
    description: "늘 가던 카페를 벗어나는 작은 모험",
    tag: "카페 탐색",
    color: "peach",
  },
  {
    purpose: "food",
    image: "/images/dining.jpg",
    eyebrow: "A GOOD MEAL, A GOOD DAY",
    title: "오늘의 맛있는 핑계",
    description: "밥 한 끼를 위해 떠나도 괜찮으니까",
    tag: "맛있는 한 끼",
    color: "lavender",
  },
  {
    purpose: "leisure",
    image: "/images/walk.jpg",
    eyebrow: "TAKE THE SCENIC ROUTE",
    title: "목적 없이 걸어도 좋은 날",
    description: "가벼운 발걸음으로 일상의 반경 넓히기",
    tag: "산책과 휴식",
    color: "mint",
  },
]
