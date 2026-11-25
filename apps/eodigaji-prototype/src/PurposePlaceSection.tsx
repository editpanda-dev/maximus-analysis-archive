import type { ReactNode } from 'react'

export function PurposePlaceSection({label,count,multiple,children}:{label:string;count:number;multiple:boolean;children:ReactNode}) {
  const scroll=multiple && count>=5
  return <section className="purpose-place-section" aria-label={`${label} 점포 목록`}>
    <div className="places-heading"><h4>{label}</h4><span>{count}곳</span></div>
    {scroll && <p className="place-scroll-hint">목록 안에서 스크롤해 더 볼 수 있어요</p>}
    <div className={`place-list${scroll?' place-list-scroll':''}`}
      role={scroll?'region':undefined} aria-label={scroll?`${label} 점포 목록 스크롤`:undefined} tabIndex={scroll?0:undefined}>
      {children}
    </div>
  </section>
}
