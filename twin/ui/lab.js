import * as T from 'three';
import {OrbitControls} from '/ui/examples/jsm/controls/OrbitControls.js';
import {RoundedBoxGeometry} from '/ui/examples/jsm/RoundedBoxGeometry.js';

const $ = id => document.getElementById(id);
const deg = Math.PI / 180;

// Load exact 14s Isaac Sim DiceRegrip playback data (~10.5 KB gzipped) + real scene layout + factory UR5 6-DOF kinematics (4.5 KB)
const [playback, layout, ur5Info] = await Promise.all([
  fetch('/regrip_playback.json').then(r => r.json()),
  fetch('/real_scene_layout.json').then(r => r.json()).catch(() => null),
  fetch('/info.json').then(r => r.json()).catch(() => null),
]);
const frames = playback.frames;
const stages = playback.stages;

// --- Three.js Scene (100% aligned with Isaac Sim Candidate.usdc) ---
T.Object3D.DEFAULT_UP.set(0, 0, 1);
const scene = new T.Scene();
const cam = new T.PerspectiveCamera(40, 1, 0.005, 12);
const renderer = new T.WebGLRenderer({alpha: true, antialias: true, preserveDrawingBuffer: true});
renderer.setPixelRatio(Math.min(devicePixelRatio, 1.8));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = T.PCFSoftShadowMap;
$('view').append(renderer.domElement);

const orbit = new OrbitControls(cam, renderer.domElement);
orbit.minDistance = 0.14;
orbit.maxDistance = 3.2;
orbit.maxPolarAngle = 1.62;
let dirty = true;
orbit.addEventListener('change', () => dirty = true);

const resize = () => {
  const w = $('view').clientWidth || 800, h = $('view').clientHeight || 500;
  cam.aspect = w / h;
  cam.updateProjectionMatrix();
  renderer.setSize(w, h);
  dirty = true;
};
new ResizeObserver(resize).observe($('view'));
resize();

scene.add(new T.HemisphereLight(0xeef5ff, 0x7d92a8, 1.65));
const sun = new T.DirectionalLight(0xfff5e4, 2.1);
sun.position.set(0.5, -0.9, 1.7);
sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048);
Object.assign(sun.shadow.camera, {left: -0.9, right: 0.9, top: 0.9, bottom: -0.9, near: 0.1, far: 5});
sun.shadow.bias = -0.00015;
scene.add(sun);
const fill = new T.DirectionalLight(0xb8d4ff, 1.2);
fill.position.set(-1.1, 1.0, 1.1);
scene.add(fill);

const mat = (color, metalness = 0, roughness = 0.36) => new T.MeshStandardMaterial({color, metalness, roughness});
const mAlloy = mat(0xc0c4c9, 0.83, 0.29);
const mAlum = mat(0xdce1e5, 0.77, 0.24);
const mSteel = mat(0x8c9499, 0.56, 0.34);
const mSky = mat(0x8abde0, 0.16, 0.29);
const mBlack = mat(0x14171c, 0.25, 0.28);
const mSeam = mat(0x25272d, 0.08, 0.41);
const mWhite = mat(0xeeefeb, 0.05, 0.34);
const mBlue = mat(0x1a56ae, 0.05, 0.18);
const mIvory = mat(0xf9f8ef, 0.02, 0.25);
const mGlass = mat(0x112e49, 0.53, 0.08);
const mCyan = mat(0x36dbff, 0.0, 0.21);

function addMesh(parent, geo, m, x = 0, y = 0, z = 0) {
  const o = new T.Mesh(geo, m);
  o.position.set(x, y, z);
  o.castShadow = o.receiveShadow = true;
  parent.add(o);
  return o;
}
function addBox(parent, x, y, z, sx, sy, sz, m, r = 0) {
  const geo = r ? new RoundedBoxGeometry(sx, sy, sz, 2, r) : new T.BoxGeometry(sx, sy, sz);
  return addMesh(parent, geo, m, x, y, z);
}
function addRod(parent, p, q, radius, m, seg = 28) {
  const a = new T.Vector3(...p), b = new T.Vector3(...q);
  const d = b.clone().sub(a), len = d.length();
  if (len < 1e-6) return;
  const g = new T.CylinderGeometry(radius, radius, len, seg);
  const o = new T.Mesh(g, m);
  o.position.copy(a.clone().add(b).multiplyScalar(0.5));
  o.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), d.normalize());
  o.castShadow = o.receiveShadow = true;
  parent.add(o);
  return o;
}
function addLathe(parent, ptsMm, m, seg = 72) {
  const g = new T.LatheGeometry(ptsMm.map(([r, z]) => new T.Vector2(r * 0.001, z * 0.001)), seg);
  g.rotateX(Math.PI / 2);
  m.side = T.DoubleSide;
  return addMesh(parent, g, m);
}

// --- Bench & Breadboard (Isaac Sim Candidate.usdc, Z_ref = 765 mm -> 0) ---
addBox(scene, 0, 0, -0.0125, 0.60, 0.60, 0.025, mat(0x24262b, 0.29, 0.46), 0.002);
addBox(scene, -0.215, 0, -0.044, 1.19, 0.66, 0.038, mat(0x14161a, 0.19, 0.12), 0.008);
addBox(scene, -0.215, 0, -0.090, 1.17, 0.641, 0.058, mWhite, 0.008);
addBox(scene, -0.215, 0, -0.087, 1.172, 0.643, 0.007, mat(0xff6826, 0.05, 0.4), 0.002);
const holes = new T.InstancedMesh(new T.CircleGeometry(0.0032, 12), mat(0x08080a, 0, 0.75), 24 * 24);
let hi = 0;
for (let i = 0; i < 24; i++) {
  for (let j = 0; j < 24; j++) {
    holes.setMatrixAt(hi++, new T.Matrix4().makeTranslation(-0.2875 + i * 0.025, -0.2875 + j * 0.025, 0.0002));
  }
}
scene.add(holes);

// --- Isaac Sim CupA, CupB, Dish, active die + all 12 real table dice ---
const cup = new T.Group(), tray = new T.Group(), die = new T.Group();
scene.add(cup, tray, die);
const cupProfile = [[40,0],[40,1.8],[38,3],[37,48],[36.6,52],[35.4,56],[33,59],[30,61],[26,62],[19,62],[16,61],[0,61]];
addLathe(cup, cupProfile, mBlue);
addLathe(tray, [[0,0],[38,0],[42,1],[45,3],[47,6],[48,13],[48,16],[46,16],[45,11],[44,8],[42,6],[39,4],[0,4]], mBlue);
const side = 0.013;
const dieGeo = new RoundedBoxGeometry(side, side, side, 4, 0.00235);
const pipsets = [[[0,0]],[[-1,-1],[1,1]],[[-1,-1],[0,0],[1,1]],[[-1,-1],[1,1],[-1,1],[1,-1]],[[-1,-1],[1,1],[-1,1],[1,-1],[0,0]],[[-1,-1],[1,1],[-1,1],[1,-1],[1,0],[-1,0]]];
const pipRot = [[0,0],[0,1.5708],[1.5708,0],[-1.5708,0],[0,-1.5708],[Math.PI,0]];
const mRed = mat(0xce202a, 0, 0.28), mInk = mat(0x13111b, 0, 0.28);
function buildDieMesh(target) {
  addMesh(target, dieGeo, mIvory);
  pipRot.forEach(([a, b], i) => {
    const g = new T.Group();
    target.add(g);
    g.rotation.set(a, b, 0);
    for (const [px, py] of pipsets[i]) {
      addMesh(g, new T.CircleGeometry(side * (i === 0 ? 0.13 : 0.075), 10), i === 0 || i === 3 ? mRed : mInk, px * side * 0.24, py * side * 0.24, side * 0.504);
    }
  });
}
buildDieMesh(die);

// Populate static CupB + 12 real breadboard dice (shown in Isaac 14s playback mode)
const isaacPropsGroup = new T.Group();
scene.add(isaacPropsGroup);
if (layout?.isaac_scene) {
  const isc = layout.isaac_scene;
  if (isc.cup_b_mm) {
    const cupB = new T.Group();
    cupB.position.set(isc.cup_b_mm[0] * 0.001, isc.cup_b_mm[1] * 0.001, isc.cup_b_mm[2] * 0.001);
    addLathe(cupB, cupProfile, mBlue);
    isaacPropsGroup.add(cupB);
  }
  const faceEuler = {1:[0,0,0], 6:[Math.PI,0,0], 2:[0,-Math.PI/2,0], 5:[0,Math.PI/2,0], 3:[Math.PI/2,0,0], 4:[-Math.PI/2,0,0]};
  for (const td of (isc.table_dice || [])) {
    const g = new T.Group();
    buildDieMesh(g);
    g.position.set(td.x_mm * 0.001, td.y_mm * 0.001, side * 0.5 + 0.0005);
    const fe = faceEuler[td.top] || [0,0,0];
    g.rotation.set(fe[0], fe[1], fe[2]);
    const wrap = new T.Group();
    wrap.position.copy(g.position);
    g.position.set(0, 0, 0);
    wrap.rotation.z = (td.yaw_deg || 0) * deg;
    wrap.add(g);
    isaacPropsGroup.add(wrap);
  }
}

// Live D455 real-time table scene (shown in LIVE CONTROL mode: 2 closed blue cups on trays, D455-measured 115.7 mm spacing)
const liveSceneGroup = new T.Group();
liveSceneGroup.visible = false;
scene.add(liveSceneGroup);
{
  const trayProfile = [[0,0],[38,0],[42,1],[45,3],[47,6],[48,13],[48,16],[46,16],[45,11],[44,8],[42,6],[39,4],[0,4]];
  const sp = (layout?.live_d455?.cup_spacing_mm || 115.7) * 0.001;
  // Two side-by-side closed cups on trays aligned to current live D455 view (115.7 mm center-to-center)
  const liveCups = [
    [-0.145, -0.105],
    [-0.145 + sp * 0.45, -0.105 + sp * 0.89],
  ];
  for (const [cx, cy] of liveCups) {
    const unit = new T.Group();
    unit.position.set(cx, cy, 0.0002);
    addLathe(unit, trayProfile, mBlue);
    const closedCup = new T.Group();
    closedCup.position.set(0, 0, 0.0045);
    addLathe(closedCup, cupProfile, mBlue);
    unit.add(closedCup);
    liveSceneGroup.add(unit);
  }
}

// --- Isaac Sim Kinematic Arm + Parallel Gripper (exact pivots from kinematics.py) ---
// Pivots in metres (Z shifted by -0.765):
// J0(yaw Z): [-0.596, 0, 0.049]
// J1(shoulder Y): [-0.596, 0.116, 0.124]
// J2(elbow Y): [-0.603, 0, 0.545]
// J3(pan Y): [-0.211, 0, 0.382]
// J4(roll X): [-0.163, 0, 0.382]
// EndEffector mount: [-0.120, 0, 0.382], ry(7 deg)
const isaacArmGroup = new T.Group();
scene.add(isaacArmGroup);
const baseG = new T.Group(); isaacArmGroup.add(baseG);
addRod(baseG, [-0.596, 0, -0.025], [-0.596, 0, -0.017], 0.098, mBlack);
addRod(baseG, [-0.596, 0, -0.018], [-0.596, 0, 0.035], 0.084, mBlack);
addRod(baseG, [-0.596, 0, 0.034], [-0.596, 0, 0.049], 0.079, mAlum);

function makePivot(parent, pos) {
  const g = new T.Group();
  g.position.set(...pos);
  parent.add(g);
  return g;
}
function addJointCap(parent, p, axis, r) {
  const c = new T.Vector3(...p), d = new T.Vector3(...axis).normalize();
  addRod(parent, c.clone().addScaledVector(d, -r).toArray(), c.clone().addScaledVector(d, r * 0.65).toArray(), r, mSteel);
  addRod(parent, c.clone().addScaledVector(d, r * 0.62).toArray(), c.clone().addScaledVector(d, r * 0.97).toArray(), r * 0.98, mSky);
}

const jYaw = makePivot(isaacArmGroup, [-0.596, 0, 0.049]);
addRod(jYaw, [0, 0, 0], [0, 0, 0.082], 0.063, mSteel);
addJointCap(jYaw, [0, 0, 0.075], [0, -1, 0.42], 0.062);
addRod(jYaw, [0, 0, 0.075], [0, 0.126, 0.075], 0.057, mSteel);

const jSh = makePivot(jYaw, [0, 0.116, 0.075]);
addJointCap(jSh, [0, 0, 0], [0, 1, 0], 0.058);
addRod(jSh, [0, 0, 0.005], [-0.007, 0, 0.421], 0.045, mAlloy);
addJointCap(jSh, [-0.007, 0, 0.421], [0, 1, 0], 0.056);
addRod(jSh, [-0.007, -0.119, 0.421], [-0.007, 0.004, 0.421], 0.052, mSteel);

const jEl = makePivot(jSh, [-0.007, -0.116, 0.421]);
addJointCap(jEl, [0, 0, 0], [0, -1, 0], 0.055);
addRod(jEl, [0, 0, 0], [0.392, 0, -0.063], 0.037, mAlloy);
addJointCap(jEl, [0.392, 0, -0.063], [0, 0, 1], 0.042);
addRod(jEl, [0.392, 0, -0.163], [0.392, 0, -0.063], 0.042, mSteel);

const jPan = makePivot(jEl, [0.392, 0, -0.163]);
addJointCap(jPan, [0, 0, 0], [-1, 0, 0.22], 0.042);
addRod(jPan, [-0.002, 0, 0], [0.050, 0, 0], 0.040, mSteel);

const jRoll = makePivot(jPan, [0.048, 0, 0]);
addRod(jRoll, [0, 0, 0], [0.043, 0, 0], 0.040, mAlum);

// EndEffector mounted at +0.043 along X in jRoll (= [-0.120, 0, 0.382]), zero tilt (exact 0.000mm match to kinematics.py!)
const ee = makePivot(jRoll, [0.043, 0, 0]);
addRod(ee, [0, 0, 0], [0.057, 0, 0], 0.036, mBlack);
addRod(ee, [0.014, 0, 0], [0.016, 0, 0], 0.0365, mSeam);
addBox(ee, 0.063, 0, 0, 0.036, 0.057, 0.052, mBlack, 0.004);
// Wrist camera
addBox(ee, 0.014, 0, -0.042, 0.071, 0.035, 0.007, mAlloy, 0.002);
addBox(ee, 0.024, 0, -0.059, 0.054, 0.039, 0.029, mSeam, 0.003);
addRod(ee, [0.051, 0, -0.059], [0.094, 0, -0.059], 0.014, mBlack);
addRod(ee, [0.094, 0, -0.059], [0.0955, 0, -0.059], 0.011, mGlass);
addRod(ee, [0.004, -0.020, -0.057], [0.004, -0.0215, -0.057], 0.0018, mCyan);

// 4-bar linkages + sliding pale machined fingers
const links4 = [];
const fingers = [];
for (const sign of [-1, 1]) {
  for (const d of [0, 0.016]) {
    const piv = makePivot(ee, [0.057 + d, sign * 0.032, 0]);
    for (const zz of [-0.017, 0.017]) {
      const bar = addBox(piv, 0.0385, -sign * 0.0115, zz, 0.092, 0.012, 0.009, mBlack, 0.002);
      bar.rotation.z = -sign * 16.6 * deg;
    }
    links4.push({piv, sign});
  }
  const fg = new T.Group();
  ee.add(fg);
  addBox(fg, 0.136, sign * 0.010, 0, 0.037, 0.015, 0.033, mBlack, 0.002);
  addBox(fg, 0.157, sign * 0.010, 0, 0.016, 0.014, 0.026, mAlum, 0.0013);
  addBox(fg, 0.192, sign * 0.009, 0, 0.060, 0.007, 0.023, mWhite, 0.0013);
  addBox(fg, 0.222, sign * 0.009, 0, 0.002, 0.007, 0.023, mSteel, 0.0005);
  fingers.push({fg, sign});
}

// Camera presets
function setCam(mode) {
  ['vOrbit', 'vDetail', 'vTop'].forEach(id => $(id).classList.toggle('active', id === mode));
  if (mode === 'vOrbit') {
    cam.position.set(0.38, -0.82, 0.56);
    orbit.target.set(-0.22, -0.01, 0.12);
  } else if (mode === 'vDetail') {
    cam.position.set(0.18, -0.34, 0.24);
    orbit.target.set(-0.14, -0.02, 0.05);
  } else {
    cam.position.set(-0.16, -0.04, 0.85);
    orbit.target.set(-0.16, -0.02, 0.02);
  }
  orbit.update();
  dirty = true;
}
$('vOrbit').onclick = () => setCam('vOrbit');
$('vDetail').onclick = () => setCam('vDetail');
$('vTop').onclick = () => setCam('vTop');
$('vFull').onclick = () => document.fullscreenElement ? document.exitFullscreen() : $('view').requestFullscreen().catch(() => {});
setCam('vOrbit');

// --- Playback State ---
let curTime = 0, playing = true, speed = 1;
const stageBtns = [];
stages.forEach(([t0, label]) => {
  const b = document.createElement('button');
  b.type = 'button';
  b.textContent = label;
  b.onclick = () => { if (liveControlMode) setLiveControlMode(false); curTime = t0; applyFrame(curTime); };
  $('stages').append(b);
  stageBtns.push({t0, label, b});
});

function applyFrame(t) {
  const idx = Math.max(0, Math.min(frames.length - 1, Math.round(t * playback.fps)));
  const f = frames[idx];
  // [t, gap, up, f_grip, seat_n, a0..a4(5), cup_pq(7), tray_pq(7), die_pq(7)]
  const gap = f[1], up = f[2], fGrip = f[3], seatN = f[4];
  jYaw.rotation.z = f[5] * deg;
  jSh.rotation.y = f[6] * deg;
  jEl.rotation.y = f[7] * deg;
  jPan.rotation.y = f[8] * deg;
  jRoll.rotation.x = f[9] * deg;

  const dy = gap - 5.5;
  const dx = Math.sqrt(Math.max(0, 77 * 77 + 23 * 23 - (dy - 23) * (dy - 23))) - 77;
  const theta = Math.atan2(dy - 23, 77 + dx) - Math.atan2(-23, 77);
  for (const l of links4) l.piv.rotation.z = l.sign * theta;
  for (const fg of fingers) fg.fg.position.set(dx * 0.001, fg.sign * dy * 0.001, 0);

  cup.position.set(f[10], f[11], f[12]);
  cup.quaternion.set(f[13], f[14], f[15], f[16]);
  tray.position.set(f[17], f[18], f[19]);
  tray.quaternion.set(f[20], f[21], f[22], f[23]);
  die.position.set(f[24], f[25], f[26]);
  die.quaternion.set(f[27], f[28], f[29], f[30]);

  $('clock').textContent = `${f[0].toFixed(2)} / 14.00 s`;
  $('seek').value = f[0].toFixed(3);
  $('hudGap').textContent = gap.toFixed(1);
  $('hudForce').textContent = fGrip.toFixed(1);
  $('hudFace').textContent = String(up);
  $('hudSeat').textContent = seatN.toFixed(2);

  let activeIdx = 0;
  stageBtns.forEach((s, i) => { if (f[0] >= s.t0 - 0.01) activeIdx = i; });
  stageBtns.forEach((s, i) => s.b.classList.toggle('active', i === activeIdx));
  $('stageName').textContent = stageBtns[activeIdx].label;
  dirty = true;
}

// --- Live Real-Time 6-DOF UR5 Arm (exact factory-calibrated FK from info.json: chain + flange + offset) ---
let liveControlMode = false;
let liveTcpMm = null;      // [x, y, z] in UR5 base frame (mm)
let livePose6 = null;      // [x, y, z, rx, ry, rz] (m, rad)
let liveJointDeg = null;   // [j1..j6] in degrees

const liveArmGroup = new T.Group();
liveArmGroup.visible = false;
scene.add(liveArmGroup);

const mat4From = m => new T.Matrix4().set(...m.flat());
function setPoseMatrix(obj, M) {
  obj.matrixAutoUpdate = false;
  obj.matrix.copy(M);
  obj.matrixWorldNeedsUpdate = true;
}

const liveLinks = Array.from({length: 7}, () => {
  const g = new T.Group();
  liveArmGroup.add(g);
  return g;
});
const liveTool = new T.Group();
liveArmGroup.add(liveTool);

// Procedural Isaac-styled UR5 CB3 6-DOF links aligned directly to ur5Info.chain
addRod(liveLinks[0], [0, 0, -0.025], [0, 0, 0.015], 0.085, mBlack);
addRod(liveLinks[0], [0, 0, 0.015], [0, 0, 0.089], 0.062, mSteel);
addJointCap(liveLinks[1], [0, 0, 0], [0, 0, 1], 0.060);
addRod(liveLinks[1], [0, 0, 0], [0, 0.135, 0], 0.056, mSteel);
addJointCap(liveLinks[2], [0, 0, 0.135], [0, 0, 1], 0.058);
addRod(liveLinks[2], [0, 0, 0.135], [-0.4255, 0, 0.135], 0.044, mAlloy);
addJointCap(liveLinks[2], [-0.4255, 0, 0.135], [0, 0, 1], 0.055);
addRod(liveLinks[2], [-0.4255, 0, 0.016], [-0.4255, 0, 0.135], 0.050, mSteel);
addJointCap(liveLinks[3], [0, 0, 0.016], [0, 0, -1], 0.052);
addRod(liveLinks[3], [0, 0, 0.016], [-0.3923, -0.0016, 0.016], 0.038, mAlloy);
addRod(liveLinks[3], [-0.3923, -0.0016, 0.016], [-0.3923, -0.0016, 0.1084], 0.042, mSteel);
addJointCap(liveLinks[3], [-0.3923, -0.0016, 0.1084], [0, 0, 1], 0.044);
addRod(liveLinks[4], [0, 0, 0], [0, -0.0932, 0.0023], 0.041, mSteel);
addJointCap(liveLinks[4], [0, -0.0932, 0.0023], [0, -1, 0], 0.042);
addRod(liveLinks[5], [0, 0, 0], [0, 0.0813, 0.0016], 0.040, mSteel);
addJointCap(liveLinks[5], [0, 0.0813, 0.0016], [0, 1, 0], 0.041);
addRod(liveLinks[6], [0, 0, -0.018], [0, 0, 0.001], 0.039, mAlum);

// Live flange-mounted Isaac-style parallel gripper + wrist camera + TCP orientation axes (Z = +0.208 m)
addRod(liveTool, [0, 0, 0], [0, 0, 0.056], 0.036, mBlack);
addRod(liveTool, [0, 0, 0.014], [0, 0, 0.017], 0.0365, mSeam);
addBox(liveTool, 0, 0, 0.064, 0.057, 0.052, 0.036, mBlack, 0.004);
// Wrist camera on live flange
addBox(liveTool, 0, -0.042, 0.020, 0.035, 0.007, 0.068, mAlloy, 0.002);
addBox(liveTool, 0, -0.059, 0.030, 0.039, 0.029, 0.054, mSeam, 0.003);
addRod(liveTool, [0, -0.059, 0.057], [0, -0.059, 0.098], 0.014, mBlack);
addRod(liveTool, [0, -0.059, 0.098], [0, -0.059, 0.100], 0.011, mGlass);
// Parallel linkages + sliding pale machined finger pads extending to TCP Z = 0.208 m (animated by live Robotiq 63352 opening_mm!)
const liveFingers = [];
for (const s of [-1, 1]) {
  addRod(liveTool, [s * 0.030, -0.016, 0.065], [s * 0.036, -0.016, 0.128], 0.006, mBlack);
  addRod(liveTool, [s * 0.030, 0.016, 0.065], [s * 0.036, 0.016, 0.128], 0.006, mBlack);
  const fg = new T.Group();
  liveTool.add(fg);
  addBox(fg, s * 0.006, 0, 0.136, 0.015, 0.033, 0.034, mBlack, 0.002);
  addBox(fg, s * 0.006, 0, 0.156, 0.014, 0.026, 0.016, mAlum, 0.0013);
  addBox(fg, s * 0.0035, 0, 0.186, 0.007, 0.023, 0.056, mWhite, 0.0013);
  addBox(fg, s * 0.0035, 0, 0.214, 0.007, 0.023, 0.002, mSteel, 0.0005);
  fg.position.x = s * 0.035;
  liveFingers.push({fg, s});
}
let liveGripper = null;
// Crisp RGB 3D orientation axes triad at exact TCP (Z = 0.208 m) so tool orientation is unmistakable
const liveTcpAxes = new T.AxesHelper(0.065);
liveTcpAxes.position.set(0, 0, 0.208);
liveTool.add(liveTcpAxes);

// 3D Workspace Geofence wireframe box (UR5 base X∈[300,680], Y∈[-420,50], Z∈[40,450] mm -> scene X shifted -596 mm)
const fenceGroup = new T.Group();
fenceGroup.visible = false;
{
  const sx = (680 - 300) * 0.001, sy = (50 - (-420)) * 0.001, sz = (450 - 40) * 0.001;
  const cx = (-596 + (300 + 680) / 2) * 0.001, cy = ((-420 + 50) / 2) * 0.001, cz = ((40 + 450) / 2) * 0.001;
  const edges = new T.EdgesGeometry(new T.BoxGeometry(sx, sy, sz));
  const wire = new T.LineSegments(edges, new T.LineBasicMaterial({color: 0x38d39f, transparent: true, opacity: 0.55}));
  wire.position.set(cx, cy, cz);
  fenceGroup.add(wire);
}
const tcpMarker = new T.Mesh(new T.SphereGeometry(0.009, 16, 16), new T.MeshBasicMaterial({color: 0x38d39f}));
fenceGroup.add(tcpMarker);
scene.add(fenceGroup);

function applyLive6DOF(jointDeg, pose6) {
  if (jointDeg && jointDeg.length === 6) liveJointDeg = jointDeg;
  if (pose6 && pose6.length >= 3) {
    livePose6 = pose6;
    liveTcpMm = pose6.slice(0, 3).map(v => Math.abs(v) < 5 ? v * 1000 : v);
  }
  const qDeg = liveJointDeg || (ur5Info?.start ? ur5Info.start.map(r => r / deg) : null);
  if (!qDeg || !ur5Info?.chain) return;

  // Exact factory-calibrated 6-DOF UR5 Forward Kinematics (residual < 0.001 mm)
  const baseM = new T.Matrix4().makeTranslation(-0.596, 0, 0);
  setPoseMatrix(liveLinks[0], baseM);
  const M = baseM.clone();
  for (let i = 0; i < 6; i++) {
    M.multiply(mat4From(ur5Info.chain[i])).multiply(new T.Matrix4().makeRotationZ(qDeg[i] * deg));
    setPoseMatrix(liveLinks[i + 1], M);
  }
  M.multiply(mat4From(ur5Info.flange));
  setPoseMatrix(liveTool, M);

  const tcpM = M.clone().multiply(mat4From(ur5Info.offset));
  const tcpWorld = new T.Vector3().setFromMatrixPosition(tcpM);
  tcpMarker.position.copy(tcpWorld);

  // Sync real Robotiq 63352 finger opening width
  const openMm = liveGripper && typeof liveGripper.opening_mm === 'number' ? liveGripper.opening_mm : 40.0;
  for (const lf of liveFingers) lf.fg.position.x = lf.s * (openMm * 0.0005 + 0.002);

  const xyzMm = liveTcpMm || [(tcpWorld.x + 0.596) * 1000, tcpWorld.y * 1000, tcpWorld.z * 1000];
  const rvec = (livePose6 && livePose6.length >= 6)
    ? ` | R[${livePose6.slice(3, 6).map(v => v.toFixed(2)).join(', ')}]`
    : '';
  $('modeTag').textContent = 'LIVE 6-DOF · 实机实时状态';
  $('stageName').textContent = `TCP [${xyzMm.map(v => v.toFixed(1)).join(', ')}] mm${rvec}`;
  $('clock').textContent = 'LIVE 6-DOF';
  $('hudGap').textContent = liveGripper?.online ? `${openMm.toFixed(1)} (POS ${liveGripper.pos})` : '读取中';
  $('hudForce').textContent = `J1-3 ${qDeg.slice(0, 3).map(v => v.toFixed(0) + '°').join(' ')}`;
  $('hudFace').textContent = `J4-6 ${qDeg.slice(3, 6).map(v => v.toFixed(0) + '°').join(' ')}`;
  $('hudSeat').textContent = liveGripper?.act ? '夹爪已激活' : '夹爪待激活';
  dirty = true;
}

function setLiveControlMode(on) {
  liveControlMode = on;
  fenceGroup.visible = on;
  liveSceneGroup.visible = on;
  liveArmGroup.visible = on;
  isaacArmGroup.visible = !on;
  isaacPropsGroup.visible = !on;
  cup.visible = !on;
  tray.visible = !on;
  die.visible = !on;
  $('liveModeBtn').classList.toggle('accent', on);
  $('playBtn').classList.toggle('accent', !on);
  if (on) {
    playing = false;
    $('playBtn').textContent = '▶ 回放 14s 仿真';
    stageBtns.forEach(s => s.b.classList.remove('active'));
    applyLive6DOF(liveJointDeg, livePose6);
  } else {
    $('modeTag').textContent = 'ISAAC REGRIP · 4800Hz';
    applyFrame(curTime);
  }
  dirty = true;
}

$('liveModeBtn').onclick = () => setLiveControlMode(true);
$('playBtn').onclick = () => {
  if (liveControlMode) {
    setLiveControlMode(false);
    playing = true;
    $('playBtn').textContent = '⏸ 暂停回放';
    return;
  }
  playing = !playing;
  $('playBtn').textContent = playing ? '⏸ 暂停回放' : '▶ 回放 14s 仿真';
};
$('resetBtn').onclick = () => { setLiveControlMode(false); curTime = 0; playing = true; $('playBtn').textContent = '⏸ 暂停回放'; applyFrame(0); };
$('seek').oninput = e => { if (liveControlMode) setLiveControlMode(false); curTime = Number(e.target.value); applyFrame(curTime); };
$('speed').onchange = e => { speed = Number(e.target.value); };

// Default on page load: LIVE 6-DOF real-time status (playback is incremental!)
setLiveControlMode(true);
$('busy').remove();
document.body.dataset.ready = 'yes';

let lastTick = performance.now();
function loop(now) {
  const dt = Math.min(0.08, (now - lastTick) / 1000);
  lastTick = now;
  if (playing) {
    curTime += dt * speed;
    if (curTime > playback.duration) curTime = 0;
    applyFrame(curTime);
  }
  if (dirty) {
    renderer.render(scene, cam);
    dirty = false;
  }
  requestAnimationFrame(loop);
}
requestAnimationFrame(loop);

// --- Right Panel Tabs ---
function openTab(which) {
  const isCtrl = which === 'ctrl';
  $('tabControl').classList.toggle('active', isCtrl);
  $('tabPrompt').classList.toggle('active', !isCtrl);
  $('panelControl').hidden = !isCtrl;
  $('panelPrompt').hidden = isCtrl;
}
$('tabControl').onclick = () => openTab('ctrl');
$('tabPrompt').onclick = () => { updatePrompt(); openTab('prompt'); };

// --- API Key Interactive Control + 10-Min Lease ---
const apiKeyInput = $('apiKeyInput');
apiKeyInput.value = sessionStorage.getItem('ur5_api_key') || '';
apiKeyInput.oninput = () => {
  sessionStorage.setItem('ur5_api_key', apiKeyInput.value.trim());
  updatePrompt();
};
$('toggleKeyBtn').onclick = () => {
  apiKeyInput.type = apiKeyInput.type === 'password' ? 'text' : 'password';
};

let heldLease = false;
let leaseExpireAt = 0;

function logCtrl(msg) {
  const ts = new Date().toLocaleTimeString('zh-CN', {hour12: false});
  $('ctrlLog').textContent = `[${ts}] ${msg}\n` + $('ctrlLog').textContent.slice(0, 900);
}

function setJogEnabled(enabled) {
  document.querySelectorAll('.jog').forEach(b => b.disabled = !enabled);
  $('releaseBtn').disabled = !enabled;
}

async function apiFetch(path, method = 'GET', body = null) {
  const key = apiKeyInput.value.trim();
  const headers = {};
  if (key) headers['Authorization'] = 'Bearer ' + key;
  if (body !== null) headers['Content-Type'] = 'application/json';
  const r = await fetch(path, {method, headers, body: body !== null ? JSON.stringify(body) : undefined});
  const data = await r.json().catch(() => ({}));
  return {ok: r.ok, status: r.status, data};
}

async function refreshStatus() {
  try {
    const {ok, data} = await apiFetch('/api/v1/status');
    if (!ok) return;
    const hw = data.hardware || {};
    const gwOnline = Boolean(data.control_gateway_online);
    const mode = hw.mode || 'offline';
    const gwEl = $('gwBadge');
    gwEl.className = 'pill ' + (!gwOnline ? 'warn' : mode === 'live' ? 'live' : 'ok');
    gwEl.textContent = !gwOnline ? '控制网关离线' : (mode === 'live' ? 'LIVE 真机已武装' : '网关在线 · dry_run');

    if (hw.gripper) liveGripper = hw.gripper;
    if (hw.joint_deg && hw.joint_deg.length === 6) {
      liveJointDeg = hw.joint_deg;
    }
    if (hw.pose && hw.pose.length >= 6) {
      livePose6 = hw.pose;
      liveTcpMm = hw.pose.slice(0, 3).map(v => v * 1000);
      $('livePoseText').textContent = `真机 TCP: [${liveTcpMm.map(v => v.toFixed(1)).join(', ')}] mm`;
      if (liveControlMode) applyLive6DOF(liveJointDeg, livePose6);
    } else if (window.twinReading?.q) {
      liveJointDeg = window.twinReading.q.map(r => r / deg);
      livePose6 = window.twinReading.pose;
      liveTcpMm = livePose6.slice(0, 3).map(v => v * 1000);
      $('livePoseText').textContent = `真机 TCP: [${liveTcpMm.map(v => v.toFixed(1)).join(', ')}] mm`;
      if (liveControlMode) applyLive6DOF(liveJointDeg, livePose6);
    } else {
      $('livePoseText').textContent = '真机 TCP: 等待遥测';
    }

    const l = data.lease || {};
    const lb = $('leaseBadge');
    if (l.active) {
      lb.className = 'pill warn';
      lb.textContent = `占用中: ${l.holder} (${Math.ceil(l.remaining_sec / 60)}m)`;
      if (heldLease && l.expires_at) leaseExpireAt = Date.parse(l.expires_at);
    } else {
      lb.className = 'pill ok';
      lb.textContent = '租约空闲 (可申请 10m)';
      if (heldLease) {
        heldLease = false;
        setJogEnabled(false);
        $('leaseInfo').className = 'status-box';
        $('leaseInfo').textContent = '租约已结束或释放。';
      }
    }
  } catch {}
}

$('acquireBtn').onclick = async () => {
  if (!apiKeyInput.value.trim()) {
    $('leaseInfo').className = 'status-box err';
    $('leaseInfo').textContent = '请先粘贴管理员分发的 API Key (rvt_...)';
    return;
  }
  const {ok, status, data} = await apiFetch('/api/v1/lease/acquire', 'POST', {});
  if (ok && data.lease) {
    heldLease = true;
    leaseExpireAt = Date.parse(data.lease.expires_at);
    setJogEnabled(true);
    setLiveControlMode(true);
    $('leaseInfo').className = 'status-box ok';
    $('leaseInfo').textContent = `已获得 10 分钟独占时段（持有人: ${data.lease.holder}，已切换至实时位置状态）`;
    logCtrl(`租约申请成功: ${data.lease.holder} (${data.lease.lease_sec}s)，3D 视图已切为实时姿态`);
    refreshStatus();
  } else {
    $('leaseInfo').className = 'status-box err';
    $('leaseInfo').textContent = data.error || `申请失败 (HTTP ${status})`;
    logCtrl(`租约申请失败 (${status}): ${data.error || JSON.stringify(data)}`);
  }
};

$('releaseBtn').onclick = async () => {
  const {ok, data} = await apiFetch('/api/v1/lease/release', 'POST', {});
  heldLease = false;
  leaseExpireAt = 0;
  setJogEnabled(false);
  $('leaseInfo').className = 'status-box';
  $('leaseInfo').textContent = ok ? `已释放时段（本次使用 ${data.used_sec || 0}s）` : (data.error || '释放失败');
  logCtrl(ok ? `已释放租约 (用时 ${data.used_sec || 0}s)` : `释放失败: ${data.error}`);
  refreshStatus();
};

$('ctrlSpace').onchange = () => {
  const isCart = $('ctrlSpace').value === 'cart';
  $('jogCart').hidden = !isCart;
  $('jogJoint').hidden = isCart;
};

document.querySelectorAll('.jog').forEach(btn => {
  btn.onclick = async () => {
    const kind = btn.dataset.kind || 'cart';
    if (kind === 'grip') {
      const action = btn.dataset.action;
      logCtrl(`Robotiq 夹爪: ${action} ...`);
      const body = action === 'close' ? {action: 'close', pos: 215, speed: 80, force: 30} : {action};
      const {ok, status, data} = await apiFetch('/api/v1/robot/gripper', 'POST', body);
      if (ok && data.gripper) liveGripper = data.gripper;
      logCtrl(ok ? `OK [${data.mode}] POS=${data.gripper?.pos} (${data.gripper?.opening_mm} mm, OBJ=${data.gripper?.obj})` : `失败 (${status}): ${data.error || ''}`);
      refreshStatus();
      return;
    }
    if (kind === 'io') {
      const pin = Number(btn.dataset.pin), value = btn.dataset.val === '1';
      logCtrl(`工具 IO: DO${pin} -> ${value ? 'ON' : 'OFF'} ...`);
      const {ok, status, data} = await apiFetch('/api/v1/robot/io', 'POST', {kind: 'tool', pin, value});
      logCtrl(ok ? `OK [${data.mode}] DO${pin}=${value}` : `失败 (${status}): ${data.error || ''}`);
      return;
    }
    const step = Number($('stepMm').value) * Number(btn.dataset.dir);
    let body, label;
    if (kind === 'joint') {
      const j = Number(btn.dataset.j);
      const arr = [0, 0, 0, 0, 0, 0];
      arr[j] = step;
      body = {joint_deltas_deg: arr};
      label = `J${j + 1} ${step > 0 ? '+' : ''}${step}°`;
    } else if (kind === 'rot') {
      const ax = btn.dataset.axis;
      body = {[`d${ax}_deg`]: step};
      label = `d${ax.toUpperCase()} ${step > 0 ? '+' : ''}${step}°`;
    } else {
      const ax = btn.dataset.axis;
      body = {[`d${ax}_mm`]: step};
      label = `d${ax.toUpperCase()} ${step > 0 ? '+' : ''}${step} mm`;
    }
    logCtrl(`下发: ${label} ...`);
    const {ok, status, data} = await apiFetch('/api/v1/robot/move', 'POST', body);
    if (ok) {
      const pos = data.final_xyz_mm || data.simulated_target_xyz_mm || [];
      logCtrl(`OK [${data.mode}] -> [${pos.map(v => Number(v).toFixed(1)).join(', ')}] mm`);
    } else {
      logCtrl(`拦截 (${status}): ${data.error || JSON.stringify(data)}`);
    }
    refreshStatus();
  };
});

// Fast 4Hz live stream sync from WebSocket /stream (real-time 6-DOF joint angles + orientation!)
setInterval(() => {
  if (liveControlMode && window.twinReading?.q?.length === 6) {
    applyLive6DOF(window.twinReading.q.map(r => r / deg), window.twinReading.pose);
  }
}, 250);

$('stopBtn').onclick = async () => {
  if (!apiKeyInput.value.trim()) {
    logCtrl('急停需要填入有效 API Key');
    return;
  }
  const {ok, status, data} = await apiFetch('/api/v1/robot/stop', 'POST', {});
  logCtrl(ok ? `紧急停止已执行 [${data.mode}]` : `急停返回 (${status}): ${data.error || ''}`);
};

$('refreshStatusBtn').onclick = () => { refreshStatus(); logCtrl('已刷新状态'); };

setInterval(() => {
  if (heldLease && leaseExpireAt) {
    const rem = Math.max(0, Math.ceil((leaseExpireAt - Date.now()) / 1000));
    const mm = String(Math.floor(rem / 60)).padStart(2, '0');
    const ss = String(rem % 60).padStart(2, '0');
    $('leaseInfo').textContent = `已持有独占时段 · 剩余 ${mm}:${ss}（超时自动释放）`;
    if (rem <= 0) refreshStatus();
  }
}, 1000);

refreshStatus();
setInterval(refreshStatus, 8000);

// --- Copyable Prompt Generator ---
function updatePrompt() {
  const key = apiKeyInput.value.trim() || '<YOUR_API_KEY>';
  $('promptText').value = `你现在可以操作远程 UR5 骰盅自动化实验台（https://robot.verifytask.cn/api/v1）。

1. 鉴权请求头：
   Authorization: Bearer ${key}
   Content-Type: application/json

2. 必须遵守的标准调用流程：
   (1) 查看实时状态、六轴姿态与 Robotiq 夹爪开度：
       GET https://robot.verifytask.cn/api/v1/status
   (2) 获取实时 RealSense D455 相机帧（含 6D 位姿与六轴角度，加 ?depth=1 附带深度图）：
       GET https://robot.verifytask.cn/api/v1/camera/frame
   (3) 查看 3D 电子围栏与步长上限：
       GET https://robot.verifytask.cn/api/v1/robot/limits
       （硬围栏 X∈[300,680] mm, Y∈[-420,50] mm, Z∈[40,450] mm；单步 <= 30 mm）
   (4) 申请 10 分钟独占操作时段（全局互斥，防止多人冲突）：
       POST https://robot.verifytask.cn/api/v1/lease/acquire   Body: {}
   (5) 交互式全自由度控制（笛卡尔 6-DOF / 六轴关节 / Robotiq 63352 夹爪）：
       - 位置点动（<=30 mm）：POST /api/v1/robot/move     Body: {"dx_mm": 10, "dy_mm": 0, "dz_mm": -10}
       - 姿态点动（<=15°）：  POST /api/v1/robot/move     Body: {"drx_deg": 0, "dry_deg": 5, "drz_deg": 0}
       - 六轴关节（<=15°）：  POST /api/v1/robot/move     Body: {"joint_deltas_deg": [0,0,0,0,5,0]}
       - Robotiq 夹爪控制：   POST /api/v1/robot/gripper  Body: {"action": "open"} / {"opening_mm": 60, "force": 30} / {"pos": 200, "speed": 80, "force": 30}
   (5) 若需提交多航点轨迹，先做仿真安全预检再提交：
       POST https://robot.verifytask.cn/api/v1/sim/validate   Body: {"waypoints":[{"x":550,"y":-220,"z":260}]}
       POST https://robot.verifytask.cn/api/v1/jobs/submit    Body: {"validation_id":"<上一步返回>","waypoints":[{"dz_mm":-5}]}
   (6) 紧急停止（随时可用）：
       POST https://robot.verifytask.cn/api/v1/robot/stop
   (7) 操作完毕务必主动释放 10 分钟租约：
       POST https://robot.verifytask.cn/api/v1/lease/release

请先调用 GET /api/v1/status 检查网关模式（dry_run 或 live）与当前位姿，再开始实验。`;
}
updatePrompt();

$('copyPromptBtn').onclick = async () => {
  updatePrompt();
  try {
    await navigator.clipboard.writeText($('promptText').value);
    $('copyPromptBtn').textContent = '已复制到剪贴板 ✓';
    setTimeout(() => $('copyPromptBtn').textContent = '📋 一键复制接入提示词', 2000);
  } catch {
    $('promptText').select();
    document.execCommand('copy');
    $('copyPromptBtn').textContent = '已复制 ✓';
    setTimeout(() => $('copyPromptBtn').textContent = '📋 一键复制接入提示词', 2000);
  }
};
