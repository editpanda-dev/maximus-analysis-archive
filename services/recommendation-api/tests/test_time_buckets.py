import asyncio
import pytest
from pydantic import ValidationError
from app.live_models import LiveRecommendationRequest, KakaoPlace, KakaoTransitRoute
from app.live_service import KakaoTransitRecommendationService

class Client:
    async def public_transit_route(self, **kwargs):
        return KakaoTransitRoute(duration_seconds=int(round(kwargs['destination_longitude']-127,6)*1000000),distance_meters=1000)

@pytest.mark.parametrize('upper,expected',[(10,[0,600]),(20,[601,1200]),(30,[1201,1800])])
def test_bucket_boundaries_do_not_overlap(upper,expected):
    seconds=[0,600,601,1200,1201,1800,1801]
    places=[KakaoPlace(id=str(s),name=str(s),address='서울',latitude=37.59,longitude=127+s/1000000) for s in seconds]
    request=LiveRecommendationRequest(origin_name='회기역',origin_latitude=37.5897,origin_longitude=127.0578,purpose='cafe',max_travel_time_minutes=upper)
    result=asyncio.run(KakaoTransitRecommendationService(Client())._eligible_places(request=request,places=places))
    assert [p.expected_travel_time_seconds for p in result]==expected

@pytest.mark.parametrize('unsupported',[40,60])
def test_only_three_buckets_are_supported(unsupported):
    with pytest.raises(ValidationError):
        LiveRecommendationRequest(origin_name='회기역',origin_latitude=37.5897,origin_longitude=127.0578,purpose='cafe',max_travel_time_minutes=unsupported)
