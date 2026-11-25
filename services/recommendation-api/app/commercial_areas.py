"""Exact WGS84 membership in the project's 786 official commercial polygons."""
import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from shapely import Point, STRtree
from shapely.geometry import shape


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
        self._tree = STRtree(geometries)

    def bounds(self, code: str) -> tuple[float,float,float,float]:
        return self._bounds[code]

    def containing(self, longitude: float, latitude: float) -> list[CommercialArea]:
        if not math.isfinite(longitude) or not math.isfinite(latitude):
            return []
        # No buffer/nearest fallback. A polygon covers its boundary, not holes.
        indices = self._tree.query(Point(longitude, latitude), predicate='covered_by')
        return sorted((self.areas[int(i)] for i in indices), key=lambda area:area.code)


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
