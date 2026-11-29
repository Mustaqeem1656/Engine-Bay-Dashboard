// Our Engine Bay Guardian hardware, added to the car (the Jesko model has no sensors of its own).
// Positions are in car coordinates (metres, front = +Z). The LED on each sensor shows its state.
import * as THREE from 'three'
import { useMemo, useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import { store } from '../store'
import { MONITORS, stateOf } from '../sim/monitors'

const COL = { SAFE: new THREE.Color('#2fd27a'), WARN: new THREE.Color('#ffb020'), BLOCK: new THREE.Color('#ff3030') }
export const SENSORS = [
  { mon: 'water', name: 'Ultrasonic depth sensor', p: [0, .09, -.55], r: [Math.PI, 0, 0] },
  { mon: 'water', name: 'Float switch (intake)', p: [.47, .63, -.82] },
  { mon: 'animal', name: 'PIR motion sensor', p: [0, .86, -.5], r: [-Math.PI / 2, 0, 0] },
  { mon: 'gas', name: 'Gas sensor', p: [.2, .69, -1.15] },
  { mon: 'fire', name: 'Temperature sensor', p: [-.26, .62, -1.3] },
  { mon: 'fire', name: 'Smoke sensor', p: [0, .8, -1.72] },
  { mon: 'battery', name: 'Battery monitor', p: [0, .44, 1.48], big: true },
]
// sense wires laid along the two harnesses (right = critical, left = aux)
const HARNESS = {
  crit: [[.12, .86, -.5], [.26, .7, -.65], [.31, .69, -.95], [.32, .67, -1.3], [.27, .64, -1.62], [.12, .62, -1.82]],
  aux: [[-.12, .86, -.5], [-.26, .7, -.65], [-.31, .69, -.95], [-.32, .67, -1.3], [-.27, .64, -1.62], [-.12, .62, -1.82]],
}

export function Sensors() {
  const leds = useRef([]), rings = useRef([]), wires = useRef({})
  const body = useMemo(() => new THREE.MeshStandardMaterial({ color: '#16181b', metalness: .4, roughness: .45 }), [])
  const tubes = useMemo(() => Object.fromEntries(Object.entries(HARNESS).map(([k, pts]) =>
    [k, new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts.map(p => new THREE.Vector3(...p))), 64, .007, 8)])), [])

  useFrame(() => {
    const s = store.get(), st = s.status; if (!st) return
    const t = performance.now() / 1000, sel = s.selected, open = s.phase !== 'show'
    const rearOpen = s.hoods.rear > .25, frontOpen = s.hoods.front > .25
    SENSORS.forEach((x, i) => {
      const m = MONITORS.find(q => q.k === x.mon), state = stateOf(m, st), led = leds.current[i], ring = rings.current[i]
      if (!led) return
      led.parent.visible = x.mon === 'battery' ? frontOpen : rearOpen // closed cover = sensors hidden (they'd poke through)
      led.material.emissive.copy(COL[state]); led.material.color.copy(COL[state])
      const blink = state === 'SAFE' ? 1 : .55 + .45 * Math.sin(t * (state === 'BLOCK' ? 9 : 4))
      led.material.emissiveIntensity = 3 * blink
      ring.visible = open && sel === x.mon
      ring.scale.setScalar(1 + .35 * (.5 + .5 * Math.sin(t * 3)))
      ring.material.opacity = .55 - .3 * (.5 + .5 * Math.sin(t * 3))
    })
    // harness: orange when fine, flashing red when the loop is broken
    for (const k of ['crit', 'aux']) {
      const w = wires.current[k]; if (!w) continue
      w.visible = rearOpen
      const cut = k === 'crit' ? st.harness_critical === 'CUT' : st.harness_aux === 'CUT'
      const sel2 = sel === 'wiring'
      w.material.color.set(cut ? '#ff2a2a' : '#ff8a1e')
      w.material.emissive.set(cut ? '#ff0000' : '#ff6a00')
      w.material.emissiveIntensity = cut ? 1.5 + 1.5 * Math.sin(t * 10) : sel2 ? .9 + .5 * Math.sin(t * 3) : .25
    }
  })

  return (
    <group>
      {SENSORS.map((x, i) => (
        <group key={i} position={x.p} rotation={x.r || [0, 0, 0]}>
          <mesh material={body} castShadow>{x.big ? <boxGeometry args={[.11, .05, .07]} /> : <cylinderGeometry args={[.022, .026, .022, 24]} />}</mesh>
          <mesh ref={el => (leds.current[i] = el)} position={[x.big ? .035 : 0, x.big ? .027 : .014, 0]}>
            <sphereGeometry args={[.0075, 16, 12]} /><meshStandardMaterial toneMapped={false} />
          </mesh>
          <mesh ref={el => (rings.current[i] = el)} rotation-x={-Math.PI / 2} position-y={.02}>
            <ringGeometry args={[.04, .05, 48]} /><meshBasicMaterial color="#ff8a00" transparent depthWrite={false} toneMapped={false} side={THREE.DoubleSide} />
          </mesh>
        </group>
      ))}
      {Object.entries(tubes).map(([k, g]) => (
        <mesh key={k} geometry={g} ref={el => (wires.current[k] = el)} castShadow>
          <meshStandardMaterial roughness={.5} />
        </mesh>
      ))}
    </group>
  )
}
