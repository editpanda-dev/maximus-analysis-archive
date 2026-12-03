"""노출 정책: 점수 상위 풀 3곳 + 탐색 풀 2곳, 노출 확률 기록(IPS 보정용)."""
import json
import random
import sqlite3
from collections import Counter

import pytest

from app.live_models import LiveRecommendationRequest
from app.local_planning import LocalPlanner, mixed_exposure


def planner(n, seed=0):
    areas = [dict(area_code=f'A{i:02d}', area_name=f'A{i:02d}', district_name='회기동', latitude=37.59, longitude=127.05,
                  scores=dict.fromkeys(['cafe', 'food', 'study', 'shopping', 'leisure'], 100 - i),
                  eligible=dict.fromkeys(['cafe', 'food', 'study', 'shopping', 'leisure'], True)) for i in range(n)]
    times = [[900] * n]
    return LocalPlanner(dict(areas=areas, origins=[dict(origin_id='o', origin_name='회기역', latitude=37.59, longitude=127.05)],
                             periods={h: times for h in ('8', '14', '19')}), exposure='mixed', rng=random.Random(seed))


def request():
    return LiveRecommendationRequest(origin_name='출발', origin_latitude=37.59, origin_longitude=127.05, purposes=['cafe'], max_travel_time_minutes=20)


def test_three_from_top_pool_two_from_explore_pool_with_exact_probabilities():
    r = planner(30).recommend(request(), hour=8)
    assert r.exposure_policy == 'mixed_top_explore' and r.eligible_count == 30
    pools = Counter(a.exposure_pool for a in r.districts)
    assert pools == {'top': 3, 'explore': 2}
    assert len({a.area_code for a in r.districts}) == 5
    for a in r.districts:
        if a.exposure_pool == 'top':
            assert a.score_rank <= 20 and a.exposure_probability == pytest.approx(3 / 20) and a.exposure_pool_size == 20
        else:
            assert a.score_rank > 20 and a.exposure_probability == pytest.approx(2 / 10) and a.exposure_pool_size == 10


@pytest.mark.parametrize(('n', 'top', 'explore', 'p_top', 'p_explore'), [(4, 4, 0, 1.0, None), (21, 4, 1, 4 / 20, 1.0), (22, 3, 2, 3 / 20, 1.0)])
def test_short_pool_is_filled_from_the_other_pool(n, top, explore, p_top, p_explore):
    r = planner(n).recommend(request(), hour=8)
    assert Counter(a.exposure_pool for a in r.districts) == {k: v for k, v in (('top', top), ('explore', explore)) if v}
    for a in r.districts:
        assert a.exposure_probability == pytest.approx(p_top if a.exposure_pool == 'top' else p_explore)


def test_logged_probability_matches_observed_frequency_and_order_is_shuffled():
    p = planner(30, seed=7)
    seen, first = Counter(), Counter()
    runs = 4000
    for _ in range(runs):
        shown = p.recommend(request(), hour=8).districts
        seen.update(a.area_code for a in shown)
        first[shown[0].exposure_pool] += 1
    assert seen['A00'] / runs == pytest.approx(3 / 20, abs=0.02)
    assert seen['A25'] / runs == pytest.approx(2 / 10, abs=0.025)
    assert first['explore'] / runs == pytest.approx(2 / 5, abs=0.03)  # 첫 자리가 항상 상위 풀이 아님


def test_ranked_policy_keeps_previous_top5_behaviour():
    p = planner(30); p.exposure = 'ranked'
    r = p.recommend(request(), hour=8)
    assert [a.area_code for a in r.districts] == ['A00', 'A01', 'A02', 'A03', 'A04']
    assert all(a.exposure_pool == 'ranked' and a.exposure_probability == 1.0 for a in r.districts)


def test_empty_pool_returns_nothing():
    assert mixed_exposure([], random.Random(0)) == []


def test_feedback_snapshot_keeps_exposure_probability(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    path = tmp_path / 'exp.db'
    monkeypatch.delenv('VERCEL', raising=False); monkeypatch.delenv('DATABASE_URL', raising=False)
    monkeypatch.setenv('FEEDBACK_DB_PATH', str(path))
    shown = planner(30).recommend(request(), hour=8).districts
    body = {'participant': 'test', 'context': request().model_dump(), 'districts': [a.model_dump() for a in shown]}
    assert TestClient(app).post('/v1/feedback/requests', json=body).status_code == 200
    with sqlite3.connect(path) as db:
        saved = json.loads(db.execute('SELECT candidates FROM requests').fetchone()[0])
    assert [c['exposure_probability'] for c in saved] == [a.exposure_probability for a in shown]
    assert {c['exposure_pool'] for c in saved} == {'top', 'explore'}


def hidden_data(codes, low=True):
    return dict(criteria_version='test_v1', areas={c: dict(low=low, top20=False, a1=dict(cafe=0.9 - i * 0.01, food=0.9), n=dict(cafe=10, food=10)) for i, c in enumerate(codes)})


def test_one_explore_slot_comes_from_hidden_pool_with_exact_probabilities():
    p = planner(60); p.hidden = hidden_data([f'A{i:02d}' for i in range(15, 45)])  # 30곳이 조건 충족, 적합도는 A15가 가장 높음
    r = p.recommend(request(), hour=8)
    assert r.exposure_policy == 'mixed_top_hidden_explore' and r.hidden_criteria_version == 'test_v1'
    assert Counter(a.exposure_pool for a in r.districts) == {'top': 3, 'hidden': 1, 'explore': 1}
    for a in r.districts:
        if a.exposure_pool == 'hidden':  # 적합도 높은 10곳(A15~A24)
            assert 'A15' <= a.area_code <= 'A24' and a.exposure_probability == pytest.approx(1 / 10) and a.exposure_pool_size == 10
        elif a.exposure_pool == 'top':   # 숨은 풀을 뺀 나머지의 점수순 20곳(A00~A14, A25~A29)
            assert (a.area_code <= 'A14' or 'A25' <= a.area_code <= 'A29') and a.exposure_probability == pytest.approx(3 / 20)
        else:                            # 그 밖 30곳(A30~A59)
            assert a.area_code >= 'A30' and a.exposure_probability == pytest.approx(1 / 30, abs=1e-6) and a.exposure_pool_size == 30


def test_hidden_slot_exists_when_few_areas_are_eligible():
    p = planner(12); p.hidden = hidden_data(['A03', 'A07', 'A09'])  # 20분 조건처럼 적격 상권이 20곳보다 적을 때
    r = p.recommend(request(), hour=8)
    assert Counter(a.exposure_pool for a in r.districts) == {'top': 4, 'hidden': 1}
    for a in r.districts:
        assert a.exposure_probability == pytest.approx(1 / 3 if a.exposure_pool == 'hidden' else 4 / 9)


def test_hidden_slot_falls_back_to_explore_when_no_candidate():
    for hidden in (hidden_data([]), hidden_data(['A25', 'A26'], low=False)):  # 후보 없음 / 매출 하위 아님
        p = planner(30); p.hidden = hidden
        r = p.recommend(request(), hour=8)
        assert Counter(a.exposure_pool for a in r.districts) == {'top': 3, 'explore': 2}


def test_hidden_requires_fit_and_store_count_for_every_selected_purpose():
    p = planner(30)
    h = hidden_data(['A25', 'A26', 'A27'])
    h['areas']['A25']['n']['cafe'] = 4          # 목적 점포 5곳 미만
    h['areas']['A26']['a1']['cafe'] = 0.3       # 적합도 낮음
    h['areas']['A27']['top20'] = True           # 매출 상위 20곳
    p.hidden = h
    assert p.hidden_fit(['cafe']) == {}
    h['areas']['A25']['n']['cafe'] = 5
    assert list(p.hidden_fit(['cafe'])) == ['A25'] and list(p.hidden_fit(['cafe', 'food'])) == ['A25']
    h['areas']['A25']['n']['food'] = 0
    assert p.hidden_fit(['cafe', 'food']) == {}


def test_hidden_probability_matches_observed_frequency():
    p = planner(60, seed=3); p.hidden = hidden_data([f'A{i:02d}' for i in range(20, 30)])
    seen = Counter(); runs = 4000
    for _ in range(runs):
        seen.update(a.area_code for a in p.recommend(request(), hour=8).districts)
    assert seen['A22'] / runs == pytest.approx(1 / 10, abs=0.02)
    assert seen['A45'] / runs == pytest.approx(1 / 30, abs=0.012)
    assert seen['A05'] / runs == pytest.approx(3 / 20, abs=0.02)


def hidden_data_v2(codes, under=True, inert=False):
    return dict(criteria_version='test_v2', areas={c: dict(low=False, top20=False, a1=dict(cafe=0.9 - i * 0.01, food=0.9), n=dict(cafe=10, food=10),
                                                         under=dict(cafe=under, food=under), inert=dict(cafe=inert, food=inert)) for i, c in enumerate(codes)})


def test_v2_hidden_uses_mobility_not_sales():
    p = planner(30); p.hidden = hidden_data_v2(['A25', 'A26'])  # 매출 하위가 아니어도(low=False) 이동 자료로 저방문이면 후보
    assert set(p.hidden_fit(['cafe'])) == {'A25', 'A26'}
    for h in (hidden_data_v2(['A25'], under=False), hidden_data_v2(['A25'], inert=True)):  # 저방문이 아니거나 관성 상권이면 제외
        p.hidden = h
        assert p.hidden_fit(['cafe']) == {}


def test_v2_hidden_requires_under_for_every_selected_purpose():
    h = hidden_data_v2(['A25'])
    h['areas']['A25']['under']['food'] = False
    p = planner(30); p.hidden = h
    assert list(p.hidden_fit(['cafe'])) == ['A25'] and p.hidden_fit(['cafe', 'food']) == {}


def test_shipped_hidden_asset_is_v2():
    import json
    from pathlib import Path
    data = json.loads((Path(__file__).resolve().parents[1] / 'app/assets/hidden_areas.json').read_text(encoding='utf-8'))
    assert data['criteria_version'].startswith('serp_combined_v2')
    assert all('under' in a and 'inert' in a for a in data['areas'].values())
