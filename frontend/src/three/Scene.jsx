import * as THREE from 'three'
import { useEffect, useMemo, useRef } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import { OrbitControls, ContactShadows } from '@react-three/drei'
import { EXRLoader } from 'three/examples/jsm/loaders/EXRLoader.js'
import { GroundProjectedEnv } from 'three-stdlib'
import { suspend } from 'suspend-react'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { prepareModel, makeMaterials } from './prepareModel'
import { Director, VIEWS } from './director'
import { Sensors } from './Sensors'
import { Effects } from './Effects'
import { store, useStore, dbg } from '../store'
import { MONITORS } from '../sim/monitors'

// window.__ASSETS__ is only set by the single-file preview build (assets embedded as data URLs)
const A = (typeof window !== 'undefined' && window.__ASSETS__) || {}
const MODEL = A.model || './models/jesko.glb'
// Poly Haven "Auto Service" (CC0), highlights rolled off and 15% dimmer so the open door doesn't glare
const HDRI = A.env || './env/auto_service_soft_4k.exr'

// Load bytes from a file path, or straight from an embedded data URL (no network request:
// some hosts block fetch() of data: URLs, so we decode the base64 ourselves).
async function bytes(src) {
  if (src.startsWith('data:')) {
    const bin = atob(src.slice(src.indexOf(',') + 1)), u8 = new Uint8Array(bin.length)
    for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i)
    return u8.buffer
  }
  const r = await fetch(src); if (!r.ok) throw new Error(`${src}: HTTP ${r.status}`)
  return r.arrayBuffer()
}
const loadModel = () => suspend(async () => {
  const buf = await bytes(MODEL)
  return new Promise((ok, fail) => new GLTFLoader().parse(buf, '', ok, fail))
}, ['jesko-model'])
const loadHdri = () => suspend(async () => {
  const d = new EXRLoader().parse(await bytes(HDRI))
  const t = new THREE.DataTexture(d.data, d.width, d.height, d.format, d.type)
  Object.assign(t, { colorSpace: THREE.LinearSRGBColorSpace, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter, generateMipmaps: false, flipY: !!d.flipY, mapping: THREE.EquirectangularReflectionMapping })
  t.needsUpdate = true
  return t
}, ['workshop-hdri'])

const OPEN_ANGLE = { rear: 0.72, front: 0.95 } // radians when fully open
const HOOD_MS = 2600, PAUSE_MS = 350, FLY_IN_MS = 3400

export const director = new Director()
let ctxRef = null // filled in by <Scene/>; lets the UI start sequences

// ----- sequences the UI calls -----
const step = (type, o) => ({ type, ...o })
export function openBay(then) {
  const s = store.get()
  if (director.busy) return
  if (s.phase === 'bay') { then && then(); return }
  dbg('bonnet clicked')
  store.set({ phase: 'opening' })
  director.run([
    step('hood', { which: 'rear', to: 1, dur: HOOD_MS, label: 'bonnet opening' }),
    step('wait', { dur: PAUSE_MS, label: 'pause' }),
    step('fly', { view: 'bay', dur: FLY_IN_MS, label: 'camera moving in' }),
    step('call', { done: () => { store.set({ phase: 'bay' }); then && then() } }),
  ])
}
export function select(key) {
  if (director.busy) return
  const s = store.get()
  const view = key || 'bay'
  const mon = MONITORS.find(m => m.k === key)
  const steps = []
  // the battery monitor lives under the front bonnet: open it first, then fly
  if (mon?.hood === 'front' && !s.frontOpen) store.set({ frontOpen: true }), steps.push(step('hood', { which: 'front', to: 1, dur: 2200, label: 'front bonnet opening' }), step('wait', { dur: 250 }))
  steps.push(step('fly', { view, dur: 2200, label: 'camera to ' + view }))
  store.set({ selected: key })
  director.run(steps)
}
export function closeBay() {
  if (director.busy) return
  const s = store.get()
  store.set({ phase: 'closing', selected: null })
  const steps = [step('fly', { view: 'home', dur: 2600, label: 'camera out' })]
  if (s.frontOpen) { store.set({ frontOpen: false }); steps.push(step('hood', { which: 'front', to: 0, dur: 1800, label: 'front bonnet closing' })) }
  steps.push(step('hood', { which: 'rear', to: 0, dur: 2200, label: 'bonnet closing' }), step('call', { done: () => store.set({ phase: 'show' }) }))
  director.run(steps)
}

// Workshop: the HDRI lights the car and its reflections, and is projected onto a floor so the car
// stands in the room. A soft overhead key light adds the shadow under the car.
function Workshop() {
  const tex = loadHdri(), { scene } = useThree()
  const ground = useMemo(() => { const g = new GroundProjectedEnv(tex); g.scale.setScalar(60); g.height = 3.6; g.radius = 36; return g }, [tex])
  useEffect(() => { scene.environment = tex; scene.environmentIntensity = .85; return () => { scene.environment = null } }, [scene, tex])
  return <>
    <primitive object={ground} />
    <spotLight position={[2.5, 8, 3.5]} angle={.5} penumbra={1} intensity={28} decay={2} castShadow shadow-mapSize={[2048, 2048]} shadow-bias={-.0002} color="#fff6ea" />
  </>
}

// ----- the 3D scene -----
export function Scene({ lite }) {
  const { scene: gltf } = loadModel()
  const M = useMemo(() => makeMaterials(), [])
  const prep = useMemo(() => prepareModel(gltf, M), [gltf, M])
  const { camera } = useThree()
  const controls = useRef(), tt = useRef(), carRoot = useRef()
  const hoodState = useRef({ rear: 0, front: 0, doors: 0 }).current
  const drag = useRef({ down: false, x: 0, v: 0, last: -1e9 })

  // customisation (paint, headlights, calipers)
  const paint = useStore(s => s.paint), headlight = useStore(s => s.headlight), caliper = useStore(s => s.caliper)
  useEffect(() => { M.paint.color.set(paint) }, [paint, M])
  useEffect(() => { M.headlight.emissive.set(headlight) }, [headlight, M])
  useEffect(() => { M.caliper.color.set(caliper) }, [caliper, M])
  useEffect(() => { store.set({ loaded: true }); dbg('model ready'); if (window.__ebg) Object.assign(window.__ebg, { car: gltf, Raycaster: THREE.Raycaster }) }, [gltf])

  // initial camera
  useEffect(() => { camera.position.set(...VIEWS.home.p); controls.current.target.set(...VIEWS.home.t); controls.current.update() }, [camera])

  // turntable drag (only while the car is on show)
  useEffect(() => {
    const el = document.getElementById('cv')
    const down = e => { if (store.get().phase !== 'show') return; drag.current.down = true; drag.current.x = e.clientX; drag.current.moved = 0 }
    const move = e => { const d = drag.current; if (!d.down) return; const dx = e.clientX - d.x; d.x = e.clientX; d.moved += Math.abs(dx); d.v = dx * .006; tt.current.rotation.y += d.v; d.last = performance.now() }
    const up = () => { drag.current.down = false }
    el.addEventListener('pointerdown', down); addEventListener('pointermove', move); addEventListener('pointerup', up)
    return () => { el.removeEventListener('pointerdown', down); removeEventListener('pointermove', move); removeEventListener('pointerup', up) }
  }, [])

  // camera limits per phase: never below the floor, never outside the workshop
  const phase = useStore(s => s.phase)
  useEffect(() => {
    const c = controls.current; if (!c) return
    if (phase === 'bay') Object.assign(c, { enableRotate: true, minDistance: .8, maxDistance: 6, minPolarAngle: .15, maxPolarAngle: 1.45 })
    else Object.assign(c, { enableRotate: false, minDistance: 6, maxDistance: 13, minPolarAngle: .9, maxPolarAngle: 1.45 })
  }, [phase])

  const { size } = useThree()
  useEffect(() => {
    const panelW = size.width > 760 && phase === 'bay' ? 376 : 0
    if (panelW) camera.setViewOffset(size.width, size.height, panelW / 2, 0, size.width, size.height); else camera.clearViewOffset()
    camera.updateProjectionMatrix()
  }, [phase, size, camera])

  useFrame((_, dt) => {
    // turntable: idle spin, drag momentum, stops while inspecting
    const d = drag.current, s = store.get()
    if (s.phase === 'show' && !d.down) {
      const idle = performance.now() - d.last > 3500
      d.v *= .94
      tt.current.rotation.y += idle ? dt * .12 : d.v
    }
    ctxRef = { camera, controls: controls.current, carRoot: carRoot.current, hoodState }
    director.update(ctxRef)
    for (const w of ['rear', 'front']) prep.hoods[w].pivot.rotation.x = prep.hoods[w].sign * OPEN_ANGLE[w] * hoodState[w]
    store.get().hoods = { ...hoodState }
    // keep the camera inside the room even while orbiting
    const p = camera.position; if (p.y < .25) p.y = .25; const r = Math.hypot(p.x, p.z); if (r > 13) { p.x *= 13 / r; p.z *= 13 / r }
  })

  // clicks: rear clamshell opens the bay; engine parts select a component
  const onClick = e => {
    if (e.delta > 6) return
    e.stopPropagation()
    const o = e.object, s = store.get()
    if (s.phase === 'show') { if (o.userData.hood === 'rear' || o.userData.hood === 'front') openBay(); return }
    if (s.phase === 'bay' && o.userData.component) select('c:' + o.userData.component)
  }

  return (
    <>
      <Workshop />
      <OrbitControls ref={controls} makeDefault enablePan={false} enableDamping dampingFactor={.08} />
      <group ref={tt}>
        <Turntable />
        <group ref={carRoot} position={[0, .105, 0]}>
          <primitive object={gltf} scale={.1} onClick={onClick} />
          <Sensors />
          <BayLight />
          <Effects parts={prep.engineParts} />
        </group>
        <ContactShadows position={[0, .101, 0]} scale={7} blur={2.4} opacity={.75} far={1.4} resolution={lite ? 256 : 1024} frames={Infinity} />
      </group>
    </>
  )
}

function Turntable() {
  const top = useMemo(() => {
    // brushed concentric grooves (tangent-space normal map)
    const n = 1024, c = document.createElement('canvas'); c.width = c.height = n; const g = c.getContext('2d'), id = g.createImageData(n, n)
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
      const dx = x - n / 2, dy = y - n / 2, r = Math.hypot(dx, dy), s = Math.sin(r * .9) * .35 + (Math.random() - .5) * .12, i = (y * n + x) * 4
      const nx = r ? dx / r * s : 0, ny = r ? dy / r * s : 0
      id.data[i] = (nx * .5 + .5) * 255; id.data[i + 1] = (ny * .5 + .5) * 255; id.data[i + 2] = 255; id.data[i + 3] = 255
    }
    g.putImageData(id, 0, 0); const t = new THREE.CanvasTexture(c); t.anisotropy = 16
    return new THREE.MeshPhysicalMaterial({ color: '#1b1c1f', metalness: .55, roughness: .55, normalMap: t, normalScale: new THREE.Vector2(.15, .15), clearcoat: .2, clearcoatRoughness: .5 })
  }, [])
  return (
    <group>
      <mesh material={top} position={[0, .05, 0]} receiveShadow castShadow><cylinderGeometry args={[3.1, 3.16, .1, 160]} /></mesh>
      <mesh position={[0, .052, 0]} rotation-x={Math.PI / 2}><torusGeometry args={[3.17, .012, 12, 240]} /><meshStandardMaterial color="#fff" emissive="#e8f1ff" emissiveIntensity={2.2} /></mesh>
    </group>
  )
}

function BayLight() {
  const bay = useStore(s => s.bayLight), phase = useStore(s => s.phase)
  const on = phase !== 'show'
  return <>
    <pointLight position={[0, 1.45, -1.2]} intensity={on ? 6 * bay : 0} distance={3} decay={2} color="#fff4e6" />
    <pointLight position={[0, 1.2, 1.4]} intensity={on ? 3 * bay : 0} distance={2.4} decay={2} color="#fff4e6" />
  </>
}

