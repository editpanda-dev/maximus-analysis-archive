import asyncio
from .local_planning import BrowsePlace

KEYWORDS={'food':'맛집','cafe':'카페','study':'스터디카페','shopping':'쇼핑','leisure':'문화시설'}
SHOPPING_KEYWORDS=('의류','잡화','화장품','신발','생활용품','서점','마트')


def place_subcategory(category):
    """Use provider evidence, never the search keyword, as a store's tag."""
    parts=[part.strip() for part in category.split('>') if part.strip()]
    for label in ('한식','중식','일식','양식'):
        if label in parts: return label
    for terms,label in (
        (('의류','옷가게','여성의류','남성의류'),'옷'),
        (('슈퍼마켓','마트','대형마트','식료품','식품판매'),'식품'),
    ):
        if any(part in terms for part in parts): return label
    return parts[-1] if parts else ''


def is_ancillary_place(place):
    parts=[part.strip() for part in place.category_name.split('>')]
    if place.category_group_code=='PK6' or any(part in ('주차장','주차시설','전기차충전소','화장실') for part in parts):
        return True
    # Fallback only when the provider supplied no category evidence.
    return not place.category_name and place.name.rstrip().endswith(('주차장','화장실','전기차충전소'))


async def browse_area_places(client,index,area,purposes):
    selected=list(dict.fromkeys(purposes))
    # Shopping is not a reliable store search term. Expand only this purpose
    # into a fixed retail vocabulary; no unbounded paging or route requests.
    searches=[(p,keyword) for p in selected for keyword in (SHOPPING_KEYWORDS if p=='shopping' else (KEYWORDS[p],))]
    semaphore=asyncio.Semaphore(4)
    async def search(purpose,keyword):
        async with semaphore:
            bounds={'rect':index.bounds(area['area_code'])} if purpose=='shopping' else {}
            return await client.search_places(keyword=keyword,longitude=area['longitude'],latitude=area['latitude'],**bounds)
    batches=await asyncio.gather(*(search(purpose,keyword) for purpose,keyword in searches))
    places={}
    for (purpose,_),batch in zip(searches,batches):
        for p in batch:
            if is_ancillary_place(p): continue
            if area['area_code'] not in {a.code for a in index.containing(p.longitude,p.latitude)}: continue
            if p.id not in places:
                places[p.id]=BrowsePlace(place_id=p.id,place_name=p.name,address=p.address,destination_latitude=p.latitude,destination_longitude=p.longitude,category_name=p.category_name,subcategory=place_subcategory(p.category_name))
            if purpose not in places[p.id].matched_purposes:
                places[p.id].matched_purposes.append(purpose)
    # This is a directory of purpose-matching search results, not a ranked
    # store recommender. Keep every matched result returned by the provider.
    return sorted(places.values(),key=lambda p:(p.place_name,p.place_id))
