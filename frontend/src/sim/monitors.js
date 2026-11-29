// The six things Engine Bay Guardian watches, and how each one maps onto the Jesko.
// `view` is the camera shot used when the monitor is selected (see three/views.js).

export const ICONS = {
  water: '<path d="M14 3s-7 8-7 13a7 7 0 0 0 14 0c0-5-7-13-7-13z"/><path d="M10 17a4 4 0 0 0 4 3"/>',
  wiring: '<path d="M3 20c5 0 4-8 9-8s4 8 11 8"/><circle cx="3" cy="20" r="1.5"/><path d="M16 6l4 4M20 6l-4 4"/>',
  animal: '<ellipse cx="13" cy="16" rx="7" ry="4.5"/><circle cx="20" cy="13" r="2.5"/><path d="M6 17c-3 0-4 3-2 5"/>',
  gas: '<path d="M5 22h12V9l-3-4H8L5 9z"/><path d="M17 12h3v6a2 2 0 0 0 4 0V9l-3-3"/><path d="M8 13h6"/>',
  fire: '<path d="M14 25c-5 0-8-3-8-8 0-6 6-8 6-14 3 2 5 5 5 8 1-1 2-3 2-4 2 2 3 5 3 9 0 6-3 9-8 9z"/>',
  battery: '<rect x="3" y="8" width="22" height="14" rx="2"/><path d="M8 5v3M20 5v3M7 15h4M17 13v4M15 15h4"/>',
}

export const MONITORS = [
  {
    k: 'water', mod: 'water', name: 'Water level', hood: 'rear',
    part: 'Air intake ducts and underbody',
    sensor: 'Ultrasonic depth sensor under the car + float switch at the air intake',
    highlight: ['intake'],
    val: s => (s.intake_wet ? 'Water at the intake' : `${s.water_depth_cm.toFixed(1)} cm deep`),
    meter: s => [Math.min(1, s.water_depth_cm / 40), '0 cm', '15 warn', '30 block', '40'],
    rows: s => [
      ['Water depth', `${s.water_depth_cm.toFixed(1)} cm`],
      ['Rising at', `${s.water_rise_cm_min.toFixed(1)} cm/min`],
      ['Float switch at intake', s.intake_wet ? 'WET' : 'Dry'],
      ['Flood latch', s.latched?.water ? 'Latched: mechanic reset needed' : 'Off'],
    ],
  },
  {
    k: 'wiring', mod: 'rodent', name: 'Wiring harness', hood: 'rear',
    part: 'Critical harness (ignition, fuel pump) and aux harness (lights, horn)',
    sensor: 'Thin sense wire run along each harness: a bite breaks the loop',
    highlight: [],
    val: s => `Critical ${s.harness_critical} · aux ${s.harness_aux}`,
    rows: s => [
      ['Critical harness', s.harness_critical],
      ['Aux harness', s.harness_aux],
      ['Wiring latch', s.latched?.harness ? 'Latched: repair, then reset' : 'Off'],
    ],
  },
  {
    k: 'animal', mod: 'rodent', name: 'Animals in the bay', hood: 'rear',
    part: 'Engine bay space around the warm engine',
    sensor: 'PIR motion sensor on the firewall',
    highlight: [],
    val: s => `${s.motion_events_window} motion events (2 min)`,
    rows: s => [
      ['Motion events, last 2 min', String(s.motion_events_window)],
      ['Rodent warning at', '3 events'],
    ],
  },
  {
    k: 'gas', mod: 'gas', name: 'Fuel gas leak', hood: 'rear',
    part: 'Fuel rail and fuel lines on top of the engine',
    sensor: 'MQ gas sensor beside the fuel rail',
    highlight: ['engine'],
    val: s => `${s.gas_ppm} ppm`,
    meter: s => [Math.min(1, s.gas_ppm / 8000), '0', '1,000 warn', '5,000 block', '8,000 ppm'],
    rows: s => [
      ['Gas concentration', `${s.gas_ppm} ppm`],
      ['Explosive limit (LEL)', '50,000 ppm'],
      ['Override allowed', 'Never: a starter spark could ignite it'],
    ],
  },
  {
    k: 'fire', mod: 'fire', name: 'Fire risk', hood: 'rear',
    part: 'Engine block, exhaust and the 12 V feed',
    sensor: 'Temperature sensor, MQ-2 smoke sensor and current sensor on the battery feed',
    highlight: ['engine', 'exhaust'],
    val: s => `${Math.round(s.temp_c)} °C · smoke ${s.smoke_pct}%`,
    meter: s => [Math.min(1, (s.temp_c - 20) / 130), '20 °C', '90 warn', '120 block', '150'],
    rows: s => [
      ['Bay temperature', `${s.temp_c.toFixed(0)} °C`],
      ['Rising at', `${s.temp_rise_c_min.toFixed(1)} °C/min`],
      ['Smoke', `${s.smoke_pct} %`],
      ['Parked current', `${s.current_ma} mA`],
      ['Fire latch', s.latched?.fire ? 'Latched' : 'Off'],
    ],
  },
  {
    k: 'battery', mod: 'battery', name: '12 V battery', hood: 'front',
    part: 'Battery monitor module in the front compartment',
    sensor: 'Voltage divider on the battery + current shunt on the negative terminal',
    highlight: [],
    val: s => `${s.battery_v.toFixed(2)} V · ${s.battery_soc_pct}%`,
    meter: s => [s.battery_soc_pct / 100, '0%', '', '', '100%'],
    rows: s => [
      ['Voltage', `${s.battery_v.toFixed(2)} V`],
      ['Charge', `${s.battery_soc_pct} %`],
      ['Time to flat', s.minutes_to_flat >= 0 ? `~${s.minutes_to_flat} min` : 'Not falling'],
      ['Parked current', `${s.current_ma} mA`],
      ['Abnormal drain', s.drain_active ? 'Yes' : 'No'],
    ],
  },
]

// Real parts of the Jesko model we could clearly identify (see README: "Model inspection").
export const COMPONENTS = [
  { k: 'engine', name: 'Engine assembly', info: 'The mid-mounted twin-turbo V8 with its block, heads and the transmission behind it. In the downloaded model these are one merged piece, so they highlight together.' },
  { k: 'cooling', name: 'Cooling system', info: 'The coolant reservoirs and lines you can see in the bay, plus the two side radiators (they sit inside the bodywork behind the side air intakes, so they are mostly hidden). They keep the engine and charge air cool.' },
  { k: 'intake', name: 'Air intake ducting', info: 'The large ducts that carry air into the engine. A flooded intake can suck water into the cylinders (hydrolock), which is why the water monitor watches here.' },
  { k: 'exhaust', name: 'Exhaust outlets', info: 'The centre-exit exhaust tips at the back of the car. Hot exhaust parts are a fire risk if fuel or oil leaks onto them.' },
]

export function stateOf(m, s) {
  if (m.k === 'wiring') return s.harness_critical === 'CUT' || s.latched?.harness ? 'BLOCK' : s.harness_aux === 'CUT' ? 'WARN' : 'SAFE'
  if (m.k === 'animal') return s.motion_events_window > 0 ? 'WARN' : 'SAFE'
  return (s.modules || {})[m.mod] || 'SAFE'
}

export function whyOf(m, s, st) {
  if (st === 'SAFE') return 'Normal'
  if (m.k === 'wiring') return s.harness_critical === 'CUT' ? 'Critical wiring cut' : s.latched?.harness ? 'Wiring was cut: service' : 'Aux wiring damaged'
  if (m.k === 'animal') return s.motion_events_window >= 3 ? 'Rodent activity in bay' : 'Animal may be in bay'
  return (s.module_reasons || {})[m.mod] || st
}
