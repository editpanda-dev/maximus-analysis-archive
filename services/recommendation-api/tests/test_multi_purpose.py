import asyncio
import pytest
from pydantic import ValidationError
from app.live_models import LiveRecommendationRequest, KakaoPlace, KakaoTransitRoute, KakaoAdministrativeDistrict
from app.live_service import KakaoTransitRecommendationService

BASE = dict(origin_name='회기역', origin_latitude=37.5897, origin_longitude=127.0578, max_travel_time_minutes=30)


def test_multiple_purposes_are_normalized_and_empty_or_conflicting_selection_rejected():
    request = LiveRecommendationRequest(**BASE, purposes=['cafe', 'food', 'cafe'])
    assert request.purposes == ['cafe', 'food']
    assert request.purpose == 'cafe'
    for extra in ({'purposes': []}, {'purposes': ['date']}, {'purpose':'study', 'purposes':['food']}):
        with pytest.raises(ValidationError):
            LiveRecommendationRequest(**BASE, **extra)


class Provider:
    async def search_places(self, *, keyword, **kwargs):
        # Same cafe is also returned for food: it must not be double-counted.
        ids = [1, 2, 3] if keyword == '카페' else [2, 4]
        return [KakaoPlace(id=str(i), name=f'장소{i}', address='서울', latitude=37.59, longitude=127.05+i*.001) for i in ids]

    async def public_transit_route(self, *, destination_longitude, **kwargs):
        i = round((destination_longitude-127.05)*1000)
        return KakaoTransitRoute(duration_seconds=1200+i*30, distance_meters=2000)

    async def administrative_district(self, *, longitude, **kwargs):
        i = round((longitude-127.05)*1000)
        # Identical display names must not combine different district codes.
        code = 'A' if i in [2,4] else str(i)
        return KakaoAdministrativeDistrict(code=code, name='같은이름동')


def test_combined_district_ranks_coverage_before_time_and_deduplicates_places():
    result = asyncio.run(KakaoTransitRecommendationService(Provider()).recommend_districts(
        LiveRecommendationRequest(**BASE, purposes=['cafe','food'])))
    assert len(result.districts) == 3
    first = result.districts[0]
    assert first.matched_purposes == ['cafe','food']
    assert first.place_count == 2
    assert [p.place_name for p in first.places] == ['장소2','장소4']
    assert first.places[0].matched_purposes == ['cafe','food']
    assert result.districts[1].matched_purposes == ['cafe']
    assert '일부' in result.districts[1].recommendation_reason


def test_leisure_uses_facility_keywords_not_literal_leisure_search():
    class Recording(Provider):
        def __init__(self): self.keywords=[]
        async def search_places(self, *, keyword, **kwargs):
            self.keywords.append(keyword)
            return await super().search_places(keyword=keyword, **kwargs)
    provider=Recording()
    asyncio.run(KakaoTransitRecommendationService(provider).recommend_districts(
        LiveRecommendationRequest(**BASE, purposes=['leisure'])))
    assert {'문화시설','공원'} <= set(provider.keywords)


def test_place_recommendation_endpoint_also_honors_all_selected_purposes():
    result=asyncio.run(KakaoTransitRecommendationService(Provider()).recommend(
        LiveRecommendationRequest(**BASE, purposes=['cafe','food'])))
    assert len(result.recommendations)==4
    shared=next(p for p in result.recommendations if p.place_name=='장소2')
    assert shared.matched_purposes==['cafe','food']
    assert any(p.place_name=='장소4' for p in result.recommendations)
