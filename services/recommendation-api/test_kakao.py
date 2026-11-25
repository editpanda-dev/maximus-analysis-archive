import asyncio
import os

def load_env():
    with open(".env") as f:
        for line in f:
            if line.startswith("KAKAO_REST_API_KEY="):
                os.environ["KAKAO_REST_API_KEY"] = line.strip().split("=", 1)[1].strip('"')

from app.kakao_client import KakaoClient

async def main():
    load_env()
    client = KakaoClient(api_key=os.environ["KAKAO_REST_API_KEY"])
    print("--- Searching Places (Study Cafe) ---")
    places = await client.search_places(keyword="스터디카페", longitude=127.0276, latitude=37.4979)
    print(f"Found {len(places)} places")
    if places:
        p = places[0]
        print(f"Top place: {p.name} ({p.address}) at {p.latitude}, {p.longitude}")
        
        print("\n--- Getting Transit Route ---")
        try:
            route = await client.public_transit_route(
                origin_longitude=127.0276, origin_latitude=37.4979,
                destination_longitude=p.longitude, destination_latitude=p.latitude
            )
            if route:
                print(f"Transit Route: {route.duration_seconds}s, {route.distance_meters}m")
                for step in route.steps:
                    print(f" - {step.instruction} ({step.duration_seconds}s, {step.distance_meters}m, {step.transport_mode})")
            else:
                print("No transit route found.")
        except Exception as e:
            print(f"Transit route API failed: {e}")

asyncio.run(main())
