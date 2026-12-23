import type { Season } from './season'
import './SeasonBanner.css'

export function SeasonBanner({ season, busy, onPick }: { season: Season; busy: boolean; onPick: () => void }) {
  const image = `/images/season/${season.id}`
  return (
    <section className={`season-banner season-${season.id}`} aria-labelledby="season-title">
      <picture>
        <source media="(max-width:480px) and (prefers-reduced-motion:reduce)" srcSet={`${image}-mobile.png`} />
        <source media="(max-width:480px)" srcSet={`${image}-mobile.webp`} />
        <source media="(prefers-reduced-motion:reduce)" srcSet={`${image}-desktop.png`} />
        <img src={`${image}-desktop.webp`} alt={season.scene} />
      </picture>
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
