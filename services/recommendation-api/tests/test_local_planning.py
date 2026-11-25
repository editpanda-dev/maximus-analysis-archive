from app.local_planning import LocalPlanner,PlanningCoverageError
from app.live_models import LiveRecommendationRequest
import pytest


def planner():
    def area(code,cafe,food):
        return dict(area_code=code,area_name=code,district_name='회기동',latitude=37.59,longitude=127.05,scores=dict(cafe=cafe,food=food,study=10,shopping=10,leisure=10),eligible=dict.fromkeys(['cafe','food','study','shopping','leisure'],True))
    return LocalPlanner(dict(areas=[area('A',90,10),area('B',20,100),area('C',70,70)],origins=[dict(origin_id='o',origin_name='회기역',latitude=37.59,longitude=127.05)],periods={'8':[[300,900,1500]],'14':[[300,900,1500]],'19':[[300,900,1500]]}))


def request(minutes=30,purposes=None):
    return LiveRecommendationRequest(origin_name='출발',origin_latitude=37.59,origin_longitude=127.05,purposes=purposes or ['cafe'],max_travel_time_minutes=minutes)


@pytest.mark.parametrize(('minutes','expected'),[(10,'A'),(20,'B'),(30,'C')])
def test_static_time_buckets_and_no_invented_store_times(minutes,expected):
    result=planner().recommend(request(minutes),hour=8)
    assert [a.area_code for a in result.districts]==[expected]
    assert result.external_route_calls==0
    assert result.districts[0].places==[]
    assert result.districts[0].place_count is None
    assert result.districts[0].time_basis=='static_model'


def test_out_of_pilot_origin_is_rejected_instead_of_forcing_hoegi():
    with pytest.raises(PlanningCoverageError):
        planner().recommend(request().model_copy(update={'origin_latitude':37.334,'origin_longitude':127.267}),hour=8)


def test_user_facing_reason_omits_internal_score_but_keeps_purpose_and_time():
    area=planner().recommend(request(purposes=['cafe']),hour=8).districts[0]
    assert area.purpose_score>0
    assert '점수' not in area.recommendation_reason
    assert '카페' in area.recommendation_reason and '분' in area.recommendation_reason


def test_multiple_purposes_prefer_balanced_scores_over_high_arithmetic_mean():
    p=planner()
    for values in p.data['periods'].values(): values[0][:]=[1500,1500,1500]
    p.data['areas'][0]['scores'].update(food=100,cafe=30)
    p.data['areas'][1]['scores'].update(food=60,cafe=60)
    p.data['areas'][2]['scores'].update(food=80,cafe=0)
    result=p.recommend(request(purposes=['food','cafe']),hour=8)
    assert [a.area_code for a in result.districts]==['B','A']
    assert result.districts[0].purpose_score==60
    assert result.districts[1].purpose_score==46.15


def test_multiple_purposes_require_all_eligible_and_available_store_types():
    base=planner()
    for values in base.data['periods'].values(): values[0][:]=[1500,1500,1500]
    base.data['areas'][2]['eligible']['cafe']=False
    p=LocalPlanner(base.data,purpose_counts={'A':{'food':10,'cafe':0},'B':{'food':1,'cafe':1},'C':{'food':1,'cafe':1}})
    result=p.recommend(request(purposes=['food','cafe']),hour=8)
    assert [a.area_code for a in result.districts]==['B']
    assert result.districts[0].matched_purposes==['food','cafe']


def test_three_purposes_use_generalized_harmonic_mean_and_missing_inventory_is_not_filled():
    base=planner()
    for values in base.data['periods'].values(): values[0][:]=[1500,1500,1500]
    base.data['areas'][0]['scores'].update(food=30,cafe=60,study=90)
    p=LocalPlanner(base.data,purpose_counts={'A':{'food':1,'cafe':1,'study':1}})
    result=p.recommend(request(purposes=['food','cafe','study']),hour=8)
    assert [a.area_code for a in result.districts]==['A']
    assert result.districts[0].purpose_score==49.09
