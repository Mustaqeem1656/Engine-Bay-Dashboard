// Shows sensor readings on the 3D car: flood water, gas and smoke clouds, engine heat,
// and the orange highlight on the selected part.
import * as THREE from 'three'
import { useMemo, useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import { store } from '../store'
import { MONITORS } from '../sim/monitors'

function puff(n, spread) {
  const g = new THREE.BufferGeometry(), p = new Float32Array(n * 3), seed = new Float32Array(n)
  for (let i = 0; i < n; i++) { p[i * 3] = (Math.random() - .5) * spread; p[i * 3 + 1] = Math.random() * .6; p[i * 3 + 2] = (Math.random() - .5) * spread; seed[i] = Math.random() }
  g.setAttribute('position', new THREE.BufferAttribute(p, 3)); g.userData.seed = seed
  return g
}
function softDot() {
  const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d')
  const r = g.createRadialGradient(32, 32, 0, 32, 32, 32); r.addColorStop(0, 'rgba(255,255,255,1)'); r.addColorStop(1, 'rgba(255,255,255,0)')
  g.fillStyle = r; g.fillRect(0, 0, 64, 64); return new THREE.CanvasTexture(c)
}

export function Effects({ parts }) {
  const water = useRef(), gas = useRef(), smoke = useRef(), heat = useRef()
  const dot = useMemo(softDot, [])
  const gasG = useMemo(() => puff(700, .9), []), smokeG = useMemo(() => puff(320, 1.0), [])
  const level = useRef(0)

  useFrame((_, dt) => {
    const s = store.get(), st = s.status; if (!st) return
    const t = performance.now() / 1000
    // water: depth sensor value in cm -> metres above the floor (eased so it rises smoothly)
    const target = st.intake_wet ? .62 : st.water_depth_cm / 100
    level.current += (target - level.current) * Math.min(1, dt * 1.5)
    water.current.visible = level.current > .004
    water.current.position.y = level.current - .105 // this component sits inside the car root (on the turntable top)
    // gas & smoke clouds drift upward around the engine
    const drift = (pts, amount, speed) => {
      pts.visible = amount > .01; if (!pts.visible) return
      const a = pts.geometry.attributes.position, seed = pts.geometry.userData.seed
      for (let i = 0; i < a.count; i++) { let y = a.getY(i) + dt * speed * (.5 + seed[i]); if (y > .7) y = 0; a.setY(i, y) }
      a.needsUpdate = true; pts.material.opacity = Math.min(.45, amount * .5)
    }
    drift(gas.current, st.gas_ppm / 6000, .12)
    drift(smoke.current, st.smoke_pct / 45, .2)
    // engine heat glow above 60 °C
    const hot = THREE.MathUtils.clamp((st.temp_c - 60) / 70, 0, 1)
    heat.current.intensity = hot * 4 * (.85 + .15 * Math.sin(t * 7))
    // part highlight: selected component, or the parts the selected monitor watches
    const sel = s.selected, mon = MONITORS.find(m => m.k === sel)
    const lit = sel?.startsWith('c:') ? [sel.slice(2)] : mon ? mon.highlight : []
    const pulse = 1.1 + .6 * Math.sin(t * 3)
    for (const k of ['engine', 'cooling', 'intake', 'exhaust']) for (const m of parts[k]) {
      const on = s.phase === 'bay' && lit.includes(k)
      m.material.emissive.set(on ? '#ff7a00' : k === 'engine' && hot > 0 ? '#ff3300' : '#000000')
      m.material.emissiveIntensity = on ? pulse : hot * .6
    }
  })

  return (
    <>
      <mesh ref={water} rotation-x={-Math.PI / 2} visible={false}>
        <circleGeometry args={[9, 96]} />
        <meshPhysicalMaterial color="#4a4535" roughness={.04} metalness={.1} transparent opacity={.82} envMapIntensity={1.6} depthWrite={false} />
      </mesh>
      <group>
        <points ref={gas} geometry={gasG} position={[.15, .62, -1.15]} visible={false}>
          <pointsMaterial map={dot} color="#b6ff7a" size={.06} transparent depthWrite={false} sizeAttenuation />
        </points>
        <points ref={smoke} geometry={smokeG} position={[0, .7, -1.5]} visible={false}>
          <pointsMaterial map={dot} color="#9a9a9a" size={.09} transparent depthWrite={false} sizeAttenuation />
        </points>
        <pointLight ref={heat} position={[0, .55, -1.3]} color="#ff5a1a" distance={2.2} decay={2} intensity={0} />
      </group>
    </>
  )
}
