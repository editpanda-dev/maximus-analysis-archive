import os
from pathlib import Path
from collections.abc import AsyncIterator
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / '.env')
from contextlib import asynccontextmanager
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .kakao_client import KakaoClient, KakaoProviderError
from .live_models import (
    LiveDistrictRecommendationResponse,
    LiveRecommendationRequest,
    LiveRecommendationResponse,
    LiveAreaRecommendationResponse,
)
from .live_service import KakaoTransitRecommendationService
from .models import RecommendationRequest, RecommendationResponse
from .service import recommend
from .commercial_areas import CommercialAreaDataError
from .commercial_areas import load_commercial_areas
from .local_planning import load_planner,PlanningResponse,PlanningCoverageError
from .place_browsing import browse_area_places
from .store_catalog import StoreCatalog
import sqlite3


class HealthResponse(BaseModel):
    status: Literal["ok"]
    fixture: Literal[True]


app = FastAPI(title="어디가지 Recommendation API")
from .feedback import router as feedback_router
app.include_router(feedback_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[x.strip() for x in os.environ.get("WEB_ALLOWED_ORIGINS", "http://localhost:8443,http://127.0.0.1:8443").split(",") if x.strip()],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.get("/v1/origin-search")
async def origin_search(q: str = Query(min_length=1, max_length=100)):
    api_key = os.environ.get("KAKAO_REST_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(status_code=503, detail="Origin search is not configured.")
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                "https://dapi.kakao.com/v2/local/search/keyword.json",
                headers={"Authorization": f"KakaoAK {api_key}"},
                params={"query": q, "size": 10},
            )
            response.raise_for_status()
            return {"places": [{"name": p["place_name"], "address": p.get("road_address_name") or p.get("address_name", ""), "latitude": float(p["y"]), "longitude": float(p["x"]), "place_id": p["id"]} for p in response.json()["documents"]]}
    except httpx.HTTPError as error:
        raise HTTPException(status_code=502, detail="Origin search is temporarily unavailable.") from error


@app.get("/healthz", response_model=HealthResponse)
def healthz() -> HealthResponse:
    return HealthResponse(status="ok", fixture=True)


@app.post("/v1/recommendations", response_model=RecommendationResponse)
def recommendations(request: RecommendationRequest) -> RecommendationResponse:
    return recommend(request)


@asynccontextmanager
async def get_kakao_client():
    api_key = os.environ.get("KAKAO_REST_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(
            status_code=503,
            detail="Live recommendations are not configured.",
        )

    async with httpx.AsyncClient(timeout=10.0) as http_client:
        yield KakaoClient(api_key=api_key, http_client=http_client)


@asynccontextmanager
async def get_live_recommendation_service():
    async with get_kakao_client() as client:
        yield KakaoTransitRecommendationService(client)


@app.post('/v1/area-recommendations',response_model=PlanningResponse)
def area_recommendations(request: LiveRecommendationRequest):
    try:
        result=load_planner().recommend(request)
        result.live_route_enabled=os.environ.get('ENABLE_LIVE_ROUTE_LOOKUP')=='1'
        return result
    except PlanningCoverageError as error:
        raise HTTPException(422,str(error)) from error
    except (OSError,KeyError,ValueError,sqlite3.Error) as error:
        raise HTTPException(503,'상권 추천 데이터가 준비되지 않았습니다.') from error


@app.get('/v1/areas/search')
def area_search(q: str = Query(min_length=1, max_length=40), purpose: Literal['food', 'cafe', 'study', 'shopping', 'leisure'] | None = None):
    """초기 선호 상권 입력용 자동완성. 상권명·행정동에 입력어가 들어 있는 상권을 최대 8곳 돌려준다."""
    key = ''.join(q.split()); tokens = q.split()
    if not key:
        return {'areas': []}
    try:
        areas = load_planner().data['areas']
    except (OSError, KeyError, ValueError, sqlite3.Error) as error:
        raise HTTPException(503, '상권 목록을 잠시 사용할 수 없습니다.') from error
    hits = []
    for a in areas:
        name = ''.join(a['area_name'].split()); dong = ''.join(str(a.get('district_name', '')).split())
        rank = name_match(key, name)
        if rank in (0, 1):
            hits.append((rank, len(name), a))
        elif key in dong:
            hits.append((2, len(name), a))
        elif len(tokens) > 1 and all(t in name + dong for t in tokens):  # "성수 카페" → 성수동카페거리
            hits.append((3, len(name), a))
        elif rank is not None:  # 초성("ㄱㅎㄷ") 또는 조합 중인 글자("경희ㄷ")
            hits.append((rank, len(name), a))
    hits.sort(key=lambda h: (h[0], h[1], h[2]['area_name']))
    # 이름만으로 구분하기 어려운 상권(예: "외대앞역 1번"/"외대앞역 2번")을 위해 도로 이름과 예시 가게를 함께 준다.
    catalog = StoreCatalog()
    found = []
    for _, _, a in hits[:8]:
        try:
            hint = catalog.area_hint(a['area_code'], purpose)
        except (OSError, sqlite3.Error, ValueError):
            hint = {'roads': [], 'store_count': None, 'examples': []}
        found.append({'area_code': a['area_code'], 'area_name': a['area_name'], 'district_name': a['district_name'], **hint})
    return {'areas': found}


CHOSUNG = 'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'


def chosung(text: str) -> str:
    """'경희대' -> 'ㄱㅎㄷ'. 한글 음절이 아닌 글자는 그대로 둔다."""
    return ''.join(CHOSUNG[(ord(c) - 0xAC00) // 588] if '가' <= c <= '힣' else c for c in text)


def name_match(key: str, name: str) -> int | None:
    """자동완성 순위. 0 이름 앞부분 · 1 이름 중간 · 4 초성 · 5 입력 중인 마지막 자음까지 맞음. 안 맞으면 None.
    '경희ㄷ'처럼 한글을 조합하는 중이면 마지막 자음을 그 자리 음절의 초성과 비교한다."""
    if key in name:
        return 0 if name.startswith(key) else 1
    if key and all(c in CHOSUNG for c in key) and key in chosung(name):
        return 4
    if len(key) > 1 and key[-1] in CHOSUNG and key[:-1] in name:
        start = name.find(key[:-1])
        while start >= 0:
            nxt = start + len(key) - 1
            if nxt < len(name) and chosung(name[nxt]) == key[-1]:
                return 5
            start = name.find(key[:-1], start + 1)
    return None


SEED_MATCH_METERS = 300


@app.get('/v1/areas/resolve')
def area_resolve(latitude: float = Query(ge=33, le=39), longitude: float = Query(ge=124, le=132)):
    """자주 가는 곳을 장소 검색으로 골랐을 때, 그 좌표를 상권 하나로 바꾼다.
    상권 안이면 inside, 경계에서 300m 안이면 near, 그보다 멀면 out_of_range(추천 범위 밖)."""
    try:
        index = load_commercial_areas()
        areas = load_planner().areas
    except (CommercialAreaDataError, OSError, KeyError, ValueError) as error:
        raise HTTPException(503, '상권 경계를 잠시 사용할 수 없습니다.') from error
    found = index.nearest(longitude, latitude, SEED_MATCH_METERS)
    if found is None:
        return {'status': 'out_of_range', 'max_meters': SEED_MATCH_METERS}
    area, meters = found
    info = areas.get(area.code, {})
    return {'status': 'inside' if meters == 0 else 'near', 'distance_meters': meters,
            'area': {'area_code': area.code, 'area_name': area.name, 'district_name': info.get('district_name', '')}}


@app.post('/v1/areas/{area_code}/places')
async def area_places(area_code: str,request: LiveRecommendationRequest):
    area=load_planner().areas.get(area_code)
    if area is None: raise HTTPException(404,'Unknown commercial area')
    selected=request.purposes or [request.purpose]
    if any(p not in ('food','cafe','study','shopping','leisure') for p in selected):
        raise HTTPException(422,'Unsupported purpose')
    try:
        places=StoreCatalog().places(area_code,selected)
        return {'places':places,'place_count':len(places),'external_route_calls':0,'external_search_calls':0,'area_code':area_code,
            'source':'public_store_catalog','source_snapshot':'2026-06-30','operation_verified':False}
    except (sqlite3.Error,OSError) as error:
        raise HTTPException(503,'저장된 점포 목록을 잠시 사용할 수 없습니다.') from error


class RouteLookupRequest(LiveRecommendationRequest):
    area_code: str
    place_name: str
    destination_latitude: float
    destination_longitude: float


@app.post('/v1/route')
async def selected_place_route(request: RouteLookupRequest):
    if os.environ.get('ENABLE_LIVE_ROUTE_LOOKUP')!='1':
        raise HTTPException(503,'앱 내 실시간 경로 조회는 비활성 상태입니다. 카카오맵 길찾기를 이용해 주세요.')
    if request.area_code not in {a.code for a in load_commercial_areas().containing(request.destination_longitude,request.destination_latitude)}:
        raise HTTPException(422,'선택한 상권 밖의 장소입니다.')
    try:
        async with get_kakao_client() as client:
            route=await client.public_transit_route(origin_longitude=request.origin_longitude,origin_latitude=request.origin_latitude,destination_longitude=request.destination_longitude,destination_latitude=request.destination_latitude)
        if route is None: raise HTTPException(404,'확인된 경로가 없습니다. 카카오맵에서 확인해 주세요.')
        return {'place_name':request.place_name,'address':'','destination_latitude':request.destination_latitude,'destination_longitude':request.destination_longitude,'expected_travel_time_seconds':route.duration_seconds,'distance_meters':route.distance_meters,'route_steps':route.steps}
    except KakaoProviderError as error:
        status=429 if error.status_code==429 else 503 if error.status_code>=500 else 502
        raise HTTPException(status,'선택 장소의 경로를 조회하지 못했습니다.') from error


def reject_bulk_routes_in_production():
    if os.environ.get('VERCEL')=='1':
        raise HTTPException(410,'일괄 경로 조회는 중단됐습니다. 상권 추천 후 선택 장소의 경로만 확인해 주세요.')


@app.post('/v1/live-area-recommendations',response_model=LiveAreaRecommendationResponse)
async def live_area_recommendations(request: LiveRecommendationRequest):
    reject_bulk_routes_in_production()
    try:
        async with get_live_recommendation_service() as service:
            return await service.recommend_areas(request)
    except CommercialAreaDataError as error:
        raise HTTPException(503,'Commercial area dataset is unavailable.') from error
    except KakaoProviderError as error:
        status = 429 if error.status_code==429 else 503 if error.status_code>=500 else 502
        raise HTTPException(status,'Live recommendations are temporarily unavailable.') from error


@app.post(
    "/v1/live-recommendations", response_model=LiveRecommendationResponse
)
async def live_recommendations(
    request: LiveRecommendationRequest,
) -> LiveRecommendationResponse:
    reject_bulk_routes_in_production()
    try:
        async with get_live_recommendation_service() as service:
            return await service.recommend(request)
    except KakaoProviderError as error:
        if error.status_code == 429:
            status_code = 429
        elif 500 <= error.status_code <= 599:
            status_code = 503
        else:
            status_code = 502
        raise HTTPException(
            status_code=status_code,
            detail="Live recommendations are temporarily unavailable.",
        ) from error


@app.post(
    "/v1/live-district-recommendations",
    response_model=LiveDistrictRecommendationResponse,
)
async def live_district_recommendations(
    request: LiveRecommendationRequest,
) -> LiveDistrictRecommendationResponse:
    reject_bulk_routes_in_production()
    try:
        async with get_live_recommendation_service() as service:
            return await service.recommend_districts(request)
    except KakaoProviderError as error:
        if error.status_code == 429:
            status_code = 429
        elif 500 <= error.status_code <= 599:
            status_code = 503
        else:
            status_code = 502
        raise HTTPException(
            status_code=status_code,
            detail="Live recommendations are temporarily unavailable.",
        ) from error
