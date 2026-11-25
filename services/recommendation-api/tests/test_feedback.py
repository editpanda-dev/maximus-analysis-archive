from fastapi.testclient import TestClient
from app.main import app

def test_persistent_events_and_rank_validation(tmp_path,monkeypatch):
    monkeypatch.setenv('FEEDBACK_DB_PATH',str(tmp_path/'events.db'))
    c=TestClient(app)
    payload={'participant':'anonymous-test','context':{'origin_name':'회기역','origin_latitude':37.5897,'origin_longitude':127.0578,'purpose':'cafe','max_travel_time_minutes':30},'districts':[{'district_name':'회기동','fastest_travel_time_seconds':1200,'place_count':1,'places':[{'place_name':'test','address':'test','destination_latitude':37.59,'destination_longitude':127.05,'expected_travel_time_seconds':1200,'distance_meters':1000}]}]}
    r=c.post('/v1/feedback/requests',json=payload)
    assert r.status_code==200
    event={'id':'unique-event','request_id':r.json()['request_id'],'kind':'district_click','district_rank':1}
    assert c.post('/v1/feedback/events',json=event).status_code==200
    assert c.post('/v1/feedback/events',json=event).status_code==200
    import sqlite3,json
    with sqlite3.connect(tmp_path/'events.db') as db:
        assert db.execute('SELECT count(*) FROM events').fetchone()[0]==1
        ctx=json.loads(db.execute('SELECT context FROM requests').fetchone()[0])
        assert ctx['origin_latitude']==37.590
        assert ctx['origin_name']=='withheld'
    event['district_rank']=2
    assert c.post('/v1/feedback/events',json=event).status_code==422
    event['request_id']='missing'
    assert c.post('/v1/feedback/events',json=event).status_code==404


def test_candidate_snapshot_does_not_retain_origin_in_displayed_recommendation_reason(
    tmp_path, monkeypatch
):
    import json
    import sqlite3

    database_path = tmp_path / "reason-privacy.db"
    monkeypatch.setenv("FEEDBACK_DB_PATH", str(database_path))
    origin_name = "개인출발지_고유주소_8675309"
    candidate = {
        "district_name": "회기동",
        "fastest_travel_time_seconds": 1_440,
        "place_count": 1,
        "places": [
            {
                "place_name": "후보 카페",
                "address": "서울 동대문구 회기동",
                "destination_latitude": 37.59,
                "destination_longitude": 127.05,
                "expected_travel_time_seconds": 1_440,
                "distance_meters": 1_000,
                "route_steps": [],
            }
        ],
    }
    payload = {
        "participant": "anonymous-privacy-test",
        "context": {
            "origin_name": origin_name,
            "origin_latitude": 37.5897,
            "origin_longitude": 127.0578,
            "purpose": "cafe",
            "max_travel_time_minutes": 30,
        },
        "districts": [
            {
                **candidate,
                "recommendation_reason": (
                    f"{origin_name}에서 대표 장소까지 약 24분이며, 카페 검색 후보 중 "
                    "이동시간 조건을 충족한 장소 1곳이 있어요."
                ),
            }
        ],
    }

    response = TestClient(app).post("/v1/feedback/requests", json=payload)

    assert response.status_code == 200
    with sqlite3.connect(database_path) as database:
        row = database.execute(
            "SELECT * FROM requests WHERE id = ?", (response.json()["request_id"],)
        ).fetchone()
    assert row is not None
    assert origin_name not in json.dumps(row, ensure_ascii=False)
    assert json.loads(row[3])["origin_name"] == "withheld"
    candidate['matched_purposes'] = []
    for p in candidate['places']: p['matched_purposes'] = []
    assert json.loads(row[4]) == [candidate]


def test_candidate_snapshot_omits_all_route_geometry_and_keeps_other_route_facts(
    tmp_path, monkeypatch
):
    import copy
    import json
    import sqlite3

    database_path = tmp_path / "geometry-privacy.db"
    monkeypatch.setenv("FEEDBACK_DB_PATH", str(database_path))
    origin_latitude = 37.5897654
    origin_longitude = 127.0578123
    expected_candidate = {
        "district_name": "회기동",
        "fastest_travel_time_seconds": 1_440,
        "place_count": 2,
        "places": [
            {
                "place_name": f"후보 카페 {index + 1}",
                "address": "서울 동대문구 회기동",
                "destination_latitude": 37.59,
                "destination_longitude": 127.05,
                "expected_travel_time_seconds": 1_440,
                "distance_meters": 1_000,
                "route_steps": [
                    {
                        "instruction": "정류장까지 걷기",
                        "duration_seconds": 300,
                        "distance_meters": 200,
                        "transport_mode": "walking",
                    },
                    {
                        "instruction": "버스로 이동",
                        "duration_seconds": 1_140,
                        "distance_meters": 800,
                        "transport_mode": "transit",
                    },
                ],
            }
            for index in range(2)
        ],
    }
    candidate_with_geometry = copy.deepcopy(expected_candidate)
    for place in candidate_with_geometry["places"]:
        for step in place["route_steps"]:
            step["path_coordinates"] = [
                {"latitude": origin_latitude, "longitude": origin_longitude},
                {"latitude": 37.59, "longitude": 127.05},
            ]
    payload = {
        "participant": "anonymous-geometry-test",
        "context": {
            "origin_name": "회기역",
            "origin_latitude": origin_latitude,
            "origin_longitude": origin_longitude,
            "purpose": "cafe",
            "max_travel_time_minutes": 30,
        },
        "districts": [candidate_with_geometry],
    }

    response = TestClient(app).post("/v1/feedback/requests", json=payload)

    assert response.status_code == 200
    with sqlite3.connect(database_path) as database:
        context_json, candidates_json = database.execute(
            "SELECT context, candidates FROM requests WHERE id = ?",
            (response.json()["request_id"],),
        ).fetchone()
    assert json.loads(context_json)["origin_latitude"] == 37.590
    assert json.loads(context_json)["origin_longitude"] == 127.058
    assert str(origin_latitude) not in context_json + candidates_json
    assert str(origin_longitude) not in context_json + candidates_json
    expected_candidate['matched_purposes'] = []
    for p in expected_candidate['places']: p['matched_purposes'] = []
    assert json.loads(candidates_json) == [expected_candidate]
