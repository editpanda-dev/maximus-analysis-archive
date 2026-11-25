import asyncio
from app.place_browsing import browse_area_places
from app.commercial_areas import CommercialAreaIndex
from app.live_models import KakaoPlace


def test_store_categories_are_preserved_and_parking_is_not_a_shopping_place():
    class Provider:
        async def search_places(self, **kwargs):
            return [
                KakaoPlace(id='mart',name='삼호마트',address='서울',latitude=37.59,longitude=127.05,category_name='가정,생활 > 슈퍼마켓'),
                KakaoPlace(id='parking',name='삼호마트 주차장',address='서울',latitude=37.59,longitude=127.05,category_name='교통,수송 > 교통시설 > 주차장'),
                KakaoPlace(id='parking-no-category',name='삼호마트 부설주차장',address='서울',latitude=37.59,longitude=127.05),
                KakaoPlace(id='food',name='삼호식당',address='서울',latitude=37.59,longitude=127.05,category_name='음식점 > 한식 > 육류,고기'),
            ]
    idx=CommercialAreaIndex([{'properties':{'area_code':'A','area_name':'상권'},'geometry':{'type':'Polygon','coordinates':[[[127.04,37.58],[127.06,37.58],[127.06,37.60],[127.04,37.60],[127.04,37.58]]]}}])
    places=asyncio.run(browse_area_places(Provider(),idx,{'area_code':'A','latitude':37.59,'longitude':127.05},['shopping','food']))
    by_id={p.place_id:p for p in places}
    assert 'parking' not in by_id and 'parking-no-category' not in by_id
    assert by_id['mart'].subcategory=='식품'
    assert by_id['food'].subcategory=='한식'
    assert by_id['food'].category_name=='음식점 > 한식 > 육류,고기'


def test_browsing_makes_only_bounded_searches_and_never_routes_outside_area():
    class Provider:
        def __init__(self): self.calls=[]
        async def search_places(self,**kwargs):
            self.calls.append(kwargs['keyword'])
            return [KakaoPlace(id='in',name='내부',address='서울',latitude=37.59,longitude=127.05),KakaoPlace(id='out',name='외부',address='서울',latitude=37.59,longitude=127.10)]
        async def public_transit_route(self,**kwargs): raise AssertionError('No route calls while browsing')
    idx=CommercialAreaIndex([{'properties':{'area_code':'A','area_name':'상권'},'geometry':{'type':'Polygon','coordinates':[[[127.04,37.58],[127.06,37.58],[127.06,37.60],[127.04,37.60],[127.04,37.58]]]}}])
    provider=Provider()
    places=asyncio.run(browse_area_places(provider,idx,{'area_code':'A','latitude':37.59,'longitude':127.05},['cafe','food','cafe']))
    assert len(provider.calls)==2
    assert [p.place_name for p in places]==['내부']
    assert places[0].matched_purposes==['cafe','food']
    assert 'expected_travel_time_seconds' not in places[0].model_dump()


def test_browsing_keeps_all_search_matches_in_name_order_without_recommendation_ranking():
    class Provider:
        async def search_places(self, **kwargs):
            if kwargs['keyword'] == '카페':
                return [KakaoPlace(id=str(i),name=f'점포{i:02}',address='서울',latitude=37.59,longitude=127.05) for i in range(35)]
            return [KakaoPlace(id='34',name='점포34',address='서울',latitude=37.59,longitude=127.05)]
    idx=CommercialAreaIndex([{'properties':{'area_code':'A','area_name':'상권'},'geometry':{'type':'Polygon','coordinates':[[[127.04,37.58],[127.06,37.58],[127.06,37.60],[127.04,37.60],[127.04,37.58]]]}}])
    places=asyncio.run(browse_area_places(Provider(),idx,{'area_code':'A','latitude':37.59,'longitude':127.05},['cafe','food']))
    assert len(places)==35
    assert [p.place_name for p in places]==[f'점포{i:02}' for i in range(35)]
    assert places[-1].matched_purposes==['cafe','food']


def test_shopping_merges_retail_searches_without_losing_cafe_or_polygon_filter():
    class Provider:
        def __init__(self): self.calls=[]
        async def search_places(self, **kwargs):
            keyword=kwargs['keyword'];self.calls.append(keyword)
            if keyword != '카페':
                assert kwargs.get('rect')==(127.04,37.58,127.06,37.60)
            names={'의류':'옷가게','잡화':'잡화점','화장품':'화장품점','신발':'신발가게','생활용품':'생활용품점','서점':'동네서점','마트':'동네마트','카페':'카페'}
            if keyword not in names:return []
            return [KakaoPlace(id=keyword,name=names[keyword],address='서울',latitude=37.59,longitude=127.05),KakaoPlace(id='shared',name='복합점포',address='서울',latitude=37.59,longitude=127.05),KakaoPlace(id='outside',name='외부점포',address='서울',latitude=37.59,longitude=127.10)]
        async def public_transit_route(self, **kwargs):raise AssertionError('No traffic calls')
    idx=CommercialAreaIndex([{'properties':{'area_code':'A','area_name':'상권'},'geometry':{'type':'Polygon','coordinates':[[[127.04,37.58],[127.06,37.58],[127.06,37.60],[127.04,37.60],[127.04,37.58]]]}}])
    provider=Provider()
    places=asyncio.run(browse_area_places(provider,idx,{'area_code':'A','latitude':37.59,'longitude':127.05},['shopping','cafe','shopping']))
    assert {p.place_name for p in places}=={'옷가게','잡화점','화장품점','신발가게','생활용품점','동네서점','동네마트','카페','복합점포'}
    assert len(provider.calls)==8
    assert len(set(provider.calls))==8
    assert next(p for p in places if p.place_id=='shared').matched_purposes==['shopping','cafe']
