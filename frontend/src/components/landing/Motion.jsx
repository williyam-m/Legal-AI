import { useRef } from 'react'
import Scene3D from './Scene3D'

/** Height of the sticky site header; pinned stages stick just below it. Keep in sync with motion.css. */
const HEADER = 64

/*
 * Scroll-linked building blocks for the landing pages. All motion is driven by `useScrollScenes()`
 * (see lib/scroll.js) through the `--p` / `--e` custom properties; styles live in styles/motion.css.
 */

/** Pinned hero: copy on the left, a 3D scene that takes centre stage as you scroll, then an outro line. */
export function ScrollHero({ variant, eyebrow, title, lede, actions, trust, outro, captions = [] }) {
  const track = useRef(null)
  return (
    <section ref={track} className="scroll-hero" data-scrub="pin" data-offset={HEADER}>
      <div className="stage">
        <Scene3D variant={variant} trackRef={track} />
        <div className="container">
          <div className="hero-copy">
            {eyebrow && <span className="eyebrow">{eyebrow}</span>}
            <h1 className="display">{title}</h1>
            {lede && <p className="lede">{lede}</p>}
            {actions && <div className="hero-cta">{actions}</div>}
            {trust && <div className="trust">{trust}</div>}
          </div>
        </div>
        {outro && <h2 className="hero-outro h2">{outro}</h2>}
        {captions.length > 0 && (
          <div className="hero-captions">
            {captions.map((c, i) => <span key={c} style={{ '--i': i }}>{c}</span>)}
          </div>
        )}
        <div className="scroll-cue" aria-hidden="true"><span />Scroll</div>
      </div>
    </section>
  )
}

/** A product panel that tilts in 3D as it travels through the viewport (flat when centred). */
export function Tilt({ children, flip = false }) {
  return <div className={`tilt ${flip ? 'flip' : ''}`} data-scrub="through">{children}</div>
}

/** Heading block whose lines rise into place with scroll. Children should carry the `sx` class. */
export function ScrubHead({ children, className = '' }) {
  return <div className={`scrub-head ${className}`} data-scrub data-span="0.55">{children}</div>
}

/** A statement whose words light up one by one as it scrolls into view. */
export function ScrubText({ text, className = '' }) {
  const words = text.split(' ')
  return (
    <p className={`scrub-text ${className}`} data-scrub data-span="0.95" style={{ '--n': words.length }}>
      {words.map((w, i) => <span key={i} style={{ '--i': i }}>{w} </span>)}
    </p>
  )
}

/** Pinned section whose cards travel sideways in a 3D arc as you scroll down. */
export function Rail({ kicker, title, steps, ink = false }) {
  return (
    <section className={`rail ${ink ? 'ink' : ''}`} data-scrub="pin" data-offset={HEADER} style={{ height: `calc(100vh + ${steps.length * 32}vh)` }}>
      <div className="rail-stage" style={{ '--n': steps.length }}>
        <div className="container rail-head">
          <span className="kicker">{kicker}</span>
          <h2 className="h2">{title}</h2>
        </div>
        <div className="rail-track">
          {steps.map(([t, s, Icon], i) => (
            <article key={t} className="rail-card" style={{ '--i': i }}>
              <div className="row between">
                <span className="rail-n">{String(i + 1).padStart(2, '0')}</span>
                {Icon && <span className="ic"><Icon /></span>}
              </div>
              <h4>{t}</h4>
              <p>{s}</p>
            </article>
          ))}
        </div>
        <div className="container"><div className="rail-progress"><span /></div></div>
      </div>
    </section>
  )
}

/** Feature grid whose cards fold up from the floor in sequence. */
export function FeatureGrid({ items }) {
  return (
    <div className="features" data-scrub data-span="0.85">
      {items.map(([Icon, title, text], i) => (
        <div key={title} className="feature" style={{ '--i': i }}>
          <span className="ic"><Icon /></span>
          <h4>{title}</h4>
          <p>{text}</p>
        </div>
      ))}
    </div>
  )
}

/** Icon + title + text list; items swing in from the side with scroll. */
export function Points({ items }) {
  return (
    <div className="points" data-scrub data-span="0.7">
      {items.map(([Icon, t, s], i) => (
        <div key={t} className="point" style={{ '--i': i }}>
          <span className="ic"><Icon /></span>
          <div><b>{t}</b><span>{s}</span></div>
        </div>
      ))}
    </div>
  )
}

/** Closing call to action that rises out of the page in 3D. */
export function CtaBand({ children, className = '' }) {
  return (
    <section className={`band cta-band ${className}`} data-scrub data-span="0.8">
      <div className="container narrow cta-inner">{children}</div>
    </section>
  )
}

/** Marquee whose offset also follows the scroll position. */
export function Ticker({ items }) {
  return (
    <div className="ticker" data-scrub="through" aria-hidden="true">
      <div className="ticker-shift">
        <div className="ticker-track">{[...items, ...items].map((t, i) => <span key={i}>{t}</span>)}</div>
      </div>
    </div>
  )
}
