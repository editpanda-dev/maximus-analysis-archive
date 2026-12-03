"""Own-data planning; deliberately has no HTTP client or provider dependency."""
import json
import os
import math
import random
from datetime import datetime,timezone
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo
from pydantic import BaseModel,Field
from typing import Literal
from .live_models import LiveRecommendationRequest,SelectedPurpose

LABELS={'food':'식사','cafe':'카페','study':'공부','shopping':'쇼핑','leisure':'여가·문화'}


class PlanningCoverageError(ValueError): pass


class BrowsePlace(BaseModel):
    place_id: str
    place_name: str
    address: str
    category_name: str = ''
    subcategory: str = ''
    location_detail: str = ''
    source_place_ids: list[str] = Field(default_factory=list)
    destination_latitude: float
    destination_longitude: float
    matched_purposes: list[SelectedPurpose]=Field(default_factory=list)
    review_tags: list[str]=Field(default_factory=list)  # 리뷰 기반 점포 태그 (식사 점포, store_tags.json)


class PlannedArea(BaseModel):
    area_code: str
    area_name: str
    district_name: str
    estimated_access_seconds: int
    time_basis: Literal['static_model']='static_model'
    purpose_score: float
    matched_purposes: list[SelectedPurpose]
    places: list[BrowsePlace]=Field(default_factory=list)
    place_count: int|None=None
    places_loaded: bool=False
    recommendation_reason: str
    # 노출 기록(IPS 보정용). top = 점수 상위 풀에서 뽑힘, hidden = 숨은 상권 후보 풀에서 뽑힘, explore = 나머지 적격 상권에서 뽑힘, ranked = 점수순 상위 5
    exposure_pool: Literal['top','hidden','explore','ranked']='ranked'
    exposure_probability: float=1.0
    exposure_pool_size: int|None=None
    exposure_draws: int|None=None
    score_rank: int|None=None


class PlanningResponse(BaseModel):
    result_status: Literal['ok','no_eligible_candidates']
    districts: list[PlannedArea]
    grouping_unit: Literal['commercial_area']='commercial_area'
    ranking_basis: Literal['local_purpose_scores_static_access']='local_purpose_scores_static_access'
    queried_at: datetime
    fixture: Literal[False]=False
    external_route_calls: Literal[0]=0
    model_hour: int
    source_origin_name: str
    origin_connection_meters: int
    limitations: str
    live_route_enabled: bool=False
    exposure_policy: Literal['ranked','mixed_top_explore','mixed_top_hidden_explore']='ranked'
    eligible_count: int=0
    hidden_criteria_version: str|None=None


def meters(lon1,lat1,lon2,lat2):
    dlat=math.radians(lat2-lat1);dlon=math.radians(lon2-lon1)
    a=math.sin(dlat/2)**2+math.cos(math.radians(lat1))*math.cos(math.radians(lat2))*math.sin(dlon/2)**2
    return 6371000*2*math.asin(min(1,math.sqrt(a)))


SHOWN=5          # 한 번에 보여주는 상권 수
TOP_POOL=20      # 점수 상위 풀 크기
TOP_DRAWS=3      # 상위 풀에서 뽑는 수 (나머지 2곳은 탐색 풀에서)
HIDDEN_POOL=10   # 숨은 상권 후보 풀 크기 (A1 높은 순)
HIDDEN_DRAWS=1   # 탐색 2칸 중 숨은 상권 후보에서 뽑는 수
HIDDEN_MIN_A1=0.5    # 목적 적합도(A1 백분위) 하한
HIDDEN_MIN_STORES=5  # 목적 점포 수 하한 (잡음 기준)


def mixed_exposure(ranked,rng,*,shown=SHOWN,top_pool=TOP_POOL,top_draws=TOP_DRAWS,hidden=None,hidden_pool=HIDDEN_POOL,hidden_draws=HIDDEN_DRAWS):
    """점수 상위 top_pool곳에서 top_draws곳, 숨은 상권 후보 풀에서 hidden_draws곳, 나머지 적격 상권에서 남은 수를 비복원 무작위 추출.
    hidden은 {area_code: 적합도}이며, 적격 상권 중 적합도 높은 hidden_pool곳이 먼저 후보 풀이 된다.
    상위 풀은 그 나머지에서 점수순 top_pool곳이라 세 풀은 서로 겹치지 않는다(적격 상권이 적은 10·20분 조건에서도 숨은 상권 칸이 생긴다).
    hidden이 없거나 후보가 없으면 예전과 같이 상위 3 + 탐색 2. 한쪽 풀이 모자라면 다른 쪽에서 채운다.
    뽑는 수가 풀 크기에만 의존하므로 각 상권의 노출 확률은 정확히 draws/pool_size."""
    hid=[]
    if hidden:
        hid=sorted((a for a in ranked if a.area_code in hidden),key=lambda a:(-hidden[a.area_code],a.area_code))[:hidden_pool]
        chosen={a.area_code for a in hid}; ranked=[a for a in ranked if a.area_code not in chosen]
    top,rest=ranked[:top_pool],ranked[top_pool:]
    kt=min(top_draws,len(top)); kh=min(hidden_draws,len(hid),shown-kt); kr=min(shown-kt-kh,len(rest))
    extra=shown-kt-kh-kr
    add=min(extra,len(top)-kt); kt+=add; extra-=add
    add=min(extra,len(rest)-kr); kr+=add; extra-=add
    kh+=min(extra,len(hid)-kh)
    picked=[]
    for pool,k,name in ((top,kt,'top'),(hid,kh,'hidden'),(rest,kr,'explore')):
        for a in rng.sample(pool,k):
            picked.append(a.model_copy(update=dict(exposure_pool=name,exposure_probability=round(k/len(pool),6),exposure_pool_size=len(pool),exposure_draws=k)))
    rng.shuffle(picked)  # 화면 순서도 무작위 (위에 있어서 눌리는 효과 제거)
    return picked


class LocalPlanner:
    def __init__(self,data,*,purpose_counts=None,exposure='ranked',rng=None,hidden=None):
        self.data=data
        self.areas={a['area_code']:a for a in data['areas']}
        self.purpose_counts=purpose_counts
        self.exposure=exposure
        self.rng=rng or random.SystemRandom()
        self.hidden=hidden  # hidden_areas.json 내용 (없으면 숨은 상권 칸 없음)

    def hidden_fit(self,selected):
        """선택한 목적 전부에서 숨은 상권 조건을 채우는 상권의 {area_code: A1 백분위 평균}.
        v2 자료(under가 있음): 이동 자료로 7개월 이상 저방문이고 관성 상권이 아닌 곳. 매출 하위 여부는 보지 않는다.
        v1 자료(under가 없음): 매출 하위 50%인 곳."""
        if not self.hidden: return None
        out={}
        for code,a in self.hidden['areas'].items():
            if a['top20']: continue
            if 'under' in a:
                if not all(a['under'].get(p,False) and not a.get('inert',{}).get(p,False) for p in selected): continue
            elif not a['low']: continue
            if any(a['n'].get(p,0)<HIDDEN_MIN_STORES for p in selected): continue
            fits=[a['a1'].get(p,0) for p in selected]
            if min(fits)>=HIDDEN_MIN_A1: out[code]=sum(fits)/len(fits)
        return out

    def recommend(self,request: LiveRecommendationRequest,*,hour=None):
        selected=request.purposes or [request.purpose]
        if not all(p in LABELS for p in selected):
            raise PlanningCoverageError('현재 지원 목적은 식사·카페·공부·쇼핑·여가문화입니다.')
        distances=[meters(request.origin_longitude,request.origin_latitude,o['longitude'],o['latitude']) for o in self.data['origins']]
        oi=min(range(len(distances)),key=distances.__getitem__)
        if distances[oi]>600:
            raise PlanningCoverageError('현재 교통모형의 출발지 지원 범위 밖이에요. 동대문구 파일럿 출발지 근처에서 이용해 주세요.')
        hour=datetime.now(ZoneInfo('Asia/Seoul')).hour if hour is None else hour
        model_hour=min((8,14,19),key=lambda h:min(abs(hour-h),24-abs(hour-h)))
        offset=math.ceil(distances[oi]/1.2)
        output=[]
        for area,seconds in zip(self.data['areas'],self.data['periods'][str(model_hour)][oi]):
            if seconds<0: continue
            estimate=seconds+offset
            lower=max(0,request.max_travel_time_minutes-10)*60
            if estimate>request.max_travel_time_minutes*60 or (estimate<=lower and lower>0): continue
            matched=[p for p in selected if area['eligible'].get(p) and area['scores'].get(p) is not None]
            if not matched: continue
            if len(selected)>1:
                if len(matched)!=len(selected): continue
                values=[area['scores'][p] for p in selected]
                if any(not math.isfinite(v) or v<=0 for v in values): continue
                if self.purpose_counts is not None and any(self.purpose_counts.get(area['area_code'],{}).get(p,0)<1 for p in selected): continue
                score=len(values)/sum(1/v for v in values)
            else:
                score=area['scores'][matched[0]]
            labels=' + '.join(LABELS[p] for p in matched)
            partial=' 선택 목적 일부에만 적격이에요.' if len(matched)<len(selected) else ''
            output.append(PlannedArea(area_code=area['area_code'],area_name=area['area_name'],district_name=area['district_name'],estimated_access_seconds=estimate,purpose_score=round(score,2),matched_purposes=matched,
                recommendation_reason=f'{labels} 목적으로 둘러볼 상권이에요. 상권 대표 지점까지 교통모형상 약 {math.ceil(estimate/60)}분이에요.'+partial))
        output.sort(key=lambda a:(-len(a.matched_purposes),-a.purpose_score,a.estimated_access_seconds,a.area_code))
        output=[a.model_copy(update=dict(score_rank=i+1)) for i,a in enumerate(output)]
        if self.exposure=='mixed':
            hidden=self.hidden_fit(selected)
            shown=mixed_exposure(output,self.rng,hidden=hidden)
            policy='mixed_top_hidden_explore' if self.hidden else 'mixed_top_explore'
        else:
            shown=[a.model_copy(update=dict(exposure_pool_size=len(output),exposure_draws=min(SHOWN,len(output)))) for a in output[:SHOWN]]
            policy='ranked'
        return PlanningResponse(result_status='ok' if output else 'no_eligible_candidates',districts=shown,exposure_policy=policy,eligible_count=len(output),hidden_criteria_version=self.hidden['criteria_version'] if self.hidden and self.exposure=='mixed' else None,queried_at=datetime.now(timezone.utc),model_hour=model_hour,source_origin_name=self.data['origins'][oi]['origin_name'],origin_connection_meters=round(distances[oi]),
            limitations='기존 시간대별 정적 교통모형과 목적 점수 기반입니다. 시간은 상권 내부 대표 지점까지의 근사치이며 실시간 운행이나 개별 점포 경로가 아닙니다. 행정동명은 기존 상권 경계의 대표 행정동 기준입니다.')


@lru_cache(maxsize=1)
def load_planner():
    from .store_catalog import StoreCatalog
    assets=Path(__file__).parent/'assets'
    hidden_path=assets/'hidden_areas.json'
    hidden=json.loads(hidden_path.read_text(encoding='utf-8')) if hidden_path.exists() and os.environ.get('HIDDEN_SLOT','on')!='off' else None
    return LocalPlanner(json.loads((assets/'planning_data.json').read_text()),purpose_counts=StoreCatalog().purpose_counts(),exposure=os.environ.get('EXPOSURE_POLICY','mixed'),hidden=hidden)
