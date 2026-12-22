"""한 리뷰가 두 표에 있으면 본 수집의 방문 정보를 우선 사용한다."""
VISIT_ROWS = """
SELECT store_id,place_id,coalesce(nullif(naver_review_id,''),'r'||id) AS review_key,
       visit_categories,visit_datetime
FROM reviews
WHERE coalesce(visit_categories,'')<>'' OR coalesce(visit_datetime,'')<>''
UNION ALL
SELECT b.store_id,b.place_id,coalesce(nullif(b.naver_review_id,''),'b'||b.rowid),
       b.visit_categories,b.visit_datetime
FROM review_visit_info b
WHERE NOT EXISTS (
    SELECT 1 FROM reviews r WHERE r.store_id=b.store_id AND r.place_id=b.place_id
    AND r.naver_review_id=b.naver_review_id AND r.naver_review_id<>''
    AND (coalesce(r.visit_categories,'')<>'' OR coalesce(r.visit_datetime,'')<>'')
)
"""
