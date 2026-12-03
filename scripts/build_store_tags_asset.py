"""점포 리뷰 태그를 추천 API 자산으로 만든다 (식사 점포만).

입력: 김건우 PR #10의 data/processed/store_level/recsys_v6/store_tags_v6.csv (index = 소상공인 상가 ID, 예: semas:MA0101...)
출력: services/recommendation-api/app/assets/store_tags.json  {"version", "source", "tags": {place_id: [태그, ...]}}

판정은 v6 그대로 쓴다.
  - 확률 태그는 tags 열(확률 0.7 이상 확정, 0.3~0.7 보류는 제외)과 '느좋' 열(v6 판정, R7 합의 반영)을 쓴다.
  - 야장·야외석, 이색 체험은 리뷰 문장 수 규칙으로 붙은 태그로 tags 열에 들어 있다.
  - 유흥 의심 등으로 제외(excluded)된 점포는 넣지 않는다.
  - 발표·보고서 명칭에 맞춰 '느좋'은 '분위기 양호'로 바꾼다.
리뷰 본문·발췌는 넣지 않는다(공개 저장소).

실행: python scripts/build_store_tags_asset.py <store_tags_v6.csv>
"""
import json, sys
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'services/recommendation-api/app/assets/store_tags.json'
ORDER = ['분위기 양호', '가성비 혼밥', '혼밥 감성', '가성비 감성', '데이트·기념일', '감성 모임', '단체 회식', '야장·야외석', '이색 체험', '조용한 작업 공간', '카공·스터디 모임']


def build(path):
    t = pd.read_csv(path, index_col=0, low_memory=False)
    t = t[~t.excluded.astype(bool)]
    out = {}
    for pid, tags, vibe in zip(t.index, t.tags.fillna(''), t['느좋'].astype(bool)):
        found = [x for x in str(tags).split('|') if x]
        if vibe: found.append('분위기 양호')
        if found: out[str(pid)] = sorted(set(found), key=lambda x: ORDER.index(x) if x in ORDER else len(ORDER))
    return out


if __name__ == '__main__':
    tags = build(sys.argv[1])
    OUT.write_text(json.dumps({'version': 'store_tags_v6_20261129', 'source': '김건우 PR #10 store_tags_v6.csv (네이버 플레이스 리뷰 기반, 식사 점포)',
                               'tags': tags}, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print(OUT, len(tags), sum('분위기 양호' in v for v in tags.values()))
