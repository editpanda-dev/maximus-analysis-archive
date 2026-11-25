// Keep the original list rank: feedback snapshots use this order, not the
// visual position within each purpose section. A place can match both lists.
export function groupPlacesByPurpose<T extends { matched_purposes?: string[] }>(places:T[],purposes:string[]) {
  return [...new Set(purposes)].map(purpose=>({
    purpose,
    entries:places.map((place,index)=>({place,rank:index+1}))
      .filter(({place})=>place.matched_purposes?.includes(purpose)),
  }))
}
