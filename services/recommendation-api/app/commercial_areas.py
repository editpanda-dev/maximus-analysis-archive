"""Exact WGS84 membership in the project's 786 official commercial polygons."""
import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from shapely import Point, STRtree, box
from shapely.geometry import shape
from shapely.ops import transform


class CommercialAreaDataError(ValueError):
    pass


@dataclass(frozen=True)
class CommercialArea:
    code: str
    name: str


class CommercialAreaIndex:
    def __init__(self, features):
        areas, geometries = [], []
        codes = set()
        for feature in features:
            properties = feature['properties']
            code, name = str(properties['area_code']), str(properties['area_name'])
            geometry = shape(feature['geometry'])
            if not code or not name or code in codes:
                raise CommercialAreaDataError('Missing or duplicate commercial area identity')
            if geometry.geom_type not in {'Polygon','MultiPolygon'} or geometry.is_empty or not geometry.is_valid:
                raise CommercialAreaDataError(f'Invalid commercial polygon: {code}')
            codes.add(code)
            areas.append(CommercialArea(code=code, name=name))
            geometries.append(geometry)
        self.areas = tuple(areas)
        self._bounds = {area.code:tuple(geometry.bounds) for area,geometry in zip(areas,geometries)}
        self._geometries = tuple(geometries)
        self._tree = STRtree(geometries)

    def bounds(self, code: str) -> tuple[float,float,float,float]:
        return self._bounds[code]

    def containing(self, longitude: float, latitude: float) -> list[CommercialArea]:
        if not math.isfinite(longitude) or not math.isfinite(latitude):
            return []
        # No buffer/nearest fallback. A polygon covers its boundary, not holes.
        indices = self._tree.query(Point(longitude, latitude), predicate='covered_by')
        return sorted((self.areas[int(i)] for i in indices), key=lambda area:area.code)

    def nearest(self, longitude: float, latitude: float, max_meters: float) -> tuple[CommercialArea, float] | None:
        """좌표에서 max_meters 안에 있는 가장 가까운 상권과 경계까지의 거리(m). 상권 안이면 거리 0.
        자주 가는 상권을 장소 검색으로 고를 때 쓴다. 추천 계산(containing)은 그대로 버퍼 없이 둔다."""
        if not math.isfinite(longitude) or not math.isfinite(latitude):
            return None
        ky = 110_540.0; kx = 111_320.0 * math.cos(math.radians(latitude))
        dx, dy = max_meters / kx, max_meters / ky
        candidates = self._tree.query(box(longitude - dx, latitude - dy, longitude + dx, latitude + dy))
        to_m = lambda x, y, z=None: ((x - longitude) * kx, (y - latitude) * ky)
        origin = Point(0, 0); best = None
        for i in candidates:
            meters = transform(to_m, self._geometries[int(i)]).distance(origin)
            if meters <= max_meters and (best is None or meters < best[1] or (meters == best[1] and self.areas[int(i)].code < best[0].code)):
                best = (self.areas[int(i)], round(meters, 1))
        return best


@lru_cache(maxsize=1)
def load_commercial_areas() -> CommercialAreaIndex:
    try:
        payload = json.loads((Path(__file__).parent/'assets/commercial_areas.geojson').read_text())
        if payload.get('crs',{}).get('properties',{}).get('name') != 'urn:ogc:def:crs:OGC:1.3:CRS84':
            raise CommercialAreaDataError('Expected longitude/latitude CRS84 polygons')
        index = CommercialAreaIndex(payload['features'])
        if len(index.areas) != 786:
            raise CommercialAreaDataError('Expected exactly 786 commercial areas')
        return index
    except (OSError, KeyError, ValueError) as error:
        raise CommercialAreaDataError('Commercial area dataset unavailable or invalid') from error
