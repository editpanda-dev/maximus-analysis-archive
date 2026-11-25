"""Conservative display grouping; not proof of legal business identity."""
from collections import defaultdict


def _text(value): return ' '.join(str(value or '').split())


def _location(row):
    floor=_text(row.get('floor'))
    floor_label=('지하층(층수 미상)' if floor=='지' else f'지하{floor[1:]}층' if floor.startswith('-') else floor if floor.endswith('층') else floor+'층') if floor else ''
    return ' '.join(x for x in (f'{_text(row.get("building"))}동' if _text(row.get('building')) else '',floor_label,f'{_text(row.get("unit"))}호' if _text(row.get('unit')) else '') if x)


def merge_store_candidates(rows):
    candidates=defaultdict(list)
    for row in rows: candidates[(_text(row['place_name']),_text(row['address']))].append(row)
    output=[];review=[]
    for (name,address),group in sorted(candidates.items()):
        buckets=defaultdict(list)
        for row in group:
            # Unknown floors remain separate, even if both unknown. No fuzzy
            # name/coordinate matching and no inferred latest/active record.
            key=(row['longitude'],row['latitude'],row['category_name'],row['purposes'],_text(row.get('floor')),_text(row.get('unit')),_text(row.get('building')))
            if not _text(row.get('floor')) or not name or not address: key+= (row['place_id'],)
            buckets[key].append(row)
        canonical_ids=[]
        for bucket in buckets.values():
            bucket=sorted(bucket,key=lambda row:row['place_id'])
            merged=dict(bucket[0]);merged['source_place_ids']=[row['place_id'] for row in bucket]
            merged['location_detail']=_location(merged)
            output.append(merged);canonical_ids.append(merged['place_id'])
        if len(group)>1 and len(buckets)>1:
            for row in group:
                review.append(dict(place_id=row['place_id'],place_name=row['place_name'],address=row['address'],category_name=row['category_name'],floor=row.get('floor',''),unit=row.get('unit',''),building=row.get('building',''),longitude=row['longitude'],latitude=row['latitude'],review_reason='층·호실·업종·좌표 차이 또는 층 정보 부족: 자동 병합 보류'))
    return sorted(output,key=lambda row:(row['place_name'],row['place_id'])),review
