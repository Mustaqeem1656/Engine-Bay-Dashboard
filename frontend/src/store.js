// Tiny shared store (no library): the 3D scene and the React panels both read and write it.
import { useSyncExternalStore } from 'react'

const state = {
  phase: 'show',      // show | opening | bay | closing
  hoods: { rear: 0, front: 0, doors: 0 }, // 0 closed .. 1 open (driven by the director)
  doorsOpen: false, frontOpen: false,
  selected: null,     // monitor key or 'c:<component>'
  status: null,       // latest status JSON (simulated or live)
  live: false,
  paint: '#f2f1ec',
  headlight: '#dfeaff',
  caliper: '#c8102e',
  bayLight: 1,
  loaded: false,
}
const subs = new Set()
export const store = {
  get: () => state,
  set: patch => { Object.assign(state, typeof patch === 'function' ? patch(state) : patch); subs.forEach(f => f()) },
  sub: f => (subs.add(f), () => subs.delete(f)),
}
export function useStore(sel) {
  return useSyncExternalStore(store.sub, () => sel(state))
}

// Debug timeline (open the page with #debug): window.__ebg.log = [[ms, 'what happened'], ...]
export function dbg(msg) {
  if (typeof window === 'undefined' || !location.hash.includes('debug')) return
  window.__ebg = window.__ebg || { log: [] }
  window.__ebg.log.push([Math.round(performance.now()), msg])
}
