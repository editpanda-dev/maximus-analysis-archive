import { useEffect, useRef, useState } from 'react'
import { loadingSteps, STEP_MS } from './loadingSteps'
import './RecommendationLoading.css'

export function RecommendationLoading({ purposeLabels, time }: { purposeLabels: string[]; time: number }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [step, setStep] = useState(0)
  const steps = loadingSteps(purposeLabels, time)
  useEffect(() => {
    const el = dialog.current
    el?.showModal()
    const timer = setInterval(() => setStep((s) => Math.min(s + 1, 2)), STEP_MS)
    return () => {
      clearInterval(timer)
      el?.close()
    }
  }, [])
  return (
    <dialog ref={dialog} className="recommendation-loading" aria-label="추천을 찾는 중" onCancel={(e) => e.preventDefault()}>
      <picture>
        <source media="(prefers-reduced-motion:reduce)" srcSet="/images/jellyfish-still.webp" />
        <img src="/images/jellyfish-swim.webp" alt="" />
      </picture>
      <div role="status">
        <h2>{steps[step].title}</h2>
        <p>{steps[step].detail}</p>
      </div>
      <div className="loading-dots" aria-hidden="true">
        {steps.map((_, i) => (
          <span key={i} className={i === step ? 'current' : i < step ? 'done' : ''} />
        ))}
      </div>
    </dialog>
  )
}
