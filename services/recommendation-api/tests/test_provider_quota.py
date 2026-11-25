import asyncio
import httpx
import pytest
from app.kakao_client import KakaoClient,KakaoProviderError


def test_kakao_http_400_quota_error_is_rate_limit_not_missing_route():
    async def run():
        def provider(request):
            return httpx.Response(400,json={'code':-10,'msg':'API limit has been exceeded.'})
        async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as http:
            with pytest.raises(KakaoProviderError) as error:
                await KakaoClient(api_key='test',http_client=http).public_transit_route(origin_longitude=127.05,origin_latitude=37.59,destination_longitude=127.06,destination_latitude=37.60)
            assert error.value.status_code==429
    asyncio.run(run())
