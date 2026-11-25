import asyncio
import httpx
import pytest
from app.kakao_client import KakaoClient


def test_provider_category_survives_parsing():
    place=KakaoClient._parse_place({'id':'1','place_name':'삼호마트 주차장','address_name':'서울','x':'127.05','y':'37.59','category_name':'교통,수송 > 교통시설 > 주차장','category_group_code':'PK6'})
    assert place.category_name=='교통,수송 > 교통시설 > 주차장'
    assert place.category_group_code=='PK6'


@pytest.mark.parametrize(('keyword','category'), [('맛집','FD6'),('카페','CE7'),('문화시설','CT1')])
def test_purpose_search_requests_real_category_not_just_broad_keyword(keyword, category):
    async def run():
        def provider(request):
            assert request.url.params.get('category_group_code') == category
            return httpx.Response(200, json={'documents':[{'id':'1','place_name':'해당 업종 장소','address_name':'서울','x':'127.05','y':'37.59'}]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
            places=await KakaoClient(api_key='test-key',http_client=http).search_places(keyword=keyword,latitude=37.59,longitude=127.05)
            assert [p.name for p in places]==['해당 업종 장소']
    asyncio.run(run())


def test_retail_search_is_limited_to_commercial_area_bounding_rectangle():
    async def run():
        def provider(request):
            assert request.url.params.get('rect')=='127.04,37.58,127.06,37.6'
            assert 'radius' not in request.url.params
            return httpx.Response(200,json={'documents':[]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
            await KakaoClient(api_key='test-key',http_client=http).search_places(keyword='의류',latitude=37.59,longitude=127.05,rect=(127.04,37.58,127.06,37.60))
    asyncio.run(run())
