import asyncio
from fastapi.testclient import TestClient
import httpx
from contextlib import asynccontextmanager
import app.main as main
import app.live_service as live_service
from app.main import app
from app.commercial_areas import CommercialAreaIndex
from app.live_models import LiveRecommendationRequest,KakaoPlace,KakaoTransitRoute,KakaoAdministrativeDistrict
from app.live_service import KakaoTransitRecommendationService


class Provider:
    async def search_places(self, **kwargs):
        # Same administrative dong, different official area membership.
        return [KakaoPlace(id=str(i),name=f'점포{i}',address='서울 회기동',latitude=37.59,longitude=x) for i,x in enumerate([127.05,127.055,127.06,127.08])]
    async def public_transit_route(self, **kwargs):
        return KakaoTransitRoute(duration_seconds=1500,distance_meters=2500)
    async def administrative_district(self, **kwargs):
        return KakaoAdministrativeDistrict(code='H1',name='회기동')


def index():
    def f(code,name,left,right):
        return {'properties':{'area_code':code,'area_name':name},'geometry':{'type':'Polygon','coordinates':[[[left,37.58],[right,37.58],[right,37.60],[left,37.60],[left,37.58]]]}}
    return CommercialAreaIndex([f('A','회기시장',127.049,127.056),f('B','회기역앞',127.059,127.065)])


def request():
    return LiveRecommendationRequest(origin_name='외대앞역',origin_latitude=37.5955,origin_longitude=127.0596,purposes=['cafe','food'],max_travel_time_minutes=30)


def test_same_dong_is_split_by_real_area_code_and_outside_store_never_added():
    result=asyncio.run(KakaoTransitRecommendationService(Provider()).recommend_areas(request(),area_index=index()))
    assert result.grouping_unit=='commercial_area'
    assert {d.area_code for d in result.districts}=={'A','B'}
    market=next(d for d in result.districts if d.area_code=='A')
    assert market.district_name=='회기동' and market.area_name=='회기시장'
    assert [p.place_name for p in market.places]==['점포0','점포1']
    assert all(p.place_name!='점포3' for d in result.districts for p in d.places)
    assert market.matched_purposes==['cafe','food']


def test_area_endpoint_validates_request_before_provider_configuration():
    response=TestClient(app).post('/v1/live-area-recommendations',json={**request().model_dump(),'purposes':[]})
    assert response.status_code==422


def test_area_http_response_preserves_code_and_membership_contract(monkeypatch):
    @asynccontextmanager
    async def context():
        yield KakaoTransitRecommendationService(Provider())
    monkeypatch.setattr(main,'get_live_recommendation_service',context)
    monkeypatch.setattr(live_service,'load_commercial_areas',index)
    response=TestClient(app).post('/v1/live-area-recommendations',json=request().model_dump())
    assert response.status_code==200
    data=response.json()
    assert data['grouping_unit']=='commercial_area'
    assert {d['area_code'] for d in data['districts']}=={'A','B'}
    assert all(d['membership_basis']=='official_polygon_covers' for d in data['districts'])
