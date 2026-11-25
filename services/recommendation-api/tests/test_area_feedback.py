import json
import sqlite3
from fastapi.testclient import TestClient
from app.main import app


def test_training_snapshot_preserves_area_identity_not_only_administrative_name(tmp_path,monkeypatch):
    path=tmp_path/'area.db'
    monkeypatch.delenv('VERCEL',raising=False)
    monkeypatch.setenv('FEEDBACK_DB_PATH',str(path))
    candidate={'district_name':'회기동','area_code':'A','area_name':'회기시장','membership_basis':'official_polygon_covers','fastest_travel_time_seconds':1500,'place_count':1,'places':[{'place_name':'후보','address':'서울','destination_latitude':37.59,'destination_longitude':127.05,'expected_travel_time_seconds':1500,'distance_meters':2000}]}
    response=TestClient(app).post('/v1/feedback/requests',json={'participant':'test','context':{'origin_name':'외대앞역','origin_latitude':37.5955,'origin_longitude':127.0596,'purposes':['cafe'],'max_travel_time_minutes':30},'districts':[candidate]})
    assert response.status_code==200
    with sqlite3.connect(path) as db:
        context,candidates=db.execute('SELECT context,candidates FROM requests').fetchone()
    assert json.loads(context)['purposes']==['cafe']
    assert json.loads(candidates)[0]['area_code']=='A'
    assert json.loads(candidates)[0]['area_name']=='회기시장'
