export const purposeOptions = [
  { id: 'cafe', label: '카페' },
  { id: 'food', label: '식사' },
  { id: 'study', label: '공부' },
  { id: 'leisure', label: '여가·문화' },
  { id: 'shopping', label: '쇼핑' },
]

export function togglePurpose(selected: string[], id: string): string[] {
  return selected.includes(id) ? selected.filter(p => p !== id) : [...selected, id]
}

export function purposeLabel(selected: string[]): string {
  return selected.map(id => purposeOptions.find(p => p.id === id)?.label ?? id).join(' + ')
}
