// 상황 배너에 나오는 문구와 나오는 때.
// 가게 수는 회기역에서 20~30분, 저녁 7시 기준으로 2026년 12월에 센 값이다. 출발지나 시간을 바꿔도 달라지지 않으므로 문구에 기준을 함께 적는다.
export type SeasonId = 'xmas' | 'rain' | 'exam' | 'cold' | 'night'
export type Season = {
  id: SeasonId
  title: [string, string]
  description: string
  shortDescription: string
  action: string
  purpose: 'food' | 'cafe'
  scene: string
  motion: string // 배경을 누르면 나오는 모션
}
export const seasons: Record<SeasonId, Season> = {
  xmas: { id: 'xmas', title: ['크리스마스에 뭐 먹지?', '파스타 먹으러 갈까요?'], description: '회기역에서 20~30분 거리에 파스타집 100곳이 있어요.', shortDescription: '회기역에서 20~30분 · 파스타집 100곳', action: '파스타 먹을 동네 보기', purpose: 'food', scene: '눈 내리는 밤, 트리와 불 켜진 집', motion: '눈사람 만들기' },
  rain: { id: 'rain', title: ['비 오니까', '파전 생각나죠?'], description: '회기역에서 20~30분, 전 부치는 집 36곳.', shortDescription: '회기역에서 20~30분 · 파전집 36곳', action: '파전 먹을 동네 보기', purpose: 'food', scene: '비 내리는 밤거리와 가로등, 작은 가게', motion: '개구리 우산 펴기' },
  exam: { id: 'exam', title: ['시험 기간인데,', '카공 어때요?'], description: '회기역에서 20~30분, 공부하기 좋은 카페 286곳.', shortDescription: '회기역에서 20~30분 · 카공하기 좋은 카페 286곳', action: '카공할 동네 보기', purpose: 'cafe', scene: '책장과 창밖의 달, 스탠드', motion: '책 쌓고 불 켜기' },
  cold: { id: 'cold', title: ['이렇게 추우면', '뜨끈한 국밥이죠.'], description: '회기역에서 20~30분, 국밥집과 칼국숫집 74곳.', shortDescription: '회기역에서 20~30분 · 국밥집·칼국숫집 74곳', action: '국물 먹으러 갈 동네 보기', purpose: 'food', scene: '눈 덮인 산과 김 나는 국밥집', motion: '뚝배기 뚜껑 열기' },
  night: { id: 'night', title: ['오늘 밤,', '야장 갈까요?'], description: '회기역에서 20~30분, 밖에 앉을 수 있는 곳 270곳.', shortDescription: '회기역에서 20~30분 · 야외 자리가 있는 곳 270곳', action: '야장 있는 동네 보기', purpose: 'food', scene: '알전구 달린 골목과 포장마차', motion: '폭죽 쏘기' },
}

// 날짜만으로 정할 수 있는 상황 하나를 고른다. 비 오는 날과 추운 날은 날씨 예보를 연결해야 자동으로 나온다.
export function seasonFor(now: Date): Season | null {
  const month = now.getMonth() + 1
  const day = now.getDate()
  if (month === 12 && day >= 20 && day <= 25) return seasons.xmas
  if (((month === 4 || month === 10) && day >= 15 && day <= 28) || ((month === 6 || month === 12) && day >= 8 && day <= 19)) return seasons.exam
  if ((month === 7 || month === 8) && now.getHours() >= 17) return seasons.night
  return null
}

// ?season=rain 처럼 주소에 적으면 날짜와 상관없이 그 상황을 보여준다. 다섯 화면을 확인할 때 쓴다.
export function currentSeason(search: string, now: Date): Season | null {
  const id = new URLSearchParams(search).get('season')
  return Object.values(seasons).find((s) => s.id === id) ?? seasonFor(now)
}
