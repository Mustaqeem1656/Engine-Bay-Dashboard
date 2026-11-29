import { Component, Suspense, useEffect, useRef, useState } from 'react'
import { Canvas } from '@react-three/fiber'
import { useProgress } from '@react-three/drei'
import { EffectComposer, N8AO, Bloom, ToneMapping, SMAA } from '@react-three/postprocessing'
import { ToneMappingMode } from 'postprocessing'
import { Scene, openBay, closeBay, select, director } from './three/Scene'
import { makeSim } from './sim/engine'
import { MONITORS, COMPONENTS, ICONS, stateOf, whyOf } from './sim/monitors'
import { store, useStore } from './store'

const lite = new URLSearchParams(location.search).has('lite')
const sim = makeSim(() => {}, () => performance.now())

export default function App() {
  // simulator (4 ticks/s, like the firmware) unless live data is coming in
  useEffect(() => {
    const id = setInterval(() => { if (store.get().live) return; sim.tick(); store.set({ status: sim.status() }) }, 250)
    return () => clearInterval(id)
  }, [])
  return (
    <>
      <ErrorCatcher>
      <Canvas id="cv" shadows flat dpr={lite ? 1 : [1, 2]} camera={{ fov: 32, near: .05, far: 200 }} gl={{ antialias: false, powerPreference: 'high-performance' }}>
        <Suspense fallback={null}>
          <Scene lite={lite} />
          <EffectComposer multisampling={0} enableNormalPass={false}>
            {!lite && <N8AO halfRes aoRadius={.6} intensity={2.2} distanceFalloff={.6} />}
            <Bloom luminanceThreshold={1.8} intensity={.3} mipmapBlur />
            <ToneMapping mode={ToneMappingMode.ACES_FILMIC} />
            <SMAA />
          </EffectComposer>
        </Suspense>
      </Canvas>
      </ErrorCatcher>
      <Loader />
      <TopBar />
      <Hint />
      <Panel />
      <SimDrawer />
      <Customise />
      <Credits />
    </>
  )
}

// If anything in the 3D scene fails, show the reason instead of a black screen.
const showError = msg => store.set({ error: String(msg).slice(0, 300) })
if (typeof window !== 'undefined') {
  addEventListener('error', e => showError(e.message))
  addEventListener('unhandledrejection', e => showError(e.reason?.message || e.reason))
}
class ErrorCatcher extends Component {
  componentDidCatch(err) { showError(err?.message || err) }
  render() { return store.get().error ? null : this.props.children }
}

function Loader() {
  const err = useStore(s => s.error)
  const { progress, active } = useProgress(), loaded = useStore(s => s.loaded)
  if (err) return <div className="loader"><div>Could not start the 3D view: {err}</div></div>
  if (loaded && !active) return null
  return <div className="loader"><div>Loading the Jesko and the workshop…</div></div>
}

function TopBar() {
  const st = useStore(s => s.status)
  return (
    <header className="top">
      <div className="pill title">Engine Bay Guardian</div>
      {st && <div className="pill state"><b data-s={st.state}>{st.state}</b><span>{st.reason}</span></div>}
    </header>
  )
}

function Hint() {
  const phase = useStore(s => s.phase), loaded = useStore(s => s.loaded)
  if (!loaded || phase !== 'show') return null
  return (
    <div className="hint">
      Drag to spin the turntable · click the <b>bonnet or engine cover</b> to open it
      <button className="btn small" onClick={() => openBay()}>Open engine bay</button>
    </div>
  )
}

const Tag = ({ s }) => <span className="tag" data-s={s}>{s}</span>

function Panel() {
  const phase = useStore(s => s.phase), st = useStore(s => s.status), sel = useStore(s => s.selected), live = useStore(s => s.live)
  const [msg, setMsg] = useState('')
  if (phase !== 'bay' || !st) return null
  const mon = MONITORS.find(m => m.k === sel), comp = sel?.startsWith('c:') && COMPONENTS.find(c => c.k === sel.slice(2))
  const say = f => setMsg(live ? 'Live mode: use the buttons on the ESP32 in Wokwi.' : f())
  return (
    <aside className="panel">
      <div className="verdict" data-s={st.state}><b>{st.state}</b><span>{st.reason}{st.diagnosis && st.diagnosis !== st.reason ? ` · ${st.diagnosis}` : ''}</span></div>
      <div className="pbody">
        {mon ? <MonitorDetail m={mon} st={st} /> : comp ? (
          <div className="det">
            <button className="back" onClick={() => select(null)}>← Back to the bay</button>
            <h3>{comp.name}</h3><p className="what">{comp.info}</p>
            <p className="note">Highlighted in orange. Part of the downloaded model, identified by its shape and position.</p>
          </div>
        ) : (
          <>
            <h4>Monitors</h4>
            {MONITORS.map(m => {
              const s2 = stateOf(m, st)
              return (
                <button key={m.k} className="mon" onClick={() => select(m.k)}>
                  <svg viewBox="0 0 28 28" aria-hidden="true" dangerouslySetInnerHTML={{ __html: ICONS[m.k] }} />
                  <span className="mt"><span className="n">{m.name}</span><span className="v">{m.val(st)}</span></span><Tag s={s2} />
                </button>
              )
            })}
            <h4>Engine parts <small>click a part or a name</small></h4>
            <div className="comps">{COMPONENTS.map(c => <button key={c.k} className="chip" onClick={() => select('c:' + c.k)}>{c.name}</button>)}</div>
          </>
        )}
      </div>
      <div className="actions">
        <button className="btn go" onClick={() => say(() => sim.start(false))}>START</button>
        <button className="btn" onClick={() => say(() => sim.service())}>SERVICE</button>
        <button className="btn" onClick={() => say(() => sim.start(true))}>Override</button>
        <button className="btn wide" onClick={() => closeBay()}>Close engine bay</button>
        <p className="msg" aria-live="polite">{msg}</p>
      </div>
    </aside>
  )
}

function MonitorDetail({ m, st }) {
  const s2 = stateOf(m, st), mt = m.meter && m.meter(st)
  return (
    <div className="det">
      <button className="back" onClick={() => select(null)}>← All monitors</button>
      <h3>{m.name}</h3>
      <p className="what">{m.part}<br /><span>{m.sensor}</span></p>
      <div className="why"><Tag s={s2} /> {whyOf(m, st, s2)}</div>
      {mt && <><div className="meter" data-s={s2}><i style={{ width: `${(mt[0] * 100).toFixed(1)}%` }} /></div>
        <div className="scale"><span>{mt[1]}</span><span>{mt[2]}</span><span>{mt[3]}</span><span>{mt[4]}</span></div></>}
      <div className="rows">{m.rows(st).map(([a, b]) => <div className="row" key={a}><span>{a}</span><span>{b}</span></div>)}</div>
    </div>
  )
}

// ---------- simulator + live backend ----------
const CTL = [['depth', 'Water', 0, 45, .5, v => v.toFixed(1) + ' cm'], ['gas', 'Fuel gas', 0, 10000, 50, v => Math.round(v) + ' ppm'], ['temp', 'Bay temp', 20, 150, 1, v => Math.round(v) + ' °C'],
  ['smoke', 'Smoke', 0, 100, 1, v => Math.round(v) + ' %'], ['batt', 'Battery', 10.7, 12.7, .01, v => v.toFixed(2) + ' V'], ['current', 'Current', 0, 5000, 10, v => Math.round(v) + ' mA']]
let timers = []
const at = (ms, fn) => timers.push(setTimeout(fn, ms))
const ramp = (k, a, b, ms, n = 20) => { for (let i = 0; i <= n; i++) at(ms * i / n, () => { sim.inp[k] = a + (b - a) * i / n }) }
function fresh() { timers.forEach(clearTimeout); timers = []; Object.assign(sim.inp, { depth: 0, intake: false, crit: false, aux: false, gas: 0, temp: 20, smoke: 0, batt: 12.7, current: 0 }); sim.reset() }
const SCEN = [
  ['Night flash flood', 'water', () => { ramp('depth', 0, 36, 20000, 20); at(26000, () => ramp('depth', 36, 0, 8000, 10)) }],
  ['Rats + chewed wire', 'wiring', () => { at(1500, () => sim.motion()); at(4000, () => sim.motion()); at(6500, () => sim.motion()); at(9000, () => { sim.inp.aux = true }) }],
  ['Fuel gas leak', 'gas', () => { at(10500, () => ramp('gas', 0, 6200, 6000, 12)) }],
  ['Electrical fire', 'fire', () => { sim.inp.smoke = 20; sim.inp.current = 220; at(4000, () => ramp('temp', 20, 125, 10000, 20)) }],
  ['Battery dying', 'battery', () => ramp('batt', 12.7, 12.1, 45000, 45)],
]

function SimDrawer() {
  const [, force] = useState(0), live = useStore(s => s.live), ws = useRef(null)
  const [url, setUrl] = useState('ws://localhost:8000/ws/ebg-demo01'), [note, setNote] = useState('')
  useEffect(() => { const id = setInterval(() => force(x => x + 1), 300); return () => clearInterval(id) }, [])
  const run = ([t, focus, fn]) => {
    if (live) return; fresh(); fn(); setNote('Scenario: ' + t)
    if (store.get().phase === 'bay') select(focus); else openBay(() => select(focus))
  }
  const toggleLive = on => {
    store.set({ live: on }); ws.current?.close(); ws.current = null
    if (!on) { fresh(); setNote(''); return }
    try {
      ws.current = new WebSocket(url.trim())
      ws.current.onopen = () => setNote('Connected to the backend')
      ws.current.onmessage = e => { let j; try { j = JSON.parse(e.data) } catch { return } if (j.type === 'status') store.set({ status: j }) }
      ws.current.onerror = () => setNote('Could not reach the backend. Is uvicorn running?')
    } catch { setNote('Check the WebSocket URL') }
  }
  return (
    <details className="drawer sim">
      <summary>Simulate sensors</summary>
      <div className="scen">{SCEN.map(s => <button key={s[0]} className="chip" disabled={live} onClick={() => run(s)}>{s[0]}</button>)}
        <button className="chip" disabled={live} onClick={() => { fresh(); setNote('Car reset') }}>Reset car</button></div>
      {CTL.map(([k, l, a, b, step, f]) => (
        <label className="ctl" key={k}><span>{l}</span>
          <input type="range" min={a} max={b} step={step} value={sim.inp[k]} disabled={live} onChange={e => { sim.inp[k] = +e.target.value; force(x => x + 1) }} />
          <output>{f(sim.inp[k])}</output></label>
      ))}
      <div className="tgs">
        {[['intake', 'Water at intake'], ['crit', 'Critical wire cut'], ['aux', 'Aux wire cut']].map(([k, l]) =>
          <label key={k}><input type="checkbox" disabled={live} checked={sim.inp[k]} onChange={e => { sim.inp[k] = e.target.checked; force(x => x + 1) }} />{l}</label>)}
        <button className="chip" disabled={live} onClick={() => sim.motion()}>Simulate motion</button>
      </div>
      <div className="live"><label><input type="checkbox" checked={live} onChange={e => toggleLive(e.target.checked)} />Live backend</label>
        <input value={url} onChange={e => setUrl(e.target.value)} aria-label="Backend WebSocket URL" /></div>
      {note && <p className="msg">{note}</p>}
    </details>
  )
}

function Customise() {
  const paint = useStore(s => s.paint), head = useStore(s => s.headlight), cal = useStore(s => s.caliper), bay = useStore(s => s.bayLight)
  const PAINTS = ['#f2f1ec', '#0b0c0e', '#8a8f96', '#1d3f8f', '#b01218', '#e8a400', '#2c5e3f']
  const HEADS = ['#dfeaff', '#ffe2b0', '#9fd3ff', '#ff4a4a', '#7dffb0']
  return (
    <details className="drawer cust">
      <summary>Customise</summary>
      <div className="sw"><span>Paint</span>{PAINTS.map(c => <button key={c} aria-label={'Paint ' + c} className={c === paint ? 'on' : ''} style={{ background: c }} onClick={() => store.set({ paint: c })} />)}</div>
      <div className="sw"><span>Headlights</span>{HEADS.map(c => <button key={c} aria-label={'Headlights ' + c} className={c === head ? 'on' : ''} style={{ background: c }} onClick={() => store.set({ headlight: c })} />)}</div>
      <div className="sw"><span>Calipers</span>{['#c8102e', '#e8a400', '#1b1c1f', '#1d6fd8'].map(c => <button key={c} aria-label={'Calipers ' + c} className={c === cal ? 'on' : ''} style={{ background: c }} onClick={() => store.set({ caliper: c })} />)}</div>
      <label className="ctl"><span>Bay light</span><input type="range" min="0" max="2" step=".05" value={bay} onChange={e => store.set({ bayLight: +e.target.value })} /><output>{Math.round(bay * 100)}%</output></label>
    </details>
  )
}

function Credits() {
  return (
    <footer className="credits">
      Car model: <a href="https://sketchfab.com/3d-models/koenigsegg-jesko-absolut-model-bba699ac8a1545fbacbc91c8dcbf5762" target="_blank" rel="noreferrer">Koenigsegg Jesko Absolut by Endercraft17</a> (CC BY 4.0, materials re-made) ·
      HDRI: <a href="https://polyhaven.com/a/auto_service" target="_blank" rel="noreferrer">Auto Service, Poly Haven</a> (CC0)
    </footer>
  )
}

if (location.hash.includes('debug')) window.__ebg = Object.assign(window.__ebg || { log: [] }, { store, director, openBay, select, closeBay, sim })
