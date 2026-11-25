import pytest
from app.commercial_areas import CommercialAreaIndex, load_commercial_areas


def feature(code, geometry, name='같은 상권'):
    return {'type':'Feature','properties':{'area_code':code,'area_name':name},'geometry':geometry}


def test_covers_boundary_excludes_hole_interior_and_outside_without_nearest_fallback():
    index=CommercialAreaIndex([feature('A',{'type':'Polygon','coordinates':[
        [[0,0],[4,0],[4,4],[0,4],[0,0]],
        [[1,1],[2,1],[2,2],[1,2],[1,1]],
    ]})])
    assert [a.code for a in index.containing(0,2)]==['A']
    assert [a.code for a in index.containing(1,1.5)]==['A']
    assert index.containing(1.5,1.5)==[]
    assert index.containing(4.001,2)==[]


def test_multipolygon_and_overlapping_different_codes_remain_separate():
    square=[[[0,0],[2,0],[2,2],[0,2],[0,0]]]
    index=CommercialAreaIndex([
        feature('A',{'type':'MultiPolygon','coordinates':[square,[[[3,3],[4,3],[4,4],[3,4],[3,3]]]]}),
        feature('B',{'type':'Polygon','coordinates':square}),
    ])
    assert sorted(a.code for a in index.containing(1,1))==['A','B']
    assert [a.code for a in index.containing(3.5,3.5)]==['A']
    assert index.containing(float('nan'),1)==[]


def test_rejects_duplicate_codes_or_invalid_polygon_instead_of_silent_membership():
    square={'type':'Polygon','coordinates':[[[0,0],[1,0],[1,1],[0,1],[0,0]]]}
    with pytest.raises(ValueError):
        CommercialAreaIndex([feature('A',square),feature('A',square)])
    with pytest.raises(ValueError):
        CommercialAreaIndex([feature('A',{'type':'Point','coordinates':[0,0]})])


def test_bundled_index_has_exactly_786_unique_real_areas():
    index=load_commercial_areas()
    assert len(index.areas)==786
    assert len({a.code for a in index.areas})==786
    assert any('회기' in a.name for a in index.areas)
