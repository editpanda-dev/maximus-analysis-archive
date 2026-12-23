import { useState } from 'react'
import type { Season } from './season'
import './SeasonBanner.css'

export function SeasonBanner({ season, busy, onPick }: { season: Season; busy: boolean; onPick: () => void }) {
  const [motion, setMotion] = useState<'idle' | 'playing' | 'done'>('idle')
  const image = `/images/season/${season.id}`
  // '동작 줄이기' 설정이면 움직임 없이 끝난 장면만 보여준다.
  function play() {
    setMotion(window.matchMedia('(prefers-reduced-motion:reduce)').matches ? 'done' : 'playing')
  }
  return (
    <section className={`season-banner season-${season.id}`} aria-labelledby="season-title">
      <div className="season-scene">
        <picture>
          <source media="(max-width:480px) and (prefers-reduced-motion:reduce)" srcSet={`${image}-mobile.png`} />
          <source media="(max-width:480px)" srcSet={`${image}-mobile.webp`} />
          <source media="(prefers-reduced-motion:reduce)" srcSet={`${image}-desktop.png`} />
          <img src={`${image}-desktop.webp`} alt={season.scene} />
        </picture>
        <span
          className={`season-motion ${motion}`}
          style={{ backgroundImage: `url(${image}-motion.png)` }}
          onAnimationEnd={() => setMotion('done')}
        />
      </div>
      <button className="season-play" aria-label={season.motion} onClick={play} />
      <div className="season-copy">
        <h2 id="season-title">
          {season.title[0]}
          <br />
          {season.title[1]}
        </h2>
        <p className="season-long">{season.description}</p>
        <p className="season-short">{season.shortDescription}</p>
        <button onClick={onPick} disabled={busy}>
          {season.action}
        </button>
      </div>
    </section>
  )
}
