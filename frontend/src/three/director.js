// Runs camera + hood animations as a strict sequence of steps.
// A step only starts when the previous one has finished, so "bonnet opens, THEN camera moves in"
// is guaranteed. Every step start/end is timestamped (performance.now) for the #debug log.
import * as THREE from 'three'
import { dbg } from '../store'

// Camera shots in car coordinates (metres; car front = +Z). `world: true` = fixed in the room.
export const VIEWS = {
  home: { p: [6.2, 1.85, 7.2], t: [0, .55, 0], world: true },
  bay: { p: [3.0, 2.45, -0.5], t: [0, .45, -1.25] },
  water: { p: [3.9, 1.05, 0.4], t: [0.2, .32, -1.0] },
  wiring: { p: [2.0, 2.2, -0.5], t: [0, .55, -1.25] },
  animal: { p: [2.1, 2.4, -0.3], t: [0, .72, -.65] },
  gas: { p: [1.8, 2.0, -0.6], t: [.1, .55, -1.2] },
  fire: { p: [1.9, 2.75, -0.2], t: [0, .45, -1.45] },
  battery: { p: [1.0, 1.55, 3.9], t: [0, .42, 1.45] },
  sideIntake: { p: [3.3, 1.0, -0.2], t: [.85, .45, -.65] },
  nose: { p: [1.1, .85, 3.9], t: [0, .5, 1.9] },
  rearWheel: { p: [2.6, .55, -0.8], t: [.9, .35, -1.35] },
  leftDoor: { p: [-4.6, 1.6, 2.6], t: [-.6, .75, .1] },
  wheel: { p: [2.6, .55, 2.0], t: [.9, .35, 1.35] },
  'c:engine': { p: [2.5, 2.3, -0.9], t: [0, .38, -1.3] },
  'c:cooling': { p: [1.7, 2.5, -0.2], t: [.72, .45, -.85] },
  'c:intake': { p: [1.9, 2.1, -0.2], t: [.4, .55, -.85] },
  'c:exhaust': { p: [1.7, 1.1, -4.3], t: [0, .5, -2.0] },
}

export const easeSine = x => (1 - Math.cos(Math.PI * x)) / 2
export const easeCubic = x => (x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2)

export class Director {
  constructor() { this.queue = []; this.cur = null }
  get busy() { return !!this.cur || this.queue.length > 0 }
  run(steps) { this.queue.push(...steps) }
  clear() { this.queue = []; this.cur = null }

  // ctx: { camera, controls, carRoot, hoods: {rear:{pivot,sign}, front:{...}}, maxAngle }
  update(ctx) {
    const now = performance.now()
    if (!this.cur) {
      const s = this.queue.shift(); if (!s) return
      this.cur = { ...s, t0: now }
      dbg(`${s.label || s.type} started`)
      if (s.type === 'fly') {
        const v = VIEWS[s.view]
        const toW = a => (v.world ? new THREE.Vector3(...a) : ctx.carRoot.localToWorld(new THREE.Vector3(...a)))
        this.cur.p0 = ctx.camera.position.clone(); this.cur.t0v = ctx.controls.target.clone()
        this.cur.p1 = toW(v.p); this.cur.t1 = toW(v.t)
        ctx.controls.enabled = false
      }
      if (s.type === 'hood') this.cur.a0 = ctx.hoodState[s.which]
    }
    const c = this.cur, k = Math.min(1, (now - c.t0) / Math.max(1, c.dur || 0))
    if (c.type === 'hood') {
      ctx.hoodState[c.which] = c.a0 + (c.to - c.a0) * easeSine(k)
    } else if (c.type === 'fly') {
      const e = easeCubic(k)
      ctx.camera.position.lerpVectors(c.p0, c.p1, e)
      ctx.controls.target.lerpVectors(c.t0v, c.t1, e)
      ctx.camera.lookAt(ctx.controls.target)
    }
    if (k >= 1) {
      if (c.type === 'fly') ctx.controls.enabled = true
      dbg(`${c.label || c.type} finished`)
      this.cur = null
      c.done && c.done()
    }
  }
}
