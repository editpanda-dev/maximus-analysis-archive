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
