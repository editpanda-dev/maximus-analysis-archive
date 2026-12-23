import './Hero.css'

const BUBBLES = 9

export function Hero() {
  return (
    <section className="hero" aria-labelledby="hero-title">
      <div className="hero-copy">
        <h1 id="hero-title">
          떠나고 싶은 마음,
          <br />
          그다음은 <span className="hero-word">어디가지?</span>
        </h1>
        <p>
          하고 싶은 것과 갈 수 있는 시간만 알려주세요.
          <br />
          아직 몰랐던, 오늘의 동네를 찾아드릴게요.
        </p>
      </div>
      <div className="hero-visual">
        <div className="hero-blob" />
        <picture>
          <source srcSet="/images/jellyfish-still.webp" media="(prefers-reduced-motion: reduce)" />
          <img className="hero-jellyfish" src="/images/jellyfish-swim.webp" alt="헤엄치는 해파리" fetchPriority="high" />
        </picture>
        <div className="hero-bubbles" aria-hidden="true">
          {Array.from({ length: BUBBLES }, (_, i) => <i key={i} />)}
        </div>
      </div>
    </section>
  )
}
