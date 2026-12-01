import sqlite3

from app.store_catalog import StoreCatalog, classify_store


def test_purpose_classification_does_not_treat_bakery_bar_academy_as_meals_or_study():
    assert classify_store('음식','한식','백반/한정식') == (['food'],'한식')
    assert classify_store('음식','기타 간이','빵/도넛') == (['cafe'],'빵/도넛')
    assert classify_store('음식','주점','요리 주점')[0] == []
    assert classify_store('교육','일반 교육','입시·교과학원')[0] == []
    assert classify_store('예술·스포츠','도서관·사적지','독서실/스터디 카페')[0] == ['study']
    assert classify_store('소매','섬유·의복·신발 소매','여성 의류 소매업') == (['shopping'],'옷')
    assert classify_store('소매','종합 소매','슈퍼마켓') == (['shopping'],'식품')
    assert classify_store('시설관리·임대','기타','주차장')[0] == []


def test_catalog_returns_all_matching_stores_without_provider_or_fifteen_limit(tmp_path):
    path=tmp_path/'catalog.sqlite3'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE stores (area_code TEXT, place_id TEXT, place_name TEXT, address TEXT, longitude REAL, latitude REAL, category_name TEXT, subcategory TEXT, purposes TEXT)')
        db.executemany('INSERT INTO stores VALUES (?,?,?,?,?,?,?,?,?)',[
            ('A',f'semas:{i}',f'식당{i:02}','서울',127.05,37.59,'음식 > 한식','한식','["food"]') for i in range(40)
        ]+[
            ('A','semas:c','카페','서울',127.05,37.59,'음식 > 카페','카페','["cafe"]'),
            ('B','semas:out','다른 상권','서울',127.05,37.59,'음식 > 한식','한식','["food"]'),
        ])
    catalog=StoreCatalog(path)
    food=catalog.places('A',['food'])
    assert len(food)==40
    assert food[0].subcategory=='한식'
    assert all(p.matched_purposes==['food'] for p in food)
    assert len(catalog.places('A',['food','cafe','food']))==41
    assert catalog.places('unknown',['food'])==[]
    assert catalog.purpose_counts()=={'A':{'food':40,'cafe':1},'B':{'food':1}}


def test_review_tags_are_attached_to_food_places_and_tagged_places_come_first(tmp_path):
    path=tmp_path/'catalog.sqlite3'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE stores (area_code TEXT, place_id TEXT, place_name TEXT, address TEXT, longitude REAL, latitude REAL, category_name TEXT, subcategory TEXT, purposes TEXT)')
        db.executemany('INSERT INTO stores VALUES (?,?,?,?,?,?,?,?,?)',[
            ('A','semas:1','가','서울',127.05,37.59,'음식 > 한식','한식','["food"]'),
            ('A','semas:2','나','서울',127.05,37.59,'음식 > 한식','한식','["food"]'),
            ('A','semas:3','다','서울',127.05,37.59,'음식 > 한식','한식','["food"]'),
            ('A','semas:4','라','서울',127.05,37.59,'음식 > 카페','카페','["cafe"]'),
        ])
    tags={'semas:3':['분위기 양호','데이트·기념일'],'semas:2':['단체 회식'],'semas:4':['분위기 양호']}
    food=StoreCatalog(path,tags=tags).places('A',['food','cafe'])
    assert [p.place_name for p in food]==['다','나','가','라']
    assert food[0].review_tags==['분위기 양호','데이트·기념일'] and food[2].review_tags==[]
    assert food[3].review_tags==[]  # 카페 점포에는 식사 태그를 붙이지 않는다


def test_shipped_review_tag_asset_matches_catalog_ids():
    from app.store_catalog import load_review_tags
    tags=load_review_tags()
    assert len(tags)>10000 and all(k.startswith('semas:') for k in list(tags)[:50])
    assert sum('분위기 양호' in v for v in tags.values())>4000
