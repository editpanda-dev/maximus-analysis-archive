import asyncio
import math
from datetime import datetime, timezone

from .kakao_client import KakaoClient, KakaoProviderError
from .district_service import build_district_recommendations
from .commercial_areas import CommercialAreaIndex, load_commercial_areas
from .live_models import (
    DistrictCandidate,
    KakaoPlace,
    KakaoTransitRoute,
    LiveDistrictRecommendationResponse,
    LiveRecommendation,
    LiveRecommendationRequest,
    LiveRecommendationResponse,
    RouteStep,
    AreaRecommendation,
    LiveAreaRecommendationResponse,
)


PURPOSE_KEYWORDS = {
    "food": "맛집",
    "cafe": "카페",
    "date": "데이트",
    "shopping": "쇼핑",
    "culture": "문화시설",
    "rest": "휴식",
    "study": "스터디카페",
    "leisure": "문화시설",
}
PURPOSE_LABELS = {
    "food": "식사",
    "cafe": "카페",
    "date": "데이트",
    "shopping": "쇼핑",
    "culture": "문화·전시",
    "rest": "산책·휴식",
    "study": "공부",
    "leisure": "여가·문화",
}
LIMITATIONS = (
    "카카오 대중교통 경로를 우선 사용합니다. 카카오가 경로를 제공하지 않는 가까운 장소는 "
    "직선 거리 기반 도보 예상으로 표시합니다. 실시간 도착예정, 혼잡도, 요금, "
    "환승 성공 여부는 보장하지 않습니다."
)
WALKING_METERS_PER_MINUTE = 80
EARTH_RADIUS_METERS = 6_371_000
TRAVEL_TIME_WINDOW_MINUTES = 10
SEARCH_RING_SAMPLE_COUNT = 16
SEARCH_RING_METERS_PER_MINUTE = 250
EXPANDED_SEARCH_PLACES_PER_CENTER = 3
SEARCH_RING_OFFSETS_FROM_WINDOW_START_MINUTES = (-5, 0)


class KakaoTransitRecommendationService:
    def __init__(
        self,
        client: KakaoClient,
        *,
        maximum_concurrent_routes: int = 4,
        maximum_recommendations: int = 5,
    ) -> None:
        self._client = client
        self._maximum_concurrent_routes = min(
            4, max(1, maximum_concurrent_routes)
        )
        self._maximum_recommendations = min(5, max(1, maximum_recommendations))
        self._route_semaphore = asyncio.Semaphore(self._maximum_concurrent_routes)

    async def recommend(
        self, request: LiveRecommendationRequest
    ) -> LiveRecommendationResponse:
        if len(request.purposes) > 1:
            unique = {}
            for purpose in request.purposes:
                single = LiveRecommendationRequest(**{**request.model_dump(exclude={'purposes'}), 'purpose':purpose})
                for place in await self._eligible_recommendations(single):
                    key = (place.place_name, place.destination_latitude, place.destination_longitude)
                    if key not in unique:
                        unique[key] = place
                    unique[key].matched_purposes.append(purpose)
            eligible = sorted(unique.values(), key=lambda p:(-len(p.matched_purposes),p.expected_travel_time_seconds,p.place_name))
        else:
            eligible = await self._eligible_recommendations(request)
        recommendations = eligible[: self._maximum_recommendations]

        return LiveRecommendationResponse(
            result_status="ok" if recommendations else "no_eligible_candidates",
            queried_at=datetime.now(timezone.utc),
            eligible_count=len(eligible),
            recommendations=recommendations,
            limitations=LIMITATIONS,
        )

    async def recommend_districts(
        self, request: LiveRecommendationRequest
    ) -> LiveDistrictRecommendationResponse:
        selected = request.purposes or [request.purpose]
        # Use the same route semaphore for all purposes within one request.
        purpose_slots = asyncio.Semaphore(2)
        async def for_purpose(purpose):
            async with purpose_slots:
                single = LiveRecommendationRequest(
                    **{**request.model_dump(exclude={'purposes'}), 'purpose': purpose}
                )
                eligible = await self._eligible_recommendations(single)
                for place in eligible:
                    place.matched_purposes = [purpose]
                return eligible, await self._district_candidates(eligible)
        batches = await asyncio.gather(*(for_purpose(purpose) for purpose in selected))
        candidates = [candidate for _, batch in batches for candidate in batch]
        districts = build_district_recommendations(candidates)
        for district in districts:
            travel_minutes = math.ceil(district.fastest_travel_time_seconds / 60)
            labels = '·'.join(PURPOSE_LABELS[p] for p in selected if p in district.matched_purposes)
            coverage = '선택 목적 모두' if len(district.matched_purposes) == len(selected) else '선택 목적 일부만'
            district.recommendation_reason = (
                f"{request.origin_name}에서 대표 장소까지 약 {travel_minutes}분이며, "
                f"{labels} 검색 후보 중 이동시간 조건을 충족한 장소 {district.place_count}곳이 있어요."
                + (f" {coverage} 확인됐어요." if len(selected)>1 else '')
            )

        return LiveDistrictRecommendationResponse(
            result_status="ok" if districts else "no_eligible_candidates",
            queried_at=datetime.now(timezone.utc),
            eligible_count=len({(p.place_name,p.destination_latitude,p.destination_longitude) for batch,_ in batches for p in batch}),
            districts=districts,
            limitations=LIMITATIONS,
        )

    async def recommend_areas(
        self, request: LiveRecommendationRequest, *, area_index: CommercialAreaIndex | None = None
    ) -> LiveAreaRecommendationResponse:
        request = LiveRecommendationRequest.model_validate(request.model_dump(exclude_unset=True))
        index = area_index if area_index is not None else load_commercial_areas()
        selected = request.purposes or [request.purpose]
        slots = asyncio.Semaphore(2)

        async def for_purpose(purpose):
            async with slots:
                single = LiveRecommendationRequest(**{**request.model_dump(exclude={'purposes'}),'purpose':purpose})
                places = await self._eligible_recommendations(single, area_index=index)
                candidates = []
                for place in places:
                    place.matched_purposes = [purpose]
                    for area in index.containing(place.destination_longitude, place.destination_latitude):
                        candidates.append(DistrictCandidate(district_code=area.code,district_name=area.name,place=place))
                return candidates

        batches = await asyncio.gather(*(for_purpose(purpose) for purpose in selected))
        by_code = {}
        for batch in batches:
            for candidate in batch:
                by_code.setdefault(candidate.district_code, []).append(candidate)
        groups = []
        for code, candidates in by_code.items():
            group = build_district_recommendations(candidates, maximum_districts=1)[0]
            groups.append(AreaRecommendation(**group.model_dump(), area_code=code, area_name=group.district_name))
        groups.sort(key=lambda group:(-len(group.matched_purposes),group.fastest_travel_time_seconds,-group.place_count,group.area_code))
        top = groups[:5]

        async def describe(group):
            place = group.places[0]
            async with self._route_semaphore:
                dong = await self._client.administrative_district(longitude=place.destination_longitude,latitude=place.destination_latitude)
            group.district_name = dong.name if dong else '행정동 미확인'
            labels = '·'.join(PURPOSE_LABELS[p] for p in selected if p in group.matched_purposes)
            partial = ' 선택 목적 일부만 확인됐어요.' if len(group.matched_purposes)<len(selected) else ''
            group.recommendation_reason = (
                f'{group.area_name} 경계 안에서 {labels} 검색 후보 {group.place_count}곳을 찾았어요. '
                f'대표 점포까지 약 {math.ceil(group.fastest_travel_time_seconds/60)}분이에요.'+partial
            )
        await asyncio.gather(*(describe(group) for group in top))
        unique_places={(c.place.place_name,c.place.destination_longitude,c.place.destination_latitude) for batch in batches for c in batch}
        return LiveAreaRecommendationResponse(
            result_status='ok' if top else 'no_eligible_candidates',
            queried_at=datetime.now(timezone.utc), eligible_count=len(unique_places),districts=top,
            limitations=LIMITATIONS+' 786개 공식 상권 경계 안의 검색 후보만 표시하며, 전체 입점 점포 목록은 아닙니다. 행정동명은 대표 점포 위치 기준입니다.'
        )

    async def _eligible_recommendations(
        self, request: LiveRecommendationRequest, *, area_index: CommercialAreaIndex | None = None
    ) -> list[LiveRecommendation]:
        # Legacy single-purpose callers may not send the new purposes field.
        request = LiveRecommendationRequest.model_validate(request.model_dump(exclude_unset=True))
        keywords = ['문화시설', '공원'] if request.purpose == 'leisure' else [PURPOSE_KEYWORDS[request.purpose]]
        batches = await asyncio.gather(*(self._client.search_places(
            keyword=keyword, longitude=request.origin_longitude,
            latitude=request.origin_latitude) for keyword in keywords))
        places = list({p.id:p for batch in batches for p in batch}.values())
        if area_index is not None:
            places = [p for p in places if area_index.containing(p.longitude,p.latitude)]
        if not places and area_index is None:
            return []
        eligible = await self._eligible_places(request=request, places=places)
        if eligible:
            return eligible

        expanded_places = await self._expanded_search_places(request)
        if area_index is not None:
            expanded_places = [p for p in expanded_places if area_index.containing(p.longitude,p.latitude)]
        return await self._eligible_places(request=request, places=expanded_places)

    async def _eligible_places(
        self, *, request: LiveRecommendationRequest, places: list[KakaoPlace]
    ) -> list[LiveRecommendation]:
        semaphore = self._route_semaphore

        async def recommendation_for(
            place: KakaoPlace,
        ) -> LiveRecommendation | None:
            async with semaphore:
                try:
                    route = await self._client.public_transit_route(
                        origin_longitude=request.origin_longitude,
                        origin_latitude=request.origin_latitude,
                        destination_longitude=place.longitude,
                        destination_latitude=place.latitude,
                    )
                except KakaoProviderError as error:
                    # A bad/unsupported route pair must not discard other live places.
                    # Rate limits and server failures remain visible to the HTTP boundary.
                    if error.status_code == 429 or error.status_code >= 500:
                        raise
                    return None
            if route is None:
                route = self._nearby_walking_route(request=request, place=place)
            if route is None:
                return None
            if route.duration_seconds <= self._minimum_travel_time_seconds(request) and request.max_travel_time_minutes > 10:
                return None
            if route.duration_seconds > request.max_travel_time_minutes * 60:
                return None
            return LiveRecommendation(
                place_name=place.name,
                address=place.address,
                destination_latitude=place.latitude,
                destination_longitude=place.longitude,
                expected_travel_time_seconds=route.duration_seconds,
                distance_meters=route.distance_meters,
                route_steps=route.steps,
            )

        routed = await asyncio.gather(
            *(recommendation_for(place) for place in places)
        )
        eligible = [recommendation for recommendation in routed if recommendation]
        eligible.sort(
            key=lambda recommendation: (
                recommendation.expected_travel_time_seconds,
                recommendation.distance_meters,
                recommendation.place_name,
            )
        )
        return eligible

    async def _expanded_search_places(
        self, request: LiveRecommendationRequest
    ) -> list[KakaoPlace]:
        keywords = ['문화시설', '공원'] if request.purpose == 'leisure' else [PURPOSE_KEYWORDS[request.purpose]]
        searches = await asyncio.gather(
            *(
                self._client.search_places(
                    keyword=keyword,
                    longitude=longitude,
                    latitude=latitude,
                )
                for keyword in keywords
                for longitude, latitude in self._travel_time_ring_centers(request)
            )
        )
        places_by_id: dict[str, KakaoPlace] = {}
        for places in searches:
            for place in places[:EXPANDED_SEARCH_PLACES_PER_CENTER]:
                places_by_id.setdefault(place.id, place)
        return list(places_by_id.values())

    @staticmethod
    def _travel_time_ring_centers(
        request: LiveRecommendationRequest,
    ) -> list[tuple[float, float]]:
        origin_latitude = math.radians(request.origin_latitude)
        centers = []
        window_start_minutes = max(
            0, request.max_travel_time_minutes - TRAVEL_TIME_WINDOW_MINUTES
        )
        for offset_minutes in SEARCH_RING_OFFSETS_FROM_WINDOW_START_MINUTES:
            radius_radians = (
                max(0, window_start_minutes + offset_minutes)
                * SEARCH_RING_METERS_PER_MINUTE
                / EARTH_RADIUS_METERS
            )
            for index in range(SEARCH_RING_SAMPLE_COUNT):
                bearing = 2 * math.pi * index / SEARCH_RING_SAMPLE_COUNT
                latitude = origin_latitude + radius_radians * math.cos(bearing)
                longitude = math.radians(request.origin_longitude) + (
                    radius_radians * math.sin(bearing) / math.cos(origin_latitude)
                )
                centers.append((math.degrees(longitude), math.degrees(latitude)))
        return centers

    @staticmethod
    def _minimum_travel_time_seconds(request: LiveRecommendationRequest) -> int:
        return max(0, request.max_travel_time_minutes - TRAVEL_TIME_WINDOW_MINUTES) * 60

    @staticmethod
    def _nearby_walking_route(
        *, request: LiveRecommendationRequest, place: KakaoPlace
    ) -> KakaoTransitRoute | None:
        latitude_delta = math.radians(place.latitude - request.origin_latitude)
        longitude_delta = math.radians(place.longitude - request.origin_longitude)
        origin_latitude = math.radians(request.origin_latitude)
        destination_latitude = math.radians(place.latitude)
        half_chord = (
            math.sin(latitude_delta / 2) ** 2
            + math.cos(origin_latitude)
            * math.cos(destination_latitude)
            * math.sin(longitude_delta / 2) ** 2
        )
        distance_meters = round(
            EARTH_RADIUS_METERS * 2 * math.atan2(math.sqrt(half_chord), math.sqrt(1 - half_chord))
        )
        duration_minutes = max(1, math.ceil(distance_meters / WALKING_METERS_PER_MINUTE))
        if duration_minutes > request.max_travel_time_minutes:
            return None

        duration_seconds = duration_minutes * 60
        return KakaoTransitRoute(
            duration_seconds=duration_seconds,
            distance_meters=distance_meters,
            steps=[
                RouteStep(
                    instruction=f"도보 약 {duration_minutes}분",
                    distance_meters=distance_meters,
                    duration_seconds=duration_seconds,
                    transport_mode="walking",
                )
            ],
        )

    async def _district_candidates(
        self, recommendations: list[LiveRecommendation]
    ) -> list[DistrictCandidate]:
        semaphore = asyncio.Semaphore(self._maximum_concurrent_routes)

        async def candidate_for(
            recommendation: LiveRecommendation,
        ) -> DistrictCandidate | None:
            async with semaphore:
                district = await self._client.administrative_district(
                    longitude=recommendation.destination_longitude,
                    latitude=recommendation.destination_latitude,
                )
            if district is None:
                return None
            return DistrictCandidate(
                district_code=district.code,
                district_name=district.name,
                place=recommendation,
            )

        resolved = await asyncio.gather(
            *(candidate_for(recommendation) for recommendation in recommendations)
        )
        return [candidate for candidate in resolved if candidate]
