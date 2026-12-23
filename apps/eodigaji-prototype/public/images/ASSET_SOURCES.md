# Illustrative photography

These locally saved photos are atmospheric prototype illustrations. They do not
depict or verify the Korean neighborhoods, venues, recommendations, opening hours,
or conditions shown by the application. Suggested UI label: `분위기 참고 이미지`.

Downloaded from the public Unsplash image CDN on 2026-11-03. Unsplash's general
license permits free commercial and non-commercial use:
https://unsplash.com/license

| Local file | Subject | Source |
| --- | --- | --- |
| `cafe.jpg` | Airy café with plants, hanging lights, and seating | https://images.unsplash.com/photo-1554118811-1e0d58224f24?auto=format&fm=jpg&fit=crop&w=1400&h=1000&q=80 |
| `dining.jpg` | Contemporary restaurant interior with warm wood and dark seating | https://images.unsplash.com/photo-1517248135467-4c7edcad34c4?auto=format&fm=jpg&fit=crop&w=1400&h=1000&q=80 |
| `walk.jpg` | Sunlit tree-lined park path with benches | https://images.unsplash.com/photo-1519331379826-f10be5486c6f?auto=format&fm=jpg&fit=crop&w=1200&h=857&q=75 |
| `coffee.jpg` | Friends holding coffee cups together | https://images.unsplash.com/photo-1495474472287-4d71bcdd2085?auto=format&fm=jpg&fit=crop&w=1400&h=1000&q=80 |

All files were visually inspected after download and are progressive JPEGs under
500 KB each. The first three are the primary UI assets; `coffee.jpg` is optional.

## 상권 카드 분위기 사진 (2026-12-03 추가)

추천 카드 사진이 4장뿐이라 반복이 심해, Unsplash 무료 라이선스 사진 74장을 목적별로 묶어 `src/moodPhotos.ts`에 넣었다
(식사 19, 카페 13, 공부 12, 쇼핑 16, 여가 14). 파일로 내려받지 않고 Unsplash 이미지 주소(`images.unsplash.com/photo-<id>`)를 그대로 쓴다.
상권 코드로 사진을 정해 같은 상권은 늘 같은 사진이 나오고, 한 화면 5장에는 같은 사진이 겹치지 않는다.
실제 상권을 찍은 사진이 아니므로 카드의 '분위기 이미지' 표시를 유지한다. 너무 어두운 사진 5장은 고르면서 뺐다.
검색어: korean restaurant, seoul cafe, library study, seoul shopping street, korean traditional market, seoul night street, seoul alley (license=free, 가로 사진).

## 상황 배너와 로딩 해파리 (2026-12-23 추가)

`season/`의 픽셀 배경은 프로젝트에서 직접 만든 그림이다(외부 그림 없음). 데스크톱은 148x44칸, 모바일은 70x98칸이고 화면에서 늘려 보여준다.
`.webp`는 움직이는 그림, `.png`는 '동작 줄이기' 설정에서 쓰는 멈춘 그림이다.
`-motion.png`는 배경을 누르면 나오는 모션이다. 한 칸 56x40, 줄 순서는 평소, 눌렀을 때, 끝난 뒤다.
`jellyfish-swim.webp`는 어디가지 로고 해파리가 헤엄치는 그림, `jellyfish-still.webp`는 멈춘 그림이다.
