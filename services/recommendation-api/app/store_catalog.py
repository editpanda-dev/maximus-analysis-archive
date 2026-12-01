"""Read-only, spatially prejoined public store inventory. No provider calls."""
import json
import sqlite3
from functools import lru_cache
from pathlib import Path
from .local_planning import BrowsePlace

CATALOG_PATH=Path(__file__).with_name('assets')/'store_catalog.sqlite3'
TAGS_PATH=Path(__file__).with_name('assets')/'store_tags.json'


@lru_cache(maxsize=1)
def load_review_tags(path=TAGS_PATH):
    """{소상공인 상가 ID: [리뷰 태그]}. 자산이 없으면 빈 사전 (태그 없이 동작)."""
    path=Path(path)
    if not path.exists(): return {}
    return json.loads(path.read_text(encoding='utf-8')).get('tags',{})


def classify_store(major, middle, minor):
    major,middle,minor=(s.strip() for s in (major,middle,minor))
    if any(word in minor for word in ('주차장','충전소','화장실')): return [],minor
    if major=='음식':
        if middle=='주점': return [],minor
        if middle=='비알코올' or any(word in minor for word in ('카페','커피','빵/','도넛','아이스크림','빙수','제과','디저트')):
            return ['cafe'],minor
        if middle in ('한식','중식','일식'): return ['food'],middle
        if middle=='서양식': return ['food'],'양식'
        if middle=='동남아시아': return ['food'],'아시안·세계식'
        return ['food'],minor
    if major=='소매':
        if middle=='담배 소매' or minor=='약국': return [],minor
        if middle=='섬유·의복·신발 소매': label='신발' if '신발' in minor else '옷' if '의류' in minor else minor
        elif middle=='식료품 소매' or minor in ('슈퍼마켓','편의점','대형마트'): label='식품'
        else: label=minor
        return ['shopping'],label
    if minor=='독서실/스터디 카페': return ['study'],minor
    if major=='예술·스포츠' and middle in ('도서관·사적지','영화·비디오 상영','유원지·오락'):
        if any(word in minor for word in ('유흥','성인','도박')): return [],minor
        return ['leisure'],minor
    return [],minor


class StoreCatalog:
    def __init__(self,path=CATALOG_PATH,tags=None): self.path=Path(path); self.tags=load_review_tags() if tags is None else tags

    def purpose_counts(self):
        counts={}
        with sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro',uri=True) as db:
            rows=db.execute("SELECT area_code,purposes,COUNT(*) FROM stores WHERE purposes!='[]' GROUP BY area_code,purposes").fetchall()
        for area,purposes,count in rows:
            target=counts.setdefault(area,{})
            for purpose in set(json.loads(purposes)):
                target[purpose]=target.get(purpose,0)+count
        return counts

    def area_hint(self,area_code,purpose=None,limit=3):
        """상권을 고를 때 구분에 쓰는 설명: 가게가 많은 도로 이름 2개, 가게 수, 예시로 보여 줄 가게 이름 몇 곳.
        "외대앞역 1번"과 "외대앞역 2번"처럼 이름만으로 구분하기 어려운 상권을 위한 것이다.
        예시 가게는 목적이 주어지면 그 목적 가게에서, 지점명("…점")이 붙은 가게를 먼저 고른다(인기 순위가 아니다)."""
        import re
        with sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro',uri=True) as db:
            rows=db.execute('SELECT place_name,address,purposes FROM stores WHERE area_code=? ORDER BY place_name,place_id',(area_code,)).fetchall()
        roads={}
        for _,address,_ in rows:
            match=re.search(r'(\S+?(?:대로|로|길))\s?\d',address or '')
            if match: roads[match.group(1)]=roads.get(match.group(1),0)+1
        names=[]
        for name,_,purposes in rows:
            tagged=json.loads(purposes)
            if (purpose in tagged if purpose else tagged) and name not in names: names.append(name)
        names.sort(key=lambda n:(not n.endswith('점'),len(n),n))
        return {'roads':[r for r,_ in sorted(roads.items(),key=lambda x:(-x[1],x[0]))[:2]],'store_count':len(rows),'examples':names[:limit]}

    def places(self,area_code,purposes):
        selected=list(dict.fromkeys(purposes))
        # mode=ro prevents accidentally creating an empty database if missing.
        with sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro',uri=True) as db:
            db.row_factory=sqlite3.Row
            rows=db.execute('SELECT * FROM stores WHERE area_code=? ORDER BY place_name,place_id',(area_code,)).fetchall()
        results=[]
        for row in rows:
            matched=[p for p in selected if p in json.loads(row['purposes'])]
            if matched:
                ids=json.loads(row['source_place_ids']) if 'source_place_ids' in row.keys() else [row['place_id']]
                tags=next((self.tags[i] for i in [row['place_id'],*ids] if i in self.tags),[]) if 'food' in matched else []
                results.append(BrowsePlace(place_id=row['place_id'],place_name=row['place_name'],address=row['address'],review_tags=tags,
                    destination_longitude=row['longitude'],destination_latitude=row['latitude'],
                    category_name=row['category_name'],subcategory=row['subcategory'],matched_purposes=matched,
                    location_detail=row['location_detail'] if 'location_detail' in row.keys() else '',
                    source_place_ids=ids))
        # 리뷰 태그가 붙은 식사 점포를 먼저 보여준다. '분위기 양호'(확률 0.7 이상)가 가장 앞. 나머지 순서는 이름순 그대로.
        results.sort(key=lambda p:(0 if '분위기 양호' in p.review_tags else 1 if p.review_tags else 2))
        return results
