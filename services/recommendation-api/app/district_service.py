from .live_models import DistrictCandidate, DistrictRecommendation


def build_district_recommendations(
    candidates: list[DistrictCandidate], maximum_districts: int = 5
) -> list[DistrictRecommendation]:
    candidates_by_district: dict[str, list[DistrictCandidate]] = {}
    for candidate in candidates:
        candidates_by_district.setdefault(candidate.district_code, []).append(candidate)

    districts = []
    for district_candidates in candidates_by_district.values():
        unique_places = {}
        for candidate in district_candidates:
            place = candidate.place.model_copy(deep=True)
            key = (place.place_name, place.destination_latitude, place.destination_longitude)
            if key in unique_places:
                prior = unique_places[key]
                prior.matched_purposes = list(dict.fromkeys(prior.matched_purposes + place.matched_purposes))
            else:
                unique_places[key] = place
        sorted_places = sorted(
            unique_places.values(),
            key=lambda place: (
                place.expected_travel_time_seconds,
                place.distance_meters,
                place.place_name,
            ),
        )
        fastest_place = sorted_places[0]
        districts.append(
            DistrictRecommendation(
                district_name=district_candidates[0].district_name,
                fastest_travel_time_seconds=fastest_place.expected_travel_time_seconds,
                place_count=len(sorted_places),
                places=sorted_places,
                matched_purposes=list(dict.fromkeys(p for place in sorted_places for p in place.matched_purposes)),
            )
        )

    districts.sort(
        key=lambda district: (
            -len(district.matched_purposes),
            district.fastest_travel_time_seconds,
            -district.place_count,
            district.places[0].distance_meters,
            district.district_name,
        )
    )
    return districts[: min(5, max(1, maximum_districts))]
