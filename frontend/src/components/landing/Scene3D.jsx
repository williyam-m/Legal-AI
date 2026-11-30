import { useEffect, useRef } from 'react'
import { easeInOut, easeOut, registerScrub } from '../../lib/scroll'

/*
 * Monochrome 3D scenes for the landing pages, scrubbed by scroll position.
 *
 *   scales  - scales of justice: spins, then the beam settles into balance   (home)
 *   docs    - a messy pile of papers rises into an ordered case timeline      (clients)
 *   court   - a courthouse builds itself column by column                    (lawyers)
 *
 * three.js is loaded on demand so it never weighs down the rest of the app. Colours follow the
 * active light/dark theme. If WebGL is unavailable the scene simply doesn't render.
 */

const clamp = (v) => (v < 0 ? 0 : v > 1 ? 1 : v)
const seg = (p, a, b) => clamp((p - a) / (b - a))
const lerp = (a, b, t) => a + (b - a) * t

export default function Scene3D({ variant, trackRef }) {
  const host = useRef(null)
  useEffect(() => {
    let disposed = false
    let teardown = () => {}
    import('three')
      .then((THREE) => {
        if (disposed || !host.current) return
        teardown = mount(THREE, host.current, variant, trackRef?.current || host.current)
      })
      .catch(() => {})
    return () => { disposed = true; teardown() }
  }, [variant, trackRef])
  return <div ref={host} className="scene3d" aria-hidden="true" />
}

function mount(THREE, host, variant, track) {
  let renderer
  try {
    renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'low-power' })
  } catch {
    return () => {}
  }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75))
  renderer.setClearColor(0x000000, 0)
  host.appendChild(renderer.domElement)

  const scene = new THREE.Scene()
  const camera = new THREE.PerspectiveCamera(35, 1, 0.1, 100)
  scene.add(new THREE.HemisphereLight(0xffffff, 0x6b6b6b, 1.7))
  const key = new THREE.DirectionalLight(0xffffff, 2.4)
  key.position.set(4, 7, 6)
  const rim = new THREE.DirectionalLight(0xffffff, 1.1)
  rim.position.set(-6, 3, -5)
  scene.add(key, rim)

  const kit = createKit(THREE)
  const model = (BUILDERS[variant] || BUILDERS.scales)(THREE, kit)
  scene.add(model.root)

  const animate = !window.matchMedia('(prefers-reduced-motion: reduce)').matches
  const start = performance.now()
  let progress = 0
  let aspect = 1
  let visible = true
  let raf = 0

  const draw = (now) => {
    raf = 0
    model.update(progress, animate ? (now - start) / 1000 : 0, camera, aspect)
    renderer.render(scene, camera)
    if (animate && visible) raf = requestAnimationFrame(draw)
  }
  const request = () => { if (!raf && visible) raf = requestAnimationFrame(draw) }

  const resize = () => {
    const w = host.clientWidth || 1
    const h = host.clientHeight || 1
    renderer.setSize(w, h, false)
    aspect = w / h
    camera.aspect = aspect
    camera.updateProjectionMatrix()
    request()
  }
  const ro = new ResizeObserver(resize)
  ro.observe(host)
  resize()

  const io = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting
    if (visible) request()
  })
  io.observe(host)

  const themeWatch = new MutationObserver(() => { kit.applyTheme(); request() })
  themeWatch.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })

  const unscrub = registerScrub(track, { mode: 'pin', onUpdate: (p) => { progress = p; request() } })

  return () => {
    unscrub()
    ro.disconnect()
    io.disconnect()
    themeWatch.disconnect()
    cancelAnimationFrame(raf)
    scene.traverse((o) => o.geometry?.dispose())
    kit.dispose()
    renderer.dispose()
    renderer.domElement.remove()
  }
}

/* ---------- shared materials + helpers ---------- */

function createKit(THREE) {
  const solid = new THREE.MeshStandardMaterial({ roughness: 0.42, metalness: 0.15, side: THREE.DoubleSide })
  const panel = new THREE.MeshStandardMaterial({ roughness: 0.9, metalness: 0 })
  const ink = new THREE.MeshBasicMaterial()
  const paper = new THREE.MeshBasicMaterial()
  const inkSoft = new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.22 })
  const edge = new THREE.LineBasicMaterial({ transparent: true, opacity: 0.85 })
  const faint = new THREE.LineBasicMaterial({ transparent: true, opacity: 0.8 })
  const materials = [solid, panel, ink, paper, inkSoft, edge, faint]

  const kit = {
    solid, panel, ink, paper, inkSoft, edge, faint,
    applyTheme() {
      const cs = getComputedStyle(document.documentElement)
      const read = (name, fallback) => new THREE.Color(cs.getPropertyValue(name).trim() || fallback)
      const fg = read('--fg', '#0a0a0a')
      const bg = read('--bg', '#ffffff')
      const dark = bg.getHSL({ h: 0, s: 0, l: 0 }).l < 0.5
      solid.color.copy(fg).lerp(bg, dark ? 0.1 : 0.14)
      panel.color.copy(read('--panel', '#ffffff'))
      ink.color.copy(fg)
      paper.color.copy(read('--panel', '#ffffff'))
      inkSoft.color.copy(fg)
      edge.color.copy(fg)
      faint.color.copy(read('--line-2', '#d4d4d8'))
    },
    mesh(geometry, material = solid, edges = null) {
      const m = new THREE.Mesh(geometry, material)
      if (edges) m.add(new THREE.LineSegments(new THREE.EdgesGeometry(geometry, edges.angle ?? 30), edges.material ?? edge))
      return m
    },
    rings(radii, y) {
      const g = new THREE.Group()
      for (const r of radii) {
        const pts = new THREE.EllipseCurve(0, 0, r, r).getPoints(120).map((p) => new THREE.Vector3(p.x, 0, p.y))
        g.add(new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(pts), faint))
      }
      g.position.y = y
      return g
    },
    dispose() { for (const m of materials) m.dispose() },
  }
  kit.applyTheme()
  return kit
}

/** Interpolate the camera between two framings; narrow (portrait) screens pull back so the model fits. */
function frame(camera, from, to, t, aspect) {
  const fit = aspect < 1.1 ? Math.min(2, 1.1 / aspect ** 0.75) : 1
  camera.position.set(
    lerp(from.pos[0], to.pos[0], t),
    lerp(from.pos[1], to.pos[1], t),
    lerp(from.pos[2], to.pos[2], t) * fit,
  )
  camera.lookAt(lerp(from.look[0], to.look[0], t), lerp(from.look[1], to.look[1], t), lerp(from.look[2], to.look[2], t))
}

/* ---------- scales of justice ---------- */

function buildScales(THREE, kit) {
  const root = new THREE.Group()
  const rimEdges = { angle: 25 }
  root.add(kit.rings([1.8, 2.7, 3.8, 5.1], -2.21))

  const base = kit.mesh(new THREE.CylinderGeometry(1.15, 1.3, 0.2, 72), kit.solid, rimEdges)
  base.position.y = -2.1
  const plinth = kit.mesh(new THREE.CylinderGeometry(0.72, 0.9, 0.2, 72), kit.solid, rimEdges)
  plinth.position.y = -1.9
  const column = kit.mesh(new THREE.CylinderGeometry(0.07, 0.11, 3.3, 32))
  column.position.y = -0.15
  const collar = kit.mesh(new THREE.CylinderGeometry(0.16, 0.16, 0.12, 32), kit.solid, rimEdges)
  collar.position.y = 1.3
  const finial = kit.mesh(new THREE.SphereGeometry(0.15, 32, 16))
  finial.position.y = 1.72
  root.add(base, plinth, column, collar, finial)

  const pivot = new THREE.Group()
  pivot.position.y = 1.45
  root.add(pivot)
  pivot.add(kit.mesh(new THREE.BoxGeometry(3.7, 0.07, 0.08)))

  const hangers = []
  const drop = 1.55
  const rimR = 0.62
  const profile = [[0, 0], [0.3, 0.015], [0.5, 0.05], [0.6, 0.11], [0.64, 0.17]].map(([x, y]) => new THREE.Vector2(x, y))
  for (const side of [-1, 1]) {
    const tip = kit.mesh(new THREE.SphereGeometry(0.07, 16, 12))
    tip.position.x = side * 1.85
    pivot.add(tip)

    const hanger = new THREE.Group()
    hanger.position.x = side * 1.85
    const chain = []
    for (let k = 0; k < 3; k++) {
      const a = (k / 3) * Math.PI * 2 + 0.5
      chain.push(0, 0, 0, Math.cos(a) * rimR, -drop + 0.17, Math.sin(a) * rimR)
    }
    const chains = new THREE.LineSegments(
      new THREE.BufferGeometry().setAttribute('position', new THREE.Float32BufferAttribute(chain, 3)),
      kit.edge,
    )
    const pan = kit.mesh(new THREE.LatheGeometry(profile, 64), kit.solid, { angle: 40 })
    pan.position.y = -drop
    hanger.add(chains, pan)
    pivot.add(hanger)
    hangers.push(hanger)
  }

  const from = { pos: [0, 1.5, 15], look: [0, -0.1, 0] }
  const to = { pos: [0, 1.1, 11.5], look: [0, 0.75, 0] }
  return {
    root,
    update(p, t, camera, aspect) {
      const e = easeInOut(p)
      root.rotation.y = -0.55 + e * Math.PI * 1.25 + Math.sin(t * 0.35) * 0.06
      root.position.y = Math.sin(t * 0.8) * 0.05
      const tilt = 0.32 * (1 - easeOut(seg(p, 0.1, 0.85))) + Math.sin(t * 1.1) * 0.018
      pivot.rotation.z = tilt
      for (const h of hangers) h.rotation.z = -tilt
      frame(camera, from, to, e, aspect)
    },
  }
}

/* ---------- papers → case timeline ---------- */

function buildDocs(THREE, kit) {
  const root = new THREE.Group()
  root.add(kit.rings([2.6, 3.8, 5.2], -1.95))

  const count = 9
  const mid = 4
  const cardGeo = new THREE.BoxGeometry(1.5, 2, 0.04)
  const lineGeo = new THREE.PlaneGeometry(1, 0.07)
  const widths = [0.7, 1.12, 0.96, 1.06, 0.58, 0.9]
  const cards = []
  for (let i = 0; i < count; i++) {
    const active = i === mid
    const card = kit.mesh(cardGeo, active ? kit.ink : kit.panel, { angle: 30 })
    widths.forEach((w, k) => {
      const line = new THREE.Mesh(lineGeo, active ? kit.paper : kit.inkSoft)
      line.scale.set(w, k === 0 ? 1.8 : 1, 1)
      line.position.set(-0.6 + w / 2, 0.72 - k * 0.24 - (k ? 0.08 : 0), 0.021)
      card.add(line)
    })
    const jitter = Math.sin(i * 12.9898) * 0.5
    cards.push({
      mesh: card,
      pile: { x: jitter * 0.35, y: -1.9 + i * 0.05, z: Math.cos(i * 7.1) * 0.25, rx: -Math.PI / 2, ry: 0, rz: jitter * 1.4 },
      line: {
        x: (i - mid) * 1.3,
        y: 0.15 + (active ? 0.2 : 0),
        z: -Math.abs(i - mid) * 0.6 + (active ? 0.7 : 0),
        rx: 0,
        ry: -(i - mid) * 0.17,
        rz: 0,
      },
    })
    root.add(card)
  }

  const from = { pos: [0, 5, 9.5], look: [0, -1.3, 0] }
  const to = { pos: [0, 1.7, 12], look: [0, 0.85, 0] }
  return {
    root,
    update(p, t, camera, aspect) {
      root.rotation.y = Math.sin(t * 0.3) * 0.05
      cards.forEach(({ mesh, pile, line }, i) => {
        const k = easeInOut(clamp((p - 0.04 - i * 0.035) * 1.9))
        const bob = Math.sin(t * 0.9 + i) * 0.035 * k
        mesh.position.set(lerp(pile.x, line.x, k), lerp(pile.y, line.y, k) + bob, lerp(pile.z, line.z, k))
        mesh.rotation.set(lerp(pile.rx, line.rx, k), lerp(pile.ry, line.ry, k), lerp(pile.rz, line.rz, k))
      })
      frame(camera, from, to, easeInOut(p), aspect)
    },
  }
}

/* ---------- courthouse ---------- */

function buildCourt(THREE, kit) {
  const root = new THREE.Group()
  const edges = { angle: 20 }
  root.add(kit.rings([3.2, 4.4, 5.8], -1.62))

  const stepH = 0.18
  ;[5.4, 5.0, 4.6].forEach((w, i) => {
    const step = kit.mesh(new THREE.BoxGeometry(w, stepH, 2.3 - i * 0.2), kit.solid, edges)
    step.position.y = -1.52 + i * stepH
    root.add(step)
  })
  const floorY = -1.52 + 2.5 * stepH
  const height = 2.5

  const colGeo = new THREE.CylinderGeometry(0.15, 0.17, height, 28)
  colGeo.translate(0, height / 2, 0)
  const columns = []
  for (let i = 0; i < 6; i++) {
    const col = kit.mesh(colGeo, kit.solid, { angle: 40 })
    col.position.set(-1.9 + i * 0.76, floorY, 0)
    columns.push(col)
    root.add(col)
  }

  const topY = floorY + height
  const beam = kit.mesh(new THREE.BoxGeometry(4.9, 0.3, 1.7), kit.solid, edges)
  beam.position.y = topY + 0.15
  const shape = new THREE.Shape()
  shape.moveTo(-2.55, 0)
  shape.lineTo(2.55, 0)
  shape.lineTo(0, 0.85)
  shape.closePath()
  const pedGeo = new THREE.ExtrudeGeometry(shape, { depth: 1.5, bevelEnabled: false })
  pedGeo.translate(0, 0, -0.75)
  const pediment = kit.mesh(pedGeo, kit.solid, edges)
  pediment.position.y = topY + 0.3
  root.add(beam, pediment)

  const from = { pos: [1.5, 0.8, 15], look: [0, 0.4, 0] }
  const to = { pos: [0, 2.6, 12.5], look: [0, 1.25, 0] }
  return {
    root,
    update(p, t, camera, aspect) {
      columns.forEach((col, i) => { col.scale.y = Math.max(0.001, easeOut(clamp(0.22 + p * 2 - i * 0.09))) })
      beam.scale.x = Math.max(0.001, easeOut(seg(p, 0.35, 0.62)))
      pediment.scale.set(Math.max(0.001, easeOut(seg(p, 0.5, 0.8))), Math.max(0.001, easeOut(seg(p, 0.55, 0.85))), 1)
      root.rotation.y = lerp(-0.75, 0.42, easeInOut(p)) + Math.sin(t * 0.3) * 0.05
      root.position.y = Math.sin(t * 0.7) * 0.04
      frame(camera, from, to, easeInOut(p), aspect)
    },
  }
}

const BUILDERS = { scales: buildScales, docs: buildDocs, court: buildCourt }
