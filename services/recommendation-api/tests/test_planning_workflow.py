import asyncio
from contextlib import asynccontextmanager
from fastapi.testclient import TestClient
import pytest
import app.main as main
from app.local_planning import LocalPlanner
from app.commercial_areas import CommercialAreaIndex
from app.live_models import KakaoPlace,KakaoTransitRoute
from test_local_planning import planner,request


def test_initial_planning_works_without_provider_and_bulk_routes_are_disabled(monkeypatch):
    monkeypatch.setattr(main,'load_planner',planner,raising=False)
    @asynccontextmanager
    async def forbidden():
        raise AssertionError('Recommendation must not contact provider')
        yield
    monkeypatch.setattr(main,'get_live_recommendation_service',forbidden)
    monkeypatch.setattr(main,'get_kakao_client',forbidden)
    c=TestClient(main.app)
    response=c.post('/v1/area-recommendations',json=request().model_dump())
    assert response.status_code==200
    assert response.json()['external_route_calls']==0
    monkeypatch.setenv('VERCEL','1')
    for path in ['/v1/live-area-recommendations','/v1/live-district-recommendations','/v1/live-recommendations']:
        assert c.post(path,json=request().model_dump()).status_code==410


def test_live_route_is_disabled_by_default_before_provider_is_opened(monkeypatch):
    monkeypatch.delenv('ENABLE_LIVE_ROUTE_LOOKUP',raising=False)
    payload={**request().model_dump(),'area_code':'A','place_name':'후보','destination_latitude':37.59,'destination_longitude':127.05}
    r=TestClient(main.app).post('/v1/route',json=payload)
    assert r.status_code==503
    assert '비활성' in r.json()['detail']


def test_store_listing_uses_saved_inventory_without_api_key_or_provider(monkeypatch):
    monkeypatch.delenv('KAKAO_REST_API_KEY',raising=False)
    @asynccontextmanager
    async def forbidden():
        raise AssertionError('Store listing must never open Kakao client')
        yield
    monkeypatch.setattr(main,'get_kakao_client',forbidden)
    response=TestClient(main.app).post('/v1/areas/3120039/places',json=request(purposes=['food']).model_dump())
    assert response.status_code==200
    data=response.json()
    assert len(data['places'])>15
    assert data['external_search_calls']==0 and data['external_route_calls']==0
    assert data['source_snapshot']=='2026-06-30'
    assert all(p['place_id'].startswith('semas:') and p['subcategory'] for p in data['places'])


def test_real_multi_purpose_planning_has_every_selected_store_type_without_provider(monkeypatch):
    from app.local_planning import load_planner
    from app.store_catalog import StoreCatalog
    @asynccontextmanager
    async def forbidden():
        raise AssertionError('Planning must not contact provider')
        yield
    monkeypatch.setattr(main,'get_kakao_client',forbidden)
    client=TestClient(main.app)
    for minutes in (10,20,30):
        payload={'origin_name':'한국외대 서울캠퍼스','origin_latitude':37.5973,'origin_longitude':127.0588,'purposes':['food','cafe'],'max_travel_time_minutes':minutes}
        response=client.post('/v1/area-recommendations',json=payload)
        assert response.status_code==200
        for area in response.json()['districts']:
            places=StoreCatalog().places(area['area_code'],['food','cafe'])
            assert all(any(purpose in p.matched_purposes for p in places) for purpose in ('food','cafe'))
            scores=load_planner().areas[area['area_code']]['scores']
            assert area['purpose_score']==round(2*scores['food']*scores['cafe']/(scores['food']+scores['cafe']),2)


def test_score_ranking_changes_with_purpose_and_combines_multiple_scores():
    p=planner()
    for h in p.data['periods']: p.data['periods'][h]=[[1500,1500,1500]]
    assert p.recommend(request(purposes=['cafe']),hour=8).districts[0].area_code=='A'
    assert p.recommend(request(purposes=['food']),hour=8).districts[0].area_code=='B'
    assert p.recommend(request(purposes=['cafe','food']),hour=8).districts[0].area_code=='C'


def test_enabled_selected_route_calls_provider_once_and_rejects_outside_first(monkeypatch):
    monkeypatch.setenv('ENABLE_LIVE_ROUTE_LOOKUP','1')
    idx=CommercialAreaIndex([{'properties':{'area_code':'A','area_name':'상권'},'geometry':{'type':'Polygon','coordinates':[[[127.04,37.58],[127.06,37.58],[127.06,37.60],[127.04,37.60],[127.04,37.58]]]}}])
    monkeypatch.setattr(main,'load_commercial_areas',lambda:idx)
    calls=[]
    class Provider:
        async def public_transit_route(self,**kwargs):
            calls.append(kwargs)
            return KakaoTransitRoute(duration_seconds=600,distance_meters=1500)
    @asynccontextmanager
    async def provider(): yield Provider()
    monkeypatch.setattr(main,'get_kakao_client',provider)
    payload={**request().model_dump(),'area_code':'A','place_name':'선택 점포','destination_latitude':37.59,'destination_longitude':127.05}
    client=TestClient(main.app)
    assert client.post('/v1/route',json=payload).status_code==200
    assert len(calls)==1
    payload['destination_longitude']=127.10
    assert client.post('/v1/route',json=payload).status_code==422
    assert len(calls)==1
