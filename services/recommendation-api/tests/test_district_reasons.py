import asyncio
import sys
from pathlib import Path

import pytest


SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from app.live_models import (
    DistrictRecommendation,
    KakaoAdministrativeDistrict,
    KakaoPlace,
    KakaoTransitRoute,
    LiveRecommendation,
    LiveRecommendationRequest,
    RouteStep,
)
from app.live_service import KakaoTransitRecommendationService


class ReasonEvidenceClient:
    """Replace only the external Kakao operations; retain real eligibility/grouping."""

    def __init__(self, entries, transport_mode="transit"):
        self.entries = entries
        self.transport_mode = transport_mode
        self.places = [
            KakaoPlace(
                id=str(index),
                name=f"후보 장소 {index + 1}",
                address="서울 동대문구",
                latitude=37.595,
                longitude=127.06 + index / 1000,
            )
            for index in range(len(entries))
        ]

    async def search_places(self, **coordinates):
        return self.places

    def entry_at(self, longitude):
        return self.entries[
            next(
                index
                for index, place in enumerate(self.places)
                if place.longitude == longitude
            )
        ]

    async def public_transit_route(self, **coordinates):
        _, _, duration = self.entry_at(coordinates["destination_longitude"])
        return KakaoTransitRoute(
            duration_seconds=duration,
            distance_meters=1_200,
            steps=[
                RouteStep(
                    instruction="제공된 경로로 이동",
                    duration_seconds=duration,
                    distance_meters=1_200,
                    transport_mode=self.transport_mode,
                )
            ],
        )

    async def administrative_district(self, *, longitude, latitude):
        code, name, _ = self.entry_at(longitude)
        return KakaoAdministrativeDistrict(code=code, name=name)


def request(purpose="cafe", origin_name="회기역"):
    return LiveRecommendationRequest(
        origin_name=origin_name,
        origin_latitude=37.5897,
        origin_longitude=127.0578,
        purpose=purpose,
        max_travel_time_minutes=30,
    )


def test_legacy_district_payload_defaults_to_an_empty_serializable_reason():
    district = DistrictRecommendation(
        district_name="이문동",
        fastest_travel_time_seconds=1_440,
        place_count=1,
        places=[
            LiveRecommendation(
                place_name="후보 장소",
                address="서울 동대문구",
                destination_latitude=37.595,
                destination_longitude=127.06,
                expected_travel_time_seconds=1_440,
                distance_meters=1_200,
            )
        ],
    )

    assert district.model_dump()["recommendation_reason"] == ""


def test_reasons_use_each_districts_count_and_fastest_real_route_not_the_time_limit():
    service = KakaoTransitRecommendationService(
        ReasonEvidenceClient(
            [
                ("1", "이문동", 1_441),
                ("1", "이문동", 1_490),
                ("2", "회기동", 1_560),
            ]
        )
    )

    response = asyncio.run(service.recommend_districts(request()))
    districts = response.model_dump()["districts"]

    assert districts[0]["recommendation_reason"] == (
        "회기역에서 대표 장소까지 약 25분이며, 카페 검색 후보 중 "
        "이동시간 조건을 충족한 장소 2곳이 있어요."
    )
    assert districts[1]["recommendation_reason"] == (
        "회기역에서 대표 장소까지 약 26분이며, 카페 검색 후보 중 "
        "이동시간 조건을 충족한 장소 1곳이 있어요."
    )
    assert response.eligible_count == 3


@pytest.mark.parametrize(
    ("purpose", "label"),
    [
        ("food", "식사"),
        ("cafe", "카페"),
        ("date", "데이트"),
        ("shopping", "쇼핑"),
        ("culture", "문화·전시"),
        ("rest", "산책·휴식"),
        ("study", "공부"),
    ],
)
def test_reason_uses_the_requested_origin_and_korean_purpose_without_claiming_transit(
    purpose, label
):
    service = KakaoTransitRecommendationService(
        ReasonEvidenceClient([("1", "이문동", 1_440)], transport_mode="walking")
    )

    response = asyncio.run(
        service.recommend_districts(request(purpose, origin_name="외대앞역"))
    )

    assert response.districts[0].model_dump()["recommendation_reason"] == (
        f"외대앞역에서 대표 장소까지 약 24분이며, {label} 검색 후보 중 "
        "이동시간 조건을 충족한 장소 1곳이 있어요."
    )


def test_empty_live_results_still_return_no_districts():
    service = KakaoTransitRecommendationService(ReasonEvidenceClient([]))

    response = asyncio.run(service.recommend_districts(request()))

    assert response.result_status == "no_eligible_candidates"
    assert response.districts == []
