from app.store_dedup import merge_store_candidates


def row(id,**extra):
    return dict(place_id=id,place_name='식당 종각점',address='서울 종로 1',longitude=127.0,latitude=37.57,
                category_name='음식 > 한식',subcategory='한식',purposes='["food"]',floor='1',unit='',building='',**extra)


def test_exact_location_and_category_match_is_one_display_record_with_all_source_ids():
    a=row('semas:a');b=row('semas:b')
    merged,review=merge_store_candidates([b,a])
    assert len(merged)==1
    assert merged[0]['place_id']=='semas:a'
    assert merged[0]['source_place_ids']==['semas:a','semas:b']
    assert merged[0]['location_detail']=='1층'
    assert not review


def test_different_or_unknown_floor_units_category_and_coordinates_are_not_merged():
    for field,value in [('floor','2'),('floor',''),('unit','102'),('category_name','소매 > 식품'),('longitude',127.0001)]:
        a=row('semas:a');b=row('semas:b');b[field]=value
        merged,review=merge_store_candidates([a,b])
        assert len(merged)==2
        assert review
    a=row('semas:a');b=row('semas:b');a['floor']=b['floor']=''
    merged,review=merge_store_candidates([a,b])
    assert len(merged)==2 and review


def test_same_brand_at_different_addresses_is_not_a_duplicate_candidate():
    a=row('semas:a');b=row('semas:b');b['address']='서울 종로 2'
    merged,review=merge_store_candidates([a,b])
    assert len(merged)==2 and not review
