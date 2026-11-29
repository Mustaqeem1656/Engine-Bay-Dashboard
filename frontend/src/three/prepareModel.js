// Turns the raw Jesko GLB into something we can animate and inspect:
//  1. replaces the flat, untextured materials with realistic PBR materials
//  2. puts each hood on a hinge (a pivot group at its real hinge line)
//  3. splits the single merged "Engine" mesh into the parts we could clearly identify
//  4. splits the headlights from the tail lights so headlight colour can change
// Units inside the GLB: 1 unit = 0.1 m, car points along +Z (front), Y is up.
import * as THREE from 'three'

// ---------- materials ----------
function carbonTextures() {
  const n = 256, cell = 16
  const c = document.createElement('canvas'); c.width = c.height = n
  const g = c.getContext('2d')
  const h = document.createElement('canvas'); h.width = h.height = n
  const gh = h.getContext('2d')
  for (let y = 0; y < n; y += cell) for (let x = 0; x < n; x += cell) {
    const twill = (((x + y) / cell) | 0) % 4 < 2
    const grad = twill ? g.createLinearGradient(x, y, x + cell, y) : g.createLinearGradient(x, y, x, y + cell)
    grad.addColorStop(0, '#0b0b0c'); grad.addColorStop(.5, '#2a2b2e'); grad.addColorStop(1, '#0b0b0c')
    g.fillStyle = grad; g.fillRect(x, y, cell, cell)
    const gh2 = twill ? gh.createLinearGradient(x, y, x, y + cell) : gh.createLinearGradient(x, y, x + cell, y)
    gh2.addColorStop(0, '#666'); gh2.addColorStop(.5, '#aaa'); gh2.addColorStop(1, '#666')
    gh.fillStyle = gh2; gh.fillRect(x + .5, y + .5, cell - 1, cell - 1)
  }
  // height -> normal map
  const hd = gh.getImageData(0, 0, n, n).data, nc = document.createElement('canvas'); nc.width = nc.height = n
  const ng = nc.getContext('2d'), id = ng.createImageData(n, n)
  const H = (x, y) => hd[(((y + n) % n) * n + ((x + n) % n)) * 4] / 255
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
    const dx = (H(x - 1, y) - H(x + 1, y)) * 2, dy = (H(x, y - 1) - H(x, y + 1)) * 2, k = 1 / Math.hypot(dx, dy, 1), i = (y * n + x) * 4
    id.data[i] = (dx * k * .5 + .5) * 255; id.data[i + 1] = (dy * k * .5 + .5) * 255; id.data[i + 2] = (k * .5 + .5) * 255; id.data[i + 3] = 255
  }
  ng.putImageData(id, 0, 0)
  const map = new THREE.CanvasTexture(c), normalMap = new THREE.CanvasTexture(nc)
  for (const t of [map, normalMap]) { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(6, 6); t.anisotropy = 8 }
  map.colorSpace = THREE.SRGBColorSpace
  return { map, normalMap }
}

// Dark honeycomb mesh for the air-intake grilles (the GLB had no textures for them).
function honeycomb() {
  const w = 256, h = Math.round(w * Math.sqrt(3) / 2) * 2, c = document.createElement('canvas'); c.width = w; c.height = h
  const g = c.getContext('2d'); g.fillStyle = '#030304'; g.fillRect(0, 0, w, h)
  const r = w / 8, hx = (cx, cy) => { g.beginPath(); for (let i = 0; i < 6; i++) { const a = Math.PI / 3 * i; g.lineTo(cx + r * .82 * Math.cos(a), cy + r * .82 * Math.sin(a)) } g.closePath() }
  g.strokeStyle = '#4a4c52'; g.lineWidth = r * .22
  for (let y = -1; y < 9; y++) for (let x = -1; x < 6; x++) { hx(x * r * 3 + (y % 2 ? r * 1.5 : 0), y * r * Math.sqrt(3) / 2 * 2); g.stroke() }
  const t = new THREE.CanvasTexture(c); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(3, 3); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8
  return t
}

export function makeMaterials() {
  const cf = carbonTextures()
  const M = {
    paint: new THREE.MeshPhysicalMaterial({ color: '#f2f1ec', metalness: .15, roughness: .32, clearcoat: 1, clearcoatRoughness: .03, envMapIntensity: 1.2 }),
    carbon: new THREE.MeshPhysicalMaterial({ map: cf.map, normalMap: cf.normalMap, normalScale: new THREE.Vector2(.35, .35), metalness: .2, roughness: .45, clearcoat: 1, clearcoatRoughness: .05 }),
    satinBlack: new THREE.MeshStandardMaterial({ color: '#0d0e10', metalness: .3, roughness: .55 }),
    gloss: new THREE.MeshPhysicalMaterial({ color: '#08090a', metalness: .1, roughness: .2, clearcoat: 1 }),
    glass: new THREE.MeshPhysicalMaterial({ color: '#1d2228', metalness: 0, roughness: .02, transparent: true, opacity: .32, envMapIntensity: 1.6, depthWrite: false }),
    tint: new THREE.MeshPhysicalMaterial({ color: '#05070a', metalness: .2, roughness: .05, transparent: true, opacity: .88, envMapIntensity: 1.4 }),
    lens: new THREE.MeshPhysicalMaterial({ color: '#ffffff', metalness: 0, roughness: 0, transparent: true, opacity: .25, envMapIntensity: 2, depthWrite: false }),
    // headlight = the small LED elements (they glow); housing = the reflector bowls around them
    headlight: new THREE.MeshStandardMaterial({ color: '#f4f7fb', metalness: .2, roughness: .25, emissive: '#dfeaff', emissiveIntensity: .9 }),
    housing: new THREE.MeshPhysicalMaterial({ color: '#2b2e33', metalness: 1, roughness: .18, clearcoat: 1 }),
    taillight: new THREE.MeshStandardMaterial({ color: '#3a0000', metalness: .2, roughness: .2, emissive: '#ff1010', emissiveIntensity: 2.5 }),
    leather: new THREE.MeshStandardMaterial({ color: '#121214', metalness: 0, roughness: .75 }),
    accent: new THREE.MeshStandardMaterial({ color: '#7a1010', metalness: 0, roughness: .6 }),
    grille: new THREE.MeshStandardMaterial({ map: honeycomb(), color: '#ffffff', metalness: .5, roughness: .55, side: THREE.DoubleSide }),
    duct: new THREE.MeshStandardMaterial({ color: '#0a0a0b', metalness: .1, roughness: .8, side: THREE.DoubleSide }),
    chrome: new THREE.MeshStandardMaterial({ color: '#e8e8e8', metalness: 1, roughness: .08 }),
    // badges sit flat on the paint: polygonOffset draws them on top instead of flickering inside it
    badge: new THREE.MeshPhysicalMaterial({ color: '#c9ccd1', metalness: 1, roughness: .12, clearcoat: 1, polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -4 }),
    tyre: new THREE.MeshStandardMaterial({ color: '#141516', metalness: 0, roughness: .92 }),
    rim: new THREE.MeshPhysicalMaterial({ color: '#1b1c1f', metalness: .85, roughness: .28, clearcoat: .6 }),
    rotor: new THREE.MeshStandardMaterial({ color: '#8d9095', metalness: 1, roughness: .38 }),
    caliper: new THREE.MeshPhysicalMaterial({ color: '#c8102e', metalness: .2, roughness: .35, clearcoat: 1 }),
    engine: new THREE.MeshStandardMaterial({ color: '#7b7f85', metalness: .85, roughness: .42, side: THREE.DoubleSide }),
    engineDark: new THREE.MeshStandardMaterial({ color: '#2a2c30', metalness: .6, roughness: .5, side: THREE.DoubleSide }),
  }
  return M
}

const BY_NAME = {
  CSR2_CarPaint: 'paint', CSR2_Carbon1: 'carbon', CSR2_Carbon1M: 'carbon', CSR2_Coloured: 'satinBlack', CSR2_Base: 'satinBlack',
  GlassClear: 'lens', Window: 'glass', WindowDark: 'tint', GlassRed: 'taillight', CSR2_Light: 'headlight',
  CSR2_Interior: 'leather', CSR2_InteriorA: 'leather', CSR2_Interior_Zone2: 'accent', CSR2_InteriorA_Zone2: 'accent', CSR2_InteriorTillingColourZone: 'accent',
  CSR2_Badge: 'badge', CSR2_SpecularTint: 'chrome', CSR2_CalliperBadge: 'chrome',
  CSR2_Wheel1A_Tire: 'tyre', CSR2_Wheel1A_Rim: 'rim', CSR2_Wheel1A_Rotor: 'rotor',
  CSR2_Calliper_Color: 'caliper', CSR2_Calliper_Textured: 'caliper',
  CSR2_Engine: 'engine', CSR2_EngineA: 'engineDark',
  // grilles: 1 = side air intakes, 3/5/7/8 = vents, 6 = bonnet vent, 4 = ducts behind the intakes
  CSR2_Grille1: 'grille', CSR2_Grille3: 'grille', CSR2_Grille5: 'grille', CSR2_Grille6: 'grille', CSR2_Grille7: 'grille', CSR2_Grille8: 'grille', CSR2_Grille4: 'duct',
}

// ---------- engine part classification (same rules as the inspection script, GLB units) ----------
function classify(lo, hi) {
  const x = (lo.x + hi.x) / 2, y = (lo.y + hi.y) / 2, z = (lo.z + hi.z) / 2, ax = Math.abs(x)
  if (z < -18.6 && ax < 2.2) return 'exhaust'
  if (ax > 6.0 && z > -11.5 && z < -4.8 && y < 8.5) return 'cooling'
  if (ax > 3.0 && ax < 6.0 && y > 4.6 && z > -10.5 && z < -6.2) return 'intake'
  if (ax > 1.9 && ax < 3.4 && y > 5.6 && y < 7.6 && z > -9.6 && z < -6.4) return 'intake'
  if (ax < 4.8 && y < 6.4 && z > -18.6 && z < -6) return 'engine'
  return 'other'
}

// Split one mesh into connected pieces (triangles that share an edge), then regroup the pieces
// by `keyOf(bboxMin, bboxMax, centreZ)`. Same rule as the Python inspection (trimesh split).
function splitByPieces(mesh, keyOf) {
  return groupPieces(mesh, piecesOf(mesh), keyOf)
}
// connected pieces of a mesh: [{ lo, hi, tris: [triangle indices] }]
function piecesOf(mesh) {
  const geo = mesh.geometry, pos = geo.attributes.position, ia = geo.index.array
  // connectivity follows the file's own vertex indices: hard edges stay split, as in the inspection
  const canon = new Int32Array(pos.count).map((_, i) => i), v = new THREE.Vector3(), world = []
  for (let i = 0; i < pos.count; i++) { v.fromBufferAttribute(pos, i).applyMatrix4(mesh.matrixWorld); world.push(v.clone()) }
  const nt = ia.length / 3, parent = new Int32Array(nt).map((_, i) => i)
  const find = i => { while (parent[i] !== i) { parent[i] = parent[parent[i]]; i = parent[i] } return i }
  const edgeOwner = new Map()
  for (let t = 0; t < nt; t++) for (let e = 0; e < 3; e++) {
    const a = canon[ia[t * 3 + e]], b = canon[ia[t * 3 + (e + 1) % 3]], key = a < b ? a * 4194304 + b : b * 4194304 + a
    const o = edgeOwner.get(key); if (o === undefined) edgeOwner.set(key, t); else { const x = find(o), y = find(t); if (x !== y) parent[x] = y }
  }
  const box = new Map()
  for (let t = 0; t < nt; t++) {
    const r = find(t); let bb = box.get(r)
    if (!bb) box.set(r, bb = [world[ia[t * 3]].clone(), world[ia[t * 3]].clone()])
    for (let k = 0; k < 3; k++) { bb[0].min(world[ia[t * 3 + k]]); bb[1].max(world[ia[t * 3 + k]]) }
  }
  const pieces = new Map()
  for (let t = 0; t < nt; t++) { const r = find(t); let p = pieces.get(r); if (!p) pieces.set(r, p = { lo: box.get(r)[0], hi: box.get(r)[1], tris: [] }); p.tris.push(t) }
  return [...pieces.values()]
}
function groupPieces(mesh, pieces, keyOf) {
  const geo = mesh.geometry, ia = geo.index.array, tris = {}
  for (const p of pieces) { const k = keyOf(p.lo, p.hi, (p.lo.z + p.hi.z) / 2); const arr = (tris[k] = tris[k] || []); for (const t of p.tris) arr.push(ia[t * 3], ia[t * 3 + 1], ia[t * 3 + 2]) }
  const out = {}
  for (const k in tris) {
    const g = new THREE.BufferGeometry()
    for (const a in geo.attributes) g.setAttribute(a, geo.attributes[a])
    g.setIndex(tris[k]); g.computeBoundingSphere(); g.computeBoundingBox()
    out[k] = g
  }
  return out
}

function replaceWithParts(mesh, parts, matFor) {
  const made = {}
  for (const k in parts) {
    const m = new THREE.Mesh(parts[k], matFor(k))
    m.name = `${mesh.name}_${k}`; m.position.copy(mesh.position); m.quaternion.copy(mesh.quaternion); m.scale.copy(mesh.scale)
    m.castShadow = m.receiveShadow = true
    mesh.parent.add(m); made[k] = m
  }
  mesh.parent.remove(mesh)
  return made
}

export function prepareModel(scene, M) {
  scene.updateMatrixWorld(true)
  const byNode = name => { let f = null; scene.traverse(o => { if (!f && o.name === name) f = o }); return f }

  // 1. materials
  const meshes = []
  scene.traverse(o => { if (o.isMesh) meshes.push(o) })
  for (const o of meshes) {
    const key = BY_NAME[o.material?.name]
    if (o.material?.name === 'wire_177088027') { o.visible = false; continue }
    if (key) o.material = M[key]
    o.castShadow = true; o.receiveShadow = true
  }

  // 2. engine parts (only the ones we could clearly identify; the rest stays "other")
  const engineParts = { engine: [], cooling: [], intake: [], exhaust: [], other: [] }
  const engineNode = byNode('Engine_12')
  const engineMeshes = []; engineNode.traverse(o => { if (o.isMesh) engineMeshes.push(o) })
  for (const em of engineMeshes) {
    const base = em.material
    const made = replaceWithParts(em, splitByPieces(em, classify), k => (k === 'other' ? base : base.clone()))
    for (const k in made) { made[k].userData.component = k === 'other' ? null : k; engineParts[k].push(made[k]) }
  }
  // the exhaust tips read better as titanium-coloured metal
  for (const m of engineParts.exhaust) { m.material.color.set('#8f8a84'); m.material.roughness = .3 }
  for (const k in engineParts) for (const m of engineParts[k]) m.userData.baseEmissive = m.material.emissive?.clone()

  // 3. headlights vs tail lights
  const lightNode = byNode('Light_6'); const lm = []; lightNode.traverse(o => { if (o.isMesh) lm.push(o) })
  const lightKey = (lo, hi, z) => z < 0 ? 'rear' : Math.max(hi.x - lo.x, hi.y - lo.y, hi.z - lo.z) > 1.2 ? 'housing' : 'led'
  for (const m of lm) replaceWithParts(m, splitByPieces(m, lightKey), k => (k === 'led' ? M.headlight : k === 'housing' ? M.housing : M.taillight.clone()))

  // 3b. the rear wheels carry aero-disc inserts between the spokes (flat outer panels + dished segments)
  //     that hide the brakes; the front wheels don't have them. Hide them so all four wheels match.
  const coverKey = (lo, hi) => {
    const ax = Math.abs((lo.x + hi.x) / 2), deep = hi.x - lo.x, span = Math.max(hi.y - lo.y, hi.z - lo.z)
    if (ax > 9.7 && deep < .12 && span > 1.3 && span < 3.2) return 'cover'   // flat outer panels
    if (ax > 9.3 && deep > .7 && deep < .95 && span > 2.2 && span < 3.0) return 'cover' // dished segments
    return 'keep'
  }
  for (const wn of ['Wheel_01_LR_24', 'Wheel_01_RR_22']) {
    const w = byNode(wn); const cm = []; w.traverse(o => { if (o.isMesh && o.material === M.carbon) cm.push(o) })
    for (const m of cm) { const made = replaceWithParts(m, splitByPieces(m, coverKey), () => M.carbon); if (made.cover) made.cover.visible = false }
  }

  // 4. hood hinges. Rear clamshell: hinged at its back edge, front edge lifts.
  //    Front bonnet: hinged at its back edge (by the windscreen), front edge lifts.
  const hinge = (name, pick, sign) => {
    const node = byNode(name), box = new THREE.Box3().setFromObject(node)
    const pivot = new THREE.Group(); pivot.name = name + '_hinge'
    pivot.position.copy(pick(box)); scene.add(pivot); pivot.updateMatrixWorld(); pivot.attach(node)
    node.traverse(o => { if (o.isMesh) o.userData.hood = name.startsWith('Boneet_2') ? 'rear' : 'front' })
    return { pivot, sign, box }
  }
  const rear = hinge('Boneet_2_33', b => new THREE.Vector3(0, b.max.y - .9, b.min.z + .8), -1)
  const front = hinge('Boneet_31', b => new THREE.Vector3(0, b.max.y - .3, b.min.z + .6), -1)

  return { engineParts, hoods: { rear, front } }
}
