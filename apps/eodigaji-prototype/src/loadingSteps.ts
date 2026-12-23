// 추천을 기다리는 동안 보여주는 문구. 모델이 상권을 거르는 순서(시간, 목적, 숨은 동네)를 따른다.
// 계산은 미리 해 둔 값을 쓰므로 서버는 금방 답한다. 문구를 읽을 수 있게 단계마다 STEP_MS만큼 보여준다.
export const STEP_MS = 1800

export function loadingSteps(purposeLabels: string[], time: number) {
  const names = purposeLabels.join('·')
  return [
    { title: `${time - 10}–${time}분 안에 갈 수 있는 상권 추리는 중…`, detail: '최단경로 탐색 기법을 활용해서 이동 시간에 맞는 상권을 도출하는 중' },
    {
      title: `${names} 목적에 맞는 상권 추리는 중…`,
      detail: purposeLabels.length > 1
        ? `조화평균 기법을 활용해서 ${names} 점수를 합친 순위를 도출하는 중`
        : `백분위 점수화 기법을 활용해서 ${names} 상권의 순위를 도출하는 중`,
    },
    { title: '숨은 동네도 하나 살펴보는 중…', detail: '그래디언트 부스팅 기법을 활용해서 20대가 예상보다 덜 간 상권을 도출하는 중' },
  ]
}
