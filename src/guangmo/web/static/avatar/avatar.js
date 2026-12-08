/* 广莫知识库 · 数字人「玄一」
   书房数字人：VRoid VRM 模型 + VRM 骨骼与表情预设。
   模型来源与授权说明见 MODEL_SOURCE.md；加载失败时回退到程序化形象。
   舞台负责形象与动作，右侧面板负责讲稿、问道和出处。 */
import * as THREE from './vendor/three.module.js';
import { GLTFLoader } from './vendor/GLTFLoader.js';
import {
  material, box, cylinder, ico, cone, cylinderBetween, mesh,
  makeCanvasTexture, makeRng, glowTexture, dustTexture, shadowTexture,
  clamp, lerp, smooth,
} from './util.js';

/* ============================================================
   一、场景与相机
   ============================================================ */

const stage = document.getElementById('stage');
const renderer = new THREE.WebGLRenderer({
  antialias: true,
  powerPreference: 'high-performance',
  preserveDrawingBuffer: true,
});
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.08;
renderer.outputColorSpace = THREE.SRGBColorSpace;
stage.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x0a0f0c);
scene.fog = new THREE.FogExp2(0x0a0f0c, 0.038);

const camera = new THREE.PerspectiveCamera(30, 1, 0.05, 60);
const camBase = new THREE.Vector3(1.34, 2.04, 4.32);
const camLook = new THREE.Vector3(0.0, 1.33, 0.03);
let camOverride = null;
camera.position.copy(camBase);
camera.lookAt(camLook);

function resizeStage() {
  const w = Math.max(1, stage.clientWidth);
  const h = Math.max(1, stage.clientHeight);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  renderer.setSize(w, h, false);
}
resizeStage();
if (window.ResizeObserver) {
  new ResizeObserver(resizeStage).observe(stage);
} else {
  window.addEventListener('resize', resizeStage);
}

/* ============================================================
   二、色彩与材质
   ============================================================ */

const C = {
  robe: 0x1b2430,
  robeDeep: 0x121924,
  robeEdge: 0x2d3a49,
  cream: 0xd9c9a9,
  creamDim: 0xb4a383,
  gold: 0xc39a4e,
  goldDim: 0x8c6c32,
  cinnabar: 0xa6402d,
  skin: 0xab7a5c,
  skinShade: 0x8c5f47,
  skinLight: 0xbb8866,
  hair: 0x4a453d,
  hairEdge: 0x302c26,
  beard: 0xa39a8b,
  beardDark: 0x7d7466,
  eye: 0x211812,
  iris: 0x5a3a26,
  lip: 0x8c5146,
  wood: 0x3a281c,
  woodDark: 0x21160f,
  woodEdge: 0x5a3f2a,
  paper: 0xd8c7a5,
  paperDim: 0xb9a888,
  bronze: 0x6e5a36,
  bronzeLight: 0x937846,
  stone: 0x1a2420,
};

const M = {
  robe: material(C.robe, { roughness: 0.95 }),
  robeDeep: material(C.robeDeep, { roughness: 0.97 }),
  robeEdge: material(C.robeEdge, { roughness: 0.9 }),
  cream: material(C.cream, { roughness: 0.88 }),
  creamDim: material(C.creamDim, { roughness: 0.92 }),
  gold: material(C.gold, { roughness: 0.36, metalness: 0.42 }),
  goldDim: material(C.goldDim, { roughness: 0.52, metalness: 0.3 }),
  cinnabar: material(C.cinnabar, { roughness: 0.82 }),
  skin: material(C.skin, { roughness: 0.86 }),
  skinShade: material(C.skinShade, { roughness: 0.9 }),
  skinLight: material(C.skinLight, { roughness: 0.84 }),
  hair: material(C.hair, { roughness: 0.92 }),
  hairEdge: material(C.hairEdge, { roughness: 0.94 }),
  beard: material(C.beard, { roughness: 0.95 }),
  beardDark: material(C.beardDark, { roughness: 0.96 }),
  eye: material(C.eye, { roughness: 0.28 }),
  eyeWhite: material(0xd7c6aa, { roughness: 0.50 }),
  iris: material(C.iris, { roughness: 0.4 }),
  lip: material(C.lip, { roughness: 0.78 }),
  wood: material(C.wood, { roughness: 0.9 }),
  woodDark: material(C.woodDark, { roughness: 0.94 }),
  woodEdge: material(C.woodEdge, { roughness: 0.86 }),
  paper: material(C.paper, { roughness: 0.94, side: THREE.DoubleSide }),
  paperDim: material(C.paperDim, { roughness: 0.95 }),
  bronze: material(C.bronze, { roughness: 0.44, metalness: 0.48 }),
  bronzeLight: material(C.bronzeLight, { roughness: 0.38, metalness: 0.52 }),
  stone: material(C.stone, { roughness: 0.96 }),
  glint: new THREE.MeshBasicMaterial({ color: 0xffe8c2 }),
  flame: new THREE.MeshBasicMaterial({ color: 0xffb45f }),
  paperGlow: new THREE.MeshStandardMaterial({
    color: 0xd8c7a5, roughness: 0.9, emissive: 0x2a2114,
    emissiveIntensity: 0.25, side: THREE.DoubleSide,
  }),
};

/* ============================================================
   三、灯光
   ============================================================ */

scene.add(new THREE.HemisphereLight(0x91a9c2, 0x2a1d14, 0.6));

const keyLight = new THREE.DirectionalLight(0xffe2c2, 2.85);
keyLight.position.set(2.7, 3.8, 4.2);
keyLight.target.position.set(0, 1.3, 0.05);
keyLight.castShadow = true;
keyLight.shadow.mapSize.set(2048, 2048);
keyLight.shadow.camera.left = -2.3;
keyLight.shadow.camera.right = 2.3;
keyLight.shadow.camera.top = 2.9;
keyLight.shadow.camera.bottom = -1.2;
keyLight.shadow.camera.near = 0.5;
keyLight.shadow.camera.far = 13;
keyLight.shadow.bias = -0.0006;
keyLight.shadow.normalBias = 0.018;
scene.add(keyLight, keyLight.target);

const rimLight = new THREE.DirectionalLight(0x7fa5d4, 2.4);
rimLight.position.set(-3.4, 2.8, -2.4);
rimLight.target.position.set(0, 1.45, 0);
scene.add(rimLight, rimLight.target);

const fillLight = new THREE.DirectionalLight(0xc3d5e7, 0.44);
fillLight.position.set(-1.5, 2.2, 4.1);
scene.add(fillLight);

const lampLight = new THREE.PointLight(0xffb35f, 2.3, 2.8, 2.0);
lampLight.position.set(-0.16, 1.02, 0.42);
scene.add(lampLight);

const underGlow = new THREE.PointLight(0xff9a4a, 0.9, 1.6, 2.0);
underGlow.position.set(-0.18, 0.88, 0.52);
scene.add(underGlow);

const moonLight = new THREE.PointLight(0xb9cde8, 0.55, 6.0, 2.0);
moonLight.position.set(-1.35, 2.55, -1.7);
scene.add(moonLight);

/* ============================================================
   四、背景：夜墨、远山、淡月、浮纸
   ============================================================ */

const bgTex = makeCanvasTexture(1024, 1024, (ctx, w, h) => {
  const g = ctx.createRadialGradient(w * 0.36, h * 0.24, 24,
                                     w * 0.5, h * 0.54, w * 0.84);
  g.addColorStop(0, '#22302c');
  g.addColorStop(0.3, '#17211e');
  g.addColorStop(0.66, '#0d1411');
  g.addColorStop(1, '#070a08');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, w, h);
  for (let i = 0; i < 52; i++) {
    ctx.fillStyle = `rgba(173,160,128,${0.008 + (i % 6) * 0.003})`;
    const bw = 18 + (i * 41) % 110;
    const bh = 2 + (i * 17) % 9;
    ctx.fillRect((i * 137) % w, (i * 211) % h, bw, bh);
  }
});
const backdrop = new THREE.Mesh(
  new THREE.PlaneGeometry(12, 9),
  new THREE.MeshBasicMaterial({ map: bgTex, fog: true }),
);
backdrop.position.set(0.2, 2.5, -2.45);
scene.add(backdrop);

// 淡月：柔光 + 月牙
const moonTex = makeCanvasTexture(256, 256, (ctx, w, h) => {
  const cx = w / 2, cy = h / 2;
  const halo = ctx.createRadialGradient(cx, cy, 4, cx, cy, w / 2);
  halo.addColorStop(0, 'rgba(255,242,205,.5)');
  halo.addColorStop(0.32, 'rgba(230,209,160,.16)');
  halo.addColorStop(1, 'rgba(210,190,140,0)');
  ctx.fillStyle = halo;
  ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = 'rgba(236,220,178,.92)';
  ctx.beginPath();
  ctx.arc(cx, cy, 30, 0, Math.PI * 2);
  ctx.fill();
  ctx.globalCompositeOperation = 'destination-out';
  ctx.beginPath();
  ctx.arc(cx + 15, cy - 7, 29, 0, Math.PI * 2);
  ctx.fill();
  ctx.globalCompositeOperation = 'source-over';
});
const moon = new THREE.Sprite(new THREE.SpriteMaterial({
  map: moonTex, color: 0xffffff, transparent: true, opacity: 0.72,
  depthWrite: false, blending: THREE.AdditiveBlending,
}));
moon.position.set(-1.42, 2.62, -2.05);
moon.scale.set(1.75, 1.75, 1);
scene.add(moon);

// 远山剪影
const mountainMat = new THREE.MeshBasicMaterial({
  color: 0x101915, transparent: true, opacity: 0.82, fog: true,
});
[
  [-2.5, 0.15, -2.15, 0.95, 0.65],
  [-1.45, 0.05, -2.2, 0.7, 0.9],
  [-0.25, 0.05, -2.25, 0.62, 0.55],
  [1.15, 0.02, -2.2, 0.85, 0.8],
  [2.25, 0.1, -2.12, 1.0, 0.6],
].forEach(([x, y, z, r, h], i) => {
  const m = new THREE.Mesh(new THREE.ConeGeometry(r, h * 2, 5), mountainMat);
  m.position.set(x, y + h, z);
  m.rotation.y = i * 0.6;
  scene.add(m);
});

// 浮动纸笺
const paperWords = ['有用', '无用', '定价', '业余', '修行', '边界', '留白', '原话'];
const paperSlips = [];
const paperTexCache = new Map();
function paperTex(word, index) {
  if (paperTexCache.has(word)) return paperTexCache.get(word);
  const tex = makeCanvasTexture(256, 320, (ctx, w, h) => {
    ctx.fillStyle = index % 3 === 0 ? '#d8c7a5' : '#cfbd9a';
    ctx.fillRect(0, 0, w, h);
    ctx.strokeStyle = 'rgba(90,70,45,.18)';
    ctx.lineWidth = 2;
    ctx.strokeRect(10, 10, w - 20, h - 20);
    ctx.fillStyle = 'rgba(35,28,22,.82)';
    ctx.font = '600 54px "Noto Serif SC", "Songti SC", "SimSun", serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    const chars = [...word];
    chars.forEach((ch, i) => {
      ctx.fillText(ch, w / 2, 74 + i * 62);
    });
    ctx.fillStyle = 'rgba(166,64,45,.75)';
    ctx.fillRect(w - 40, h - 40, 18, 18);
  });
  paperTexCache.set(word, tex);
  return tex;
}
const paperRng = makeRng(20261207);
for (let i = 0; i < 9; i++) {
  const word = paperWords[i % paperWords.length];
  const width = 0.20 + paperRng.range(0, 0.05);
  const height = width * 1.25;
  const side = i % 2 === 0 ? -1 : 1;
  const x = side * (0.85 + paperRng.range(0, 0.9));
  const y = 1.55 + paperRng.range(0, 1.45);
  const z = -0.55 - paperRng.range(0, 0.9);
  const tex = paperTex(word, i);
  const m = new THREE.Mesh(
    new THREE.PlaneGeometry(width, height),
    new THREE.MeshBasicMaterial({
      map: tex, transparent: true, opacity: 0.46,
      side: THREE.DoubleSide, depthWrite: false, fog: true,
    }),
  );
  m.position.set(x, y, z);
  m.rotation.set(paperRng.range(-0.12, 0.12), side * 0.2,
                 paperRng.range(-0.18, 0.18));
  scene.add(m);
  paperSlips.push({
    mesh: m, baseY: y, baseRY: m.rotation.y,
    phase: paperRng.range(0, Math.PI * 2),
    speed: 0.24 + paperRng.range(0, 0.22),
  });
}

// 空气里的微尘
const dustGeo = new THREE.BufferGeometry();
{
  const positions = [];
  const rng = makeRng(7719);
  for (let i = 0; i < 110; i++) {
    positions.push(rng.range(-2.4, 2.4), rng.range(0.4, 3.8),
                   rng.range(-1.6, 1.4));
  }
  dustGeo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
}
const dust = new THREE.Points(dustGeo, new THREE.PointsMaterial({
  color: 0xcdb98e, size: 0.014, transparent: true, opacity: 0.42,
  depthWrite: false, blending: THREE.AdditiveBlending,
}));
scene.add(dust);

/* ============================================================
   五、地面与书案
   ============================================================ */

const floor = mesh(scene, new THREE.CircleGeometry(2.6, 40), M.stone,
  [0, -0.015, 0], [-Math.PI / 2, 0, 0], { cast: false });
floor.receiveShadow = true;

const shadow = new THREE.Mesh(
  new THREE.PlaneGeometry(2.2, 1.3),
  new THREE.MeshBasicMaterial({
    map: shadowTexture(), transparent: true, opacity: 0.55,
    depthWrite: false,
  }),
);
shadow.rotation.x = -Math.PI / 2;
shadow.position.set(0, 0.002, 0.24);
scene.add(shadow);

const desk = new THREE.Group();
scene.add(desk);

box(desk, 2.02, 0.075, 0.66, M.woodEdge, [0, 0.785, 0.42]);
box(desk, 1.94, 0.045, 0.60, M.wood, [0, 0.817, 0.42]);
box(desk, 2.02, 0.60, 0.055, M.woodDark, [0, 0.49, 0.735]);
box(desk, 1.90, 0.022, 0.05, M.goldDim, [0, 0.827, 0.115], [0, 0, 0],
    { cast: false });
box(desk, 0.075, 0.56, 0.06, M.woodEdge, [-0.97, 0.49, 0.735]);
box(desk, 0.075, 0.56, 0.06, M.woodEdge, [0.97, 0.49, 0.735]);

// 桌面的一张长卷
const scrollTex = makeCanvasTexture(768, 384, (ctx, w, h) => {
  ctx.fillStyle = '#d8c7a5';
  ctx.fillRect(0, 0, w, h);
  const g = ctx.createLinearGradient(0, 0, 0, h);
  g.addColorStop(0, 'rgba(255,250,235,.28)');
  g.addColorStop(1, 'rgba(122,98,63,.12)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, w, h);
  ctx.strokeStyle = 'rgba(110,88,58,.22)';
  ctx.lineWidth = 2;
  for (let i = 0; i < 6; i++) {
    ctx.beginPath();
    ctx.moveTo(w - 54 - i * 116, 40);
    ctx.lineTo(w - 54 - i * 116, h - 44);
    ctx.stroke();
  }
  ctx.fillStyle = 'rgba(32,26,20,.86)';
  ctx.font = '500 34px "Noto Serif SC", "Songti SC", "SimSun", serif';
  ctx.textAlign = 'center';
  const cols = ['有', '用', '之', '人', '无', '用', '之', '地'];
  cols.forEach((ch, i) => {
    ctx.fillText(ch, w - 68 - i * 86, 92);
  });
  ctx.fillStyle = 'rgba(166,64,45,.82)';
  ctx.fillRect(40, h - 82, 30, 30);
  ctx.fillStyle = 'rgba(166,64,45,.8)';
  ctx.font = '600 13px "Noto Serif SC", serif';
  ctx.fillText('广莫', 55, h - 61);
});
const scroll = new THREE.Group();
scroll.position.set(-0.02, 0.842, 0.40);
scroll.rotation.y = 0.06;
scroll.rotation.x = -Math.PI / 2;
desk.add(scroll);
box(scroll, 0.66, 0.30, 0.008, M.paper, [0, 0, 0]);
const scrollFace = new THREE.Mesh(
  new THREE.PlaneGeometry(0.64, 0.28),
  new THREE.MeshStandardMaterial({
    map: scrollTex, roughness: 0.9, side: THREE.DoubleSide,
    emissive: 0x2b2115, emissiveIntensity: 0.16,
  }),
);
scrollFace.position.set(0, 0, 0.005);
scroll.add(scrollFace);
cylinder(scroll, 0.018, 0.018, 0.68, M.woodEdge, [-0.34, 0, 0.006],
         [0, 0, Math.PI / 2], 8);
cylinder(scroll, 0.018, 0.018, 0.68, M.woodEdge, [0.34, 0, 0.006],
         [0, 0, Math.PI / 2], 8);

// 香炉
const burner = new THREE.Group();
burner.position.set(-0.64, 0.85, 0.32);
desk.add(burner);
cylinder(burner, 0.095, 0.065, 0.085, M.bronze, [0, 0.043, 0], [0, 0, 0], 10);
cylinder(burner, 0.10, 0.10, 0.012, M.bronzeLight, [0, 0.09, 0], [0, 0, 0], 10);
for (let i = 0; i < 3; i++) {
  const x = -0.026 + i * 0.026;
  const stick = cylinder(burner, 0.004, 0.004, 0.17, M.woodEdge,
                         [x, 0.17, i === 1 ? -0.01 : 0.012],
                         [0.03 * (i - 1), 0, 0.04 * (i - 1)], 5);
  stick.castShadow = false;
  const tip = mesh(burner, new THREE.SphereGeometry(0.007, 7, 5), M.flame,
                   [x + 0.006 * (i - 1), 0.257, i === 1 ? -0.01 : 0.012],
                   [0, 0, 0], { cast: false });
  tip.material = new THREE.MeshBasicMaterial({ color: 0xffa14f });
}
const smoke = [];
for (let i = 0; i < 14; i++) {
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({
    map: dustTexture(), color: 0xd6c8a9, transparent: true, opacity: 0.12,
    depthWrite: false,
  }));
  sp.position.set(-0.64 + (i % 3 - 1) * 0.02, 1.02 + i * 0.035,
                  0.32 + (i % 2) * 0.01);
  sp.scale.set(0.07 + (i % 4) * 0.018, 0.07 + (i % 4) * 0.018, 1);
  scene.add(sp);
  smoke.push({ sprite: sp, phase: i * 0.47, baseX: sp.position.x });
}

// 油灯
const lamp = new THREE.Group();
lamp.position.set(-0.16, 0.84, 0.35);
desk.add(lamp);
cylinder(lamp, 0.055, 0.075, 0.028, M.bronze, [0, 0.014, 0], [0, 0, 0], 9);
cylinder(lamp, 0.022, 0.03, 0.10, M.bronzeLight, [0, 0.075, 0], [0, 0, 0], 8);
const flame = mesh(lamp, new THREE.ConeGeometry(0.024, 0.075, 7), M.flame,
                   [0, 0.145, 0], [0, 0, 0], { cast: false });
flame.material = new THREE.MeshBasicMaterial({
  color: 0xffc36b, transparent: true, opacity: 0.92,
});
const flameGlow = new THREE.Sprite(new THREE.SpriteMaterial({
  map: glowTexture(), color: 0xffb35f, transparent: true, opacity: 0.5,
  depthWrite: false, blending: THREE.AdditiveBlending,
}));
flameGlow.position.set(0, 0.155, 0);
flameGlow.scale.set(0.42, 0.42, 1);
lamp.add(flameGlow);

// 几册书与茶盏
for (let i = 0; i < 3; i++) {
  box(desk, 0.19, 0.035, 0.13, i === 1 ? M.creamDim : M.cream,
      [0.46, 0.85 + i * 0.036, 0.55], [0, -0.08 + i * 0.04, 0]);
}
box(desk, 0.20, 0.008, 0.14, M.cinnabar, [0.46, 0.868, 0.55],
    [0, -0.04, 0], { cast: false });
cylinder(desk, 0.032, 0.042, 0.045, M.cream, [-0.26, 0.855, 0.56],
         [0, 0, 0], 10);
cylinder(desk, 0.040, 0.040, 0.008, M.bronze, [-0.26, 0.88, 0.56],
         [0, 0, 0], 10);

/* ============================================================
   六、人物：程序化备用形象「玄一」
   ============================================================ */

const character = new THREE.Group();
character.position.set(0, 0, 0.02);
scene.add(character);

const body = new THREE.Group();
character.add(body);

// 下摆与腰带
cylinder(body, 0.20, 0.39, 1.02, M.robe, [0, 0.51, 0], [0, 0, 0], 10);
cylinder(body, 0.392, 0.402, 0.055, M.creamDim, [0, 0.055, 0],
         [0, 0, 0], 10);
cylinder(body, 0.398, 0.405, 0.012, M.goldDim, [0, 0.085, 0],
         [0, 0, 0], 10, { cast: false });
box(body, 0.12, 0.16, 0.012, M.robeEdge, [0.16, 0.38, 0.34],
    [0, 0.16, 0.04], { cast: false });

// 躯干
const torso = new THREE.Group();
torso.position.set(0, 1.245, 0);
body.add(torso);
cylinder(torso, 0.238, 0.194, 0.62, M.robe, [0, 0, 0], [0, 0, 0], 10);
cylinder(torso, 0.250, 0.250, 0.085, M.robeEdge, [0, 0.275, 0],
         [0, 0, 0], 10);
cylinder(torso, 0.253, 0.253, 0.012, M.goldDim, [0, 0.32, 0],
         [0, 0, 0], 10, { cast: false });
ico(torso, 0.086, M.robe, [-0.212, 0.27, 0.01], [1.02, 0.82, 0.96], 1);
ico(torso, 0.086, M.robe, [0.212, 0.27, 0.01], [1.02, 0.82, 0.96], 1);

// 交领：内衬米白，外襟墨青，腰带赭金
box(torso, 0.096, 0.46, 0.024, M.cream, [-0.065, 0.10, 0.177],
    [0.02, 0, 0.40]);
box(torso, 0.096, 0.46, 0.024, M.cream, [0.065, 0.10, 0.177],
    [0.02, 0, -0.40]);
box(torso, 0.045, 0.49, 0.028, M.robeEdge, [-0.109, 0.09, 0.186],
    [0.02, 0, 0.40]);
box(torso, 0.045, 0.49, 0.028, M.robeEdge, [0.109, 0.09, 0.186],
    [0.02, 0, -0.40]);
box(torso, 0.012, 0.40, 0.03, M.goldDim, [-0.155, 0.10, 0.176],
    [0.02, 0, 0.40], { cast: false });
box(torso, 0.012, 0.40, 0.03, M.goldDim, [0.155, 0.10, 0.176],
    [0.02, 0, -0.40], { cast: false });
cylinder(torso, 0.082, 0.09, 0.075, M.cream, [0, 0.33, 0.005],
         [0, 0, 0], 10);

// 腰带与佩玉
cylinder(body, 0.208, 0.212, 0.10, M.creamDim, [0, 1.005, 0],
         [0, 0, 0], 10);
cylinder(body, 0.214, 0.214, 0.018, M.gold, [0, 1.04, 0],
         [0, 0, 0], 10, { cast: false });
box(body, 0.07, 0.075, 0.018, M.cinnabar, [0, 1.005, 0.205], [0, 0, 0]);
box(body, 0.045, 0.30, 0.016, M.cream, [-0.055, 0.86, 0.195],
    [0, 0, 0.05]);
box(body, 0.045, 0.26, 0.016, M.creamDim, [0.055, 0.87, 0.193],
    [0, 0, -0.04]);
mesh(body, new THREE.OctahedronGeometry(0.035, 0), material(0x4f7968, {
  roughness: 0.5, metalness: 0.1,
}), [0.125, 0.935, 0.204], [0, 0, 0.2]);
cylinderBetween(body, [0.125, 0.965, 0.204], [0.125, 1.025, 0.202],
                0.006, 0.006, M.goldDim, 5);

// 手臂：肩关节 + 肘关节 + 手
function buildArm(side) {
  const s = side === 'right' ? 1 : -1;
  const shoulder = new THREE.Group();
  shoulder.position.set(0.225 * s, 1.49, 0.01);
  body.add(shoulder);
  cylinderBetween(shoulder, [0, 0, 0], [0.045 * s, -0.275, 0.02],
                  0.066, 0.052, M.robe, 8);
  cylinderBetween(shoulder, [0, 0.02, 0], [0.052 * s, -0.25, 0.015],
                  0.092, 0.070, M.robeDeep, 8);
  cylinderBetween(shoulder, [0.008 * s, -0.02, 0.03],
                  [0.048 * s, -0.23, 0.045], 0.010, 0.010,
                  M.robeEdge, 5, { cast: false });

  const elbow = new THREE.Group();
  elbow.position.set(0.045 * s, -0.275, 0.02);
  shoulder.add(elbow);
  cylinderBetween(elbow, [0, 0, 0], [0.055 * s, -0.235, 0.085],
                  0.052, 0.040, M.robe, 8);
  cylinderBetween(elbow, [0.045 * s, -0.205, 0.072],
                  [0.06 * s, -0.255, 0.095], 0.056, 0.050,
                  M.cream, 8);
  cylinderBetween(elbow, [0.058 * s, -0.25, 0.092],
                  [0.062 * s, -0.275, 0.102], 0.050, 0.046,
                  M.creamDim, 8);
  ico(elbow, 0.048, M.skin, [0.064 * s, -0.31, 0.108],
      [1.0, 1.12, 0.72], 1);
  box(elbow, 0.026, 0.055, 0.024, M.skin,
      [0.082 * s, -0.335, 0.115], [0.2, 0, 0]);
  box(elbow, 0.018, 0.042, 0.020, M.skinLight,
      [0.050 * s, -0.342, 0.118], [0.15, 0, -0.18]);
  const hand = new THREE.Object3D();
  hand.position.set(0.064 * s, -0.31, 0.108);
  elbow.add(hand);
  return { shoulder, elbow, s, hand };
}

const armR = buildArm('right');
const armL = buildArm('left');

// 拂尘：横放在书案右侧，不挂在手上，免得做手势时扫到画面
const whisk = new THREE.Group();
whisk.position.set(0.42, 0.845, 0.30);
whisk.rotation.set(0, -0.18, Math.PI / 2);
whisk.scale.setScalar(0.8);
desk.add(whisk);
cylinderBetween(whisk, [0, 0, 0], [0.012, -0.31, 0.02],
                0.012, 0.009, M.woodEdge, 6);
cylinderBetween(whisk, [0.012, -0.31, 0.02], [0.02, -0.36, 0.025],
                0.012, 0.010, M.bronze, 6);
for (let i = 0; i < 9; i++) {
  const a = (i / 9) * Math.PI * 2;
  cylinderBetween(
    whisk,
    [0.02 + Math.cos(a) * 0.008, -0.36, 0.025 + Math.sin(a) * 0.008],
    [0.02 + Math.cos(a) * 0.050, -0.63 - (i % 3) * 0.02,
     0.025 + Math.sin(a) * 0.050],
    0.008, 0.002, M.creamDim, 4, { cast: false },
  );
}
const whiskTuft = mesh(whisk, new THREE.ConeGeometry(0.052, 0.30, 7),
                       M.creamDim, [0.02, -0.52, 0.025], [Math.PI, 0, 0],
                       { cast: false });
whiskTuft.scale.set(1, 1, 0.78);

// 头
const head = new THREE.Group();
head.position.set(0, 1.795, 0.016);
head.rotation.set(0.05, 0, 0);
body.add(head);

// 用球体顶点改出一个窄下颌、宽颧骨、略有下巴的头部，
// 比“球+圆球下巴”更接近人的侧脸，也仍然保持低模切面。
function deformHeadPoint(x, y, z) {
  x *= 0.84;
  y *= 1.07;
  z *= 0.97;
  if (y < -0.02) {
    const taper = Math.min(1, (-y - 0.02) / 0.98);
    x *= 1 - 0.34 * taper * taper;
    if (z > 0) z += 0.10 * taper;
  }
  if (y > -0.24 && y < 0.10) x *= 1.035;
  if (y > 0.34) {
    const top = (y - 0.34) / 0.66;
    x *= 1 - 0.10 * top;
    z *= 1 - 0.05 * top;
  }
  if (z < 0) z *= 0.93;
  if (z > 0.40) z = 0.40 + (z - 0.40) * 0.92;
  return [x * 0.150, y * 0.150 + 0.005, z * 0.150 + 0.006];
}

function makeHeadGeometry(widthSegments = 18, heightSegments = 14) {
  const geometry = new THREE.SphereGeometry(1, widthSegments, heightSegments);
  const position = geometry.attributes.position;
  for (let i = 0; i < position.count; i++) {
    const [x, y, z] = deformHeadPoint(
      position.getX(i), position.getY(i), position.getZ(i));
    position.setXYZ(i, x, y, z);
  }
  geometry.computeVertexNormals();
  return geometry;
}
mesh(head, makeHeadGeometry(), M.skin, [0, 0, 0], [0, 0, 0]);

// 鼻
box(head, 0.023, 0.058, 0.022, M.skinLight, [0, -0.002, 0.158],
    [0.28, 0, 0]);
ico(head, 0.018, M.skinLight, [0, -0.034, 0.168], [1, 0.82, 0.9], 1);
ico(head, 0.006, M.skinShade, [-0.013, -0.039, 0.172],
    [1, 0.6, 0.6], 1, { cast: false });
ico(head, 0.006, M.skinShade, [0.013, -0.039, 0.172],
    [1, 0.6, 0.6], 1, { cast: false });

// 眼：杏仁形，可整体压扁做眨眼
function buildEye(sx) {
  const eye = new THREE.Group();
  eye.position.set(0.058 * sx, 0.025, 0.145);
  head.add(eye);
  mesh(eye, new THREE.SphereGeometry(0.024, 12, 8), M.eyeWhite,
       [0, 0, 0], [0, 0, 0], { cast: false }).scale.set(1.0, 0.50, 0.30);
  mesh(eye, new THREE.SphereGeometry(0.0145, 10, 8), M.iris,
       [0.001 * sx, -0.001, 0.008], [0, 0, 0], { cast: false }).scale.set(1, 0.92, 0.44);
  mesh(eye, new THREE.SphereGeometry(0.0070, 8, 6), M.eye,
       [0.001 * sx, -0.001, 0.012], [0, 0, 0], { cast: false }).scale.set(1, 1.08, 0.44);
  mesh(eye, new THREE.SphereGeometry(0.0018, 6, 5), M.glint,
       [-0.004 * sx, 0.004, 0.016], [0, 0, 0], { cast: false });
  // 上眼睑压住上沿，下眼睑是一条细线
  box(eye, 0.052, 0.012, 0.012, M.skinShade, [0, 0.012, 0.003],
      [0.10, 0, 0], { cast: false });
  box(eye, 0.046, 0.0035, 0.008, M.skinShade, [0, 0.006, 0.008],
      [0.08, 0, 0], { cast: false });
  box(eye, 0.044, 0.0035, 0.009, M.skinShade, [0, -0.014, 0.004],
      [0.02, 0, 0], { cast: false });
  return eye;
}
const eyeL = buildEye(-1);
const eyeR = buildEye(1);

// 眉：灰白长眉，中年感
cylinderBetween(head, [-0.018, 0.052, 0.141], [-0.056, 0.059, 0.140],
                0.0095, 0.0065, M.beardDark, 5, { cast: false });
cylinderBetween(head, [-0.056, 0.059, 0.140], [-0.094, 0.049, 0.130],
                0.0062, 0.0025, M.beard, 5, { cast: false });
cylinderBetween(head, [0.018, 0.052, 0.141], [0.056, 0.059, 0.140],
                0.0095, 0.0065, M.beardDark, 5, { cast: false });
cylinderBetween(head, [0.056, 0.059, 0.140], [0.094, 0.049, 0.130],
                0.0062, 0.0025, M.beard, 5, { cast: false });

// 眼尾纹与法令纹
box(head, 0.020, 0.003, 0.007, M.skinShade, [-0.102, 0.020, 0.137],
    [0, 0, 0.25], { cast: false });
box(head, 0.020, 0.003, 0.007, M.skinShade, [0.102, 0.020, 0.137],
    [0, 0, -0.25], { cast: false });
cylinderBetween(head, [-0.036, -0.040, 0.163], [-0.052, -0.078, 0.158],
                0.0026, 0.0022, M.skinShade, 4, { cast: false });
cylinderBetween(head, [0.036, -0.040, 0.163], [0.052, -0.078, 0.158],
                0.0026, 0.0022, M.skinShade, 4, { cast: false });

// 嘴与下颌
const jaw = new THREE.Group();
jaw.position.set(0, -0.058, 0.036);
head.add(jaw);
const mouth = new THREE.Group();
mouth.position.set(0, -0.073, 0.132);
head.add(mouth);
cylinder(head, 0.048, 0.058, 0.13, M.skin, [0, -0.150, 0.010],
         [0, 0, 0], 8, { cast: false });
box(mouth, 0.054, 0.010, 0.010, M.lip, [0, 0, 0], [0, 0, 0], { cast: false });
box(mouth, 0.046, 0.0035, 0.008, M.eye, [0, -0.002, 0.006],
    [0, 0, 0], { cast: false });
box(mouth, 0.052, 0.006, 0.009, M.skinShade, [0, -0.010, 0.002],
    [0, 0, 0], { cast: false });

// 胡须：八字须 + 下巴长须 + 两颊短须
function beardStrand(points, r0, r1, mat = M.beard, seg = 5) {
  for (let i = 0; i < points.length - 1; i++) {
    const a = points[i];
    const b = points[i + 1];
    const ra = lerp(r0, r1, i / (points.length - 1));
    const rb = lerp(r0, r1, (i + 1) / (points.length - 1));
    cylinderBetween(jaw, a, b, ra, rb, mat, seg, { cast: false });
    if (i > 0) {
      mesh(jaw, new THREE.SphereGeometry(rb * 1.02, 6, 5), mat, b,
           [0, 0, 0], { cast: false });
    }
  }
}
cylinderBetween(head, [-0.006, -0.046, 0.145], [-0.048, -0.058, 0.140],
                0.0085, 0.0038, M.beard, 5, { cast: false });
cylinderBetween(head, [0.006, -0.046, 0.145], [0.048, -0.058, 0.140],
                0.0085, 0.0038, M.beard, 5, { cast: false });
cylinderBetween(head, [-0.048, -0.058, 0.140], [-0.060, -0.078, 0.132],
                0.0038, 0.0016, M.beard, 4, { cast: false });
cylinderBetween(head, [0.048, -0.058, 0.140], [0.060, -0.078, 0.132],
                0.0038, 0.0016, M.beard, 4, { cast: false });
// 长须用旋成体做体积：上头贴下颌，中间略鼓，末端收尖
function makeBeardGeometry() {
  const profile = [
    [0.002, -0.165], [0.018, -0.150], [0.040, -0.100],
    [0.060, -0.050], [0.068, 0.000], [0.062, 0.045],
    [0.046, 0.090], [0.032, 0.105], [0.020, 0.112], [0.001, 0.116],
  ].map(([r, y]) => new THREE.Vector2(r, y));
  return new THREE.LatheGeometry(profile, 9);
}
// 胡须上端贴着下巴，往下垂到胸前，所以整体向前倾
const beardMass = mesh(jaw, makeBeardGeometry(), M.beard,
                       [0, -0.150, 0.150], [-0.45, 0, 0]);
beardMass.scale.set(0.95, 1, 0.55);
// 须纹贴着须面，不向外飞
beardStrand([[0, -0.045, 0.118], [0, -0.100, 0.158],
             [0, -0.150, 0.184], [0, -0.200, 0.202],
             [0, -0.250, 0.214], [0, -0.305, 0.224]],
            0.0056, 0.0013, M.beardDark);
beardStrand([[-0.024, -0.050, 0.116], [-0.025, -0.105, 0.155],
             [-0.025, -0.155, 0.181], [-0.022, -0.205, 0.199],
             [-0.013, -0.255, 0.211], [-0.004, -0.302, 0.221]],
            0.0045, 0.0011, M.beardDark);
beardStrand([[0.024, -0.050, 0.116], [0.025, -0.105, 0.155],
             [0.025, -0.155, 0.181], [0.022, -0.205, 0.199],
             [0.013, -0.255, 0.211], [0.004, -0.302, 0.221]],
            0.0045, 0.0011, M.beardDark);

// 头发：一整片发壳，发际线按前高、两鬓低、后脑更低平滑过渡
function makeHairGeometry() {
  const cols = 48;
  const rows = 16;
  const positions = [];
  const indices = [];
  const center = [0, 0.005, 0.006];
  for (let r = 1; r <= rows; r++) {
    const t = r / rows;
    for (let c = 0; c <= cols; c++) {
      const phi = (c / cols) * Math.PI * 2;
      const s = Math.sin(phi);
      const front = Math.max(0, s);
      const back = Math.max(0, -s);
      const thetaMax = 1.35 - 0.42 * front + 0.99 * back * back;
      const theta = t * thetaMax;
      const x = -Math.cos(phi) * Math.sin(theta);
      const y = Math.cos(theta);
      const z = Math.sin(phi) * Math.sin(theta);
      const [hx, hy, hz] = deformHeadPoint(x, y, z);
      positions.push(
        center[0] + (hx - center[0]) * 1.045,
        center[1] + (hy - center[1]) * 1.045,
        center[2] + (hz - center[2]) * 1.045,
      );
    }
  }
  const stride = cols + 1;
  for (let r = 0; r < rows - 1; r++) {
    for (let c = 0; c < cols; c++) {
      const a = r * stride + c;
      const b = (r + 1) * stride + c;
      const d = r * stride + c + 1;
      const e = (r + 1) * stride + c + 1;
      indices.push(a, b, d, b, e, d);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}
mesh(head, makeHairGeometry(), M.hair, [0, 0, 0], [0, 0, 0]);
// 耳
ico(head, 0.030, M.skin, [-0.132, 0.000, 0.010], [0.42, 1.0, 0.78], 1);
ico(head, 0.030, M.skin, [0.132, 0.000, 0.010], [0.42, 1.0, 0.78], 1);
ico(head, 0.016, M.skinShade, [-0.138, -0.002, 0.018], [0.35, 0.95, 0.6], 1);
ico(head, 0.016, M.skinShade, [0.138, -0.002, 0.018], [0.35, 0.95, 0.6], 1);

const bun = mesh(head, new THREE.SphereGeometry(0.070, 10, 8), M.hair,
                 [0, 0.212, -0.006], [0.1, 0, 0]);
bun.scale.set(0.92, 0.88, 0.92);
mesh(head, new THREE.TorusGeometry(0.050, 0.008, 6, 14), M.cinnabar,
     [0, 0.176, -0.006], [Math.PI / 2, 0, 0], { cast: false });
const pin = cylinder(head, 0.0065, 0.0065, 0.36, M.gold,
                     [0, 0.222, -0.006], [0, 0, Math.PI / 2], 6);
pin.castShadow = false;
mesh(head, new THREE.SphereGeometry(0.012, 7, 5), M.cinnabar,
     [-0.171, 0.192, -0.012], [0, 0, 0], { cast: false });
mesh(head, new THREE.SphereGeometry(0.009, 7, 5), M.gold,
     [0.171, 0.192, -0.012], [0, 0, 0], { cast: false });
cylinderBetween(head, [-0.09, 0.135, -0.055], [-0.115, 0.055, -0.070],
                0.014, 0.007, M.hair, 5, { cast: false });
cylinderBetween(head, [0.09, 0.135, -0.055], [0.115, 0.055, -0.070],
                0.014, 0.007, M.hair, 5, { cast: false });

/* ============================================================
   六点五、数字人：VRoid 女性形象（Sendagaya Shino）
   VRM 0.x 模型，按 VRoid 骨骼与表情预设驱动；
   来源、CC0 声明与修改说明见 MODEL_SOURCE.md。
   VRM 加载失败时保留上面的程序化形象。
   ============================================================ */

const VRM_MODEL = './models/shino.vrm';
const VRM_STYLE = 'shino';

const DEG = Math.PI / 180;
const AXIS_X = new THREE.Vector3(1, 0, 0);
const AXIS_Y = new THREE.Vector3(0, 1, 0);
const AXIS_Z = new THREE.Vector3(0, 0, 1);

// 手势：四元数偏移，基准是双臂自然下垂的讲解员站姿
const VRM_GESTURES = {
  bow: {
    hold: 2.2,
    head: { nod: 0.20 },
    body: {
      'J_Bip_C_Spine': [[AXIS_X, 5], [AXIS_Z, 1.5]],
      'J_Bip_C_Chest': [[AXIS_X, 3]],
    },
  },
  raise: {
    hold: 2.0,
    arms: {
      R: {
        UpperArm: [[AXIS_Y, 20]],
        LowerArm: [[AXIS_Z, 120]],
        Hand: [[AXIS_X, 60]],
      },
    },
    head: { nod: 0.02 },
  },
  palms: {
    hold: 2.2,
    arms: {
      R: {
        UpperArm: [[AXIS_Y, 10], [AXIS_Z, -8]],
        LowerArm: [[AXIS_Y, 85], [AXIS_Z, 12], [AXIS_X, 105]],
      },
      L: {
        UpperArm: [[AXIS_Y, -10], [AXIS_Z, 8]],
        LowerArm: [[AXIS_Y, -85], [AXIS_Z, -12], [AXIS_X, 105]],
      },
    },
  },
};

const human = {
  root: new THREE.Group(),
  model: null,
  bones: {},
  restQ: new Map(),
  restEuler: new Map(),
  preset: {},
  mouthWeights: { a: 0, i: 0, u: 0, e: 0, o: 0 },
  vowel: 'a',
  vowelClock: 0,
  lastT: 0,
  gestureE: 0,
  ready: false,
  boneCount: 0,
  meshCount: 0,
};
human.root.name = 'digital-human';
character.add(human.root);

function vrmPreset(key, value) {
  for (const { mesh, index, weight } of human.preset[key] || []) {
    mesh.morphTargetInfluences[index] = value * weight;
  }
}

/* VRM 0.x 的表情名在扩展的 blendShapeGroups 里；GLTFLoader 只给数字索引。 */
function buildVrmPresetBinds(root, gltf) {
  const groups = gltf.parser?.json?.extensions?.VRM
    ?.blendShapeMaster?.blendShapeGroups || [];
  const byMeshIndex = new Map();
  root.traverse((o) => {
    if (!o.isMesh || !o.morphTargetInfluences) return;
    const assoc = gltf.parser?.associations?.get(o);
    const mi = assoc && assoc.meshes;
    if (mi === undefined) return;
    if (!byMeshIndex.has(mi)) byMeshIndex.set(mi, []);
    byMeshIndex.get(mi).push(o);
  });
  for (const group of groups) {
    const key = String(group.presetName || group.name || '').toLowerCase();
    if (!key) continue;
    const list = human.preset[key] || (human.preset[key] = []);
    for (const bind of group.binds || []) {
      for (const mesh of byMeshIndex.get(bind.mesh) || []) {
        if (bind.index < mesh.morphTargetInfluences.length) {
          list.push({ mesh, index: bind.index,
                      weight: (bind.weight ?? 100) / 100 });
        }
      }
    }
  }
  return groups.length;
}

function qAxis(axis, deg) {
  return new THREE.Quaternion().setFromAxisAngle(axis, deg * DEG);
}

new GLTFLoader().load(VRM_MODEL, (gltf) => {
  const model = gltf.scene;
  human.model = model;
  // VRM 0.x 在 three.js 里面向 -Z；书案与相机在 +Z，转半圈正对观众。
  model.rotation.y = Math.PI;
  human.root.add(model);

  model.traverse((obj) => {
    if (obj.isBone) {
      human.bones[obj.name] = obj;
      human.boneCount += 1;
    }
    if (obj.isSkinnedMesh) {
      obj.frustumCulled = false;
      human.meshCount += 1;
    }
    if (obj.isMesh) {
      obj.castShadow = true;
      obj.receiveShadow = true;
      const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
      for (const mat of mats) {
        if (!mat) continue;
        mat.side = THREE.FrontSide;
        // VRM 贴图按原色显示，避免 ACES 把肤色和校服洗白
        mat.toneMapped = false;
        mat.needsUpdate = true;
      }
    }
  });

  const presetCount = buildVrmPresetBinds(model, gltf);

  // 讲解员站姿：VRM 默认是 T-pose，上臂在父空间里放下。
  const upperL = human.bones['J_Bip_L_UpperArm'];
  const upperR = human.bones['J_Bip_R_UpperArm'];
  if (upperL) upperL.quaternion.premultiply(qAxis(AXIS_Z, 64));
  if (upperR) upperR.quaternion.premultiply(qAxis(AXIS_Z, -64));

  for (const name of ['J_Bip_C_Head', 'J_Bip_C_Neck']) {
    const bone = human.bones[name];
    if (bone) {
      human.restEuler.set(
        name, new THREE.Euler().setFromQuaternion(bone.quaternion, 'XYZ'));
    }
  }
  for (const name of [
    'J_Bip_L_UpperArm', 'J_Bip_R_UpperArm',
    'J_Bip_L_LowerArm', 'J_Bip_R_LowerArm',
    'J_Bip_L_Hand', 'J_Bip_R_Hand',
    'J_Bip_C_Hips', 'J_Bip_C_Spine', 'J_Bip_C_Chest',
    'J_Bip_C_UpperChest',
  ]) {
    const bone = human.bones[name];
    if (bone) human.restQ.set(name, bone.quaternion.clone());
  }

  const box = new THREE.Box3().setFromObject(model);
  model.position.y -= box.min.y;

  vrmPreset('joy', 0.12);
  human.ready = true;
  body.visible = false;
  console.info(`数字人已就绪：VRM · ${human.boneCount} 骨骼 · `
    + `${human.meshCount} 网格 · ${presetCount} 组表情`);
  if (window.__avatar) {
    window.__avatar.kind = `vrm-${VRM_STYLE}`;
    window.__avatar.bones = human.boneCount;
  }
}, undefined, (err) => {
  console.warn('数字人模型加载失败，保留程序化形象。', err);
  if (window.__avatar) {
    window.__avatar.kind = 'procedural-fallback';
  }
});

function updateHuman(t) {
  if (!human.ready) return;
  const b = human.bones;
  const dt = Math.max(0, Math.min(0.1, t - (human.lastT || t)));
  human.lastT = t;

  const spec = anim.gestureName ? VRM_GESTURES[anim.gestureName] : null;
  let e = 0;
  if (spec) {
    const age = perfNow() - anim.gestureStart;
    const hold = spec.hold || 2.0;
    e = smooth(Math.min(1, Math.max(0, age / 0.25)))
      * smooth(Math.min(1, Math.max(0, (hold - age) / 0.4)));
  }
  human.gestureE = lerp(human.gestureE, e, 0.12);

  // 手臂：始终回到“双臂下垂”的基准，再叠加手势偏移
  for (const side of ['L', 'R']) {
    for (const part of ['UpperArm', 'LowerArm', 'Hand']) {
      const name = `J_Bip_${side}_${part}`;
      const bone = b[name];
      const rest = human.restQ.get(name);
      if (!bone || !rest) continue;
      const q = rest.clone();
      const offsets = spec?.arms?.[side]?.[part];
      if (offsets) {
        for (const [axis, deg] of offsets) {
          q.multiply(qAxis(axis, deg * human.gestureE));
        }
      }
      bone.quaternion.slerp(q, 0.18);
    }
  }

  // 脊柱呼吸与手势带动的轻微侧倾
  const spine = b['J_Bip_C_Spine'];
  const spineRest = human.restQ.get('J_Bip_C_Spine');
  if (spine && spineRest) {
    const q = spineRest.clone();
    q.multiply(qAxis(AXIS_X, Math.sin(t * 1.35) * 0.010));
    q.multiply(qAxis(AXIS_Z, Math.sin(t * 0.45) * 0.006));
    for (const [axis, deg] of spec?.body?.['J_Bip_C_Spine'] || []) {
      q.multiply(qAxis(axis, deg * human.gestureE));
    }
    spine.quaternion.slerp(q, 0.09);
  }
  const chest = b['J_Bip_C_Chest'];
  const chestRest = human.restQ.get('J_Bip_C_Chest');
  if (chest && chestRest) {
    const q = chestRest.clone();
    q.multiply(qAxis(AXIS_Z, Math.sin(t * 0.37) * 0.005));
    for (const [axis, deg] of spec?.body?.['J_Bip_C_Chest'] || []) {
      q.multiply(qAxis(axis, deg * human.gestureE));
    }
    chest.quaternion.slerp(q, 0.09);
  }

  // 头与颈：环顾、说话、点头、手势欠身
  const nodAge = t - anim.nodAt;
  const nod = nodAge >= 0 && nodAge < 0.9
    ? Math.sin((nodAge / 0.9) * Math.PI) * 0.16 : 0;
  const gHead = spec?.head || {};
  const headBone = b['J_Bip_C_Head'];
  const hRest = human.restEuler.get('J_Bip_C_Head');
  if (headBone && hRest) {
    const idleYaw = Math.sin(t * 0.31) * 0.045;
    const speakYaw = anim.speaking * Math.sin(t * 1.7) * 0.018;
    headBone.rotation.set(
      hRest.x + anim.lookY * 0.35 + nod
        + (gHead.nod || 0) * human.gestureE + anim.speaking * 0.012,
      hRest.y + idleYaw + speakYaw + anim.lookX * 0.5,
      hRest.z + Math.sin(t * 0.37) * 0.006,
    );
  }
  const neckBone = b['J_Bip_C_Neck'];
  const nRest = human.restEuler.get('J_Bip_C_Neck');
  if (neckBone && nRest) {
    neckBone.rotation.set(
      nRest.x + nod * 0.35 + anim.lookY * 0.2,
      nRest.y + Math.sin(t * 0.31) * 0.015 + anim.lookX * 0.25,
      nRest.z + Math.sin(t * 0.37) * 0.003,
    );
  }

  // 眨眼与口型：走 VRM 表情预设
  const blink = clamp(anim.blinkValue || 0, 0, 1);
  vrmPreset('blink', blink);
  vrmPreset('blink_l', 0);
  vrmPreset('blink_r', 0);
  vrmPreset('joy', (0.10 + anim.speaking * 0.06) * (1 - blink));

  const speaking = clamp(anim.speaking, 0, 1);
  if (speaking > 0.04) {
    human.vowelClock -= dt;
    if (human.vowelClock <= 0) {
      const vowels = ['a', 'i', 'u', 'e', 'o'];
      human.vowel = vowels[Math.floor(Math.random() * vowels.length)];
      human.vowelClock = 0.14 + Math.random() * 0.10;
    }
  }
  for (const v of ['a', 'i', 'u', 'e', 'o']) {
    const want = speaking > 0.04 && v === human.vowel
      ? 0.10 + speaking * 0.80 : 0;
    human.mouthWeights[v] = lerp(human.mouthWeights[v], want, 0.28);
    vrmPreset(v, human.mouthWeights[v]);
  }

  human.root.position.y = Math.sin(t * 1.1) * 0.0022;
}

/* ============================================================
   七、动作与表情
   ============================================================ */

const REST = {
  right: { shoulder: [-0.10, 0.02, -0.10], elbow: [-0.36, 0, -0.03] },
  left: { shoulder: [-0.10, -0.02, 0.10], elbow: [-0.36, 0, 0.03] },
  head: [0.05, 0, 0],
};
const GESTURES = {
  bow: {
    right: REST.right,
    left: REST.left,
    head: [0.16, 0, 0],
    hold: 2.2,
  },
  raise: {
    right: { shoulder: [-0.74, 0.05, 0.62], elbow: [-0.50, 0, 0.15] },
    left: REST.left,
    head: [-0.02, 0.06, 0],
    hold: 2.0,
  },
  palms: {
    right: { shoulder: [-0.55, 0.05, 0.35], elbow: [-1.10, 0, 0.10] },
    left: { shoulder: [-0.55, -0.05, -0.35], elbow: [-1.10, 0, -0.10] },
    head: [-0.02, 0, 0],
    hold: 2.2,
  },
  nod: { hold: 0.65 },
  reset: { right: REST.right, left: REST.left, head: REST.head, hold: 0.01 },
};

let debugPose = null;

const anim = {
  speaking: 0,
  targetSpeaking: 0,
  blinkAt: 2.2,
  blinkStart: -10,
  blinkValue: 0,
  gesture: null,
  gestureStart: -10,
  gestureName: '',
  lookX: 0,
  lookY: 0,
  targetLookX: 0,
  targetLookY: 0,
  nodAt: -10,
  nodPhase: 0,
  headX: 0,
  headY: 0,
  headZ: 0,
};

function setJoint(group, target, alpha = 0.12) {
  if (!group) return;
  group.rotation.x = lerp(group.rotation.x, target[0], alpha);
  group.rotation.y = lerp(group.rotation.y, target[1], alpha);
  group.rotation.z = lerp(group.rotation.z, target[2], alpha);
}

function applyPose(pose, alpha = 0.12) {
  if (!pose) return;
  if (pose.right) {
    setJoint(armR.shoulder, pose.right.shoulder, alpha);
    setJoint(armR.elbow, pose.right.elbow, alpha);
  }
  if (pose.left) {
    setJoint(armL.shoulder, pose.left.shoulder, alpha);
    setJoint(armL.elbow, pose.left.elbow, alpha);
  }
}

function currentRestPose() {
  return { right: REST.right, left: REST.left };
}

function playGesture(name, duration) {
  const spec = GESTURES[name];
  if (!spec) return false;
  anim.gesture = spec;
  anim.gestureStart = perfNow();
  anim.gestureName = name;
  window.clearTimeout(anim.gestureTimer);
  const hold = (duration || spec.hold || 1.8) * 1000;
  anim.gestureTimer = window.setTimeout(() => {
    anim.gesture = null;
    anim.gestureName = '';
  }, hold);
  if (name === 'nod') {
    anim.nodAt = perfNow();
    anim.nodPhase = 0;
  }
  return true;
}

function perfNow() {
  return performance.now() / 1000;
}

function blink() {
  anim.blinkStart = perfNow();
}

function setSpeaking(level) {
  anim.targetSpeaking = clamp(Number(level) || 0, 0, 1);
}

function nod() {
  playGesture('nod');
}

/* ============================================================
   八、渲染循环
   ============================================================ */

const clock = new THREE.Clock();
let ready = false;

function tick() {
  const t = clock.getElapsedTime();

  // 呼吸与极轻的站姿摆动
  const breath = Math.sin(t * 1.35);
  torso.scale.y = 1 + breath * 0.007;
  torso.position.y = 1.245 + breath * 0.0035;
  torso.rotation.z = Math.sin(t * 0.45) * 0.004;
  head.position.y = 1.795 + Math.sin(t * 1.35 + 0.4) * 0.0032;

  // 眨眼
  if (t >= anim.blinkAt) {
    anim.blinkStart = t;
    anim.blinkAt = t + 3.2 + Math.random() * 2.6;
  }
  const blinkAge = t - anim.blinkStart;
  let eyeScale = 1;
  if (blinkAge >= 0 && blinkAge < 0.16) {
    const k = blinkAge < 0.07 ? blinkAge / 0.07
      : 1 - (blinkAge - 0.07) / 0.09;
    eyeScale = Math.max(0.08, 1 - smooth(k) * 0.94);
  }
  eyeL.scale.y = eyeScale;
  eyeR.scale.y = eyeScale;
  anim.blinkValue = 1 - eyeScale;

  // 视线：轻微跟随鼠标，静止时缓慢环顾
  anim.lookX = lerp(anim.lookX, anim.targetLookX, 0.05);
  anim.lookY = lerp(anim.lookY, anim.targetLookY, 0.05);
  const idleYaw = Math.sin(t * 0.31) * 0.045;
  const speakingYaw = anim.speaking * Math.sin(t * 1.7) * 0.018;
  const gHead = anim.gesture && anim.gesture.head ? anim.gesture.head : null;
  anim.headX = lerp(anim.headX, gHead ? gHead[0] - REST.head[0] : 0, 0.10);
  anim.headY = lerp(anim.headY, gHead ? gHead[1] : 0, 0.10);
  anim.headZ = lerp(anim.headZ, gHead ? gHead[2] : 0, 0.10);
  head.rotation.y = lerp(head.rotation.y,
                         idleYaw + speakingYaw + anim.lookX + anim.headY,
                         0.08);
  head.rotation.x = lerp(head.rotation.x,
                         REST.head[0] + anim.lookY + anim.speaking * 0.012
                         + anim.headX,
                         0.08);
  head.rotation.z = Math.sin(t * 0.37) * 0.006 + anim.headZ;

  // 口型与下颌
  anim.speaking = lerp(anim.speaking, anim.targetSpeaking, 0.22);
  const mouthOpen = anim.speaking;
  mouth.scale.y = 0.55 + mouthOpen * 2.3;
  mouth.scale.x = 0.92 + mouthOpen * 0.22;
  jaw.rotation.x = mouthOpen * 0.16;
  jaw.position.y = -0.058 - mouthOpen * 0.006;

  // 手势：目标姿态 → 平滑过渡；结束后回落到呼吸姿态
  const pose = anim.gesture || currentRestPose();
  applyPose(pose, anim.gesture ? 0.16 : 0.09);
  if (debugPose) applyPose(debugPose, 0.5);
  if (!anim.gesture) {
    armR.shoulder.rotation.z += Math.sin(t * 1.2) * 0.0015;
    armL.shoulder.rotation.z -= Math.sin(t * 1.2) * 0.0015;
  }

  // 点头是短促的叠加动作
  const nodAge = t - anim.nodAt;
  if (nodAge >= 0 && nodAge < 0.9) {
    const k = nodAge / 0.9;
    head.rotation.x += Math.sin(k * Math.PI) * 0.16;
  }

  // VRM 数字人：同一套 anim 状态驱动
  updateHuman(t);

  // 香炉青烟
  smoke.forEach((item, i) => {
    const k = (t * 0.18 + item.phase) % 1;
    const sp = item.sprite;
    sp.position.y = 1.02 + k * 0.72;
    sp.position.x = item.baseX + Math.sin(t * 0.6 + i) * 0.025
      + k * 0.05;
    sp.material.opacity = 0.14 * (1 - k) * (0.6 + 0.4 * Math.sin(i + t));
  });

  // 浮纸与微尘
  paperSlips.forEach((item) => {
    item.mesh.position.y = item.baseY
      + Math.sin(t * item.speed + item.phase) * 0.035;
    item.mesh.rotation.y = item.baseRY
      + Math.sin(t * 0.18 + item.phase) * 0.06;
  });
  dust.rotation.y = t * 0.008;

  // 灯火呼吸
  const flicker = 0.92 + Math.sin(t * 13.7) * 0.045
    + Math.sin(t * 7.3 + 1.2) * 0.03;
  flame.scale.set(0.92 + flicker * 0.08, flicker, 0.92 + flicker * 0.08);
  flameGlow.material.opacity = 0.42 + flicker * 0.12;
  lampLight.intensity = 2.1 + flicker * 0.25;

  // 相机极轻的呼吸漂移
  if (camOverride) {
    camera.position.copy(camOverride.pos);
    camera.lookAt(camOverride.look);
  } else {
    camera.position.x = camBase.x + Math.sin(t * 0.19) * 0.018;
    camera.position.y = camBase.y + Math.sin(t * 0.27 + 0.7) * 0.012;
    camera.lookAt(camLook);
  }

  renderer.render(scene, camera);
  if (!ready) {
    ready = true;
    window.__avatar.ready = true;
    const loading = document.getElementById('stage-loading');
    if (loading) loading.classList.add('is-gone');
  }
  requestAnimationFrame(tick);
}

// 鼠标/触控轻微改变视线
stage.addEventListener('pointermove', (event) => {
  const rect = stage.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  const nx = (event.clientX - rect.left) / rect.width * 2 - 1;
  const ny = (event.clientY - rect.top) / rect.height * 2 - 1;
  anim.targetLookX = clamp(nx * 0.09, -0.10, 0.10);
  anim.targetLookY = clamp(ny * 0.045, -0.05, 0.05);
});
stage.addEventListener('pointerleave', () => {
  anim.targetLookX = 0;
  anim.targetLookY = 0;
});

/* ============================================================
   九、页面数据与语音
   ============================================================ */

const $ = (id) => document.getElementById(id);
const ui = {
  status: $('dh-status'),
  captionKicker: $('caption-kicker'),
  captionText: $('caption-text'),
  scriptList: $('script-list'),
  scriptCount: $('script-count'),
  source: $('dh-source'),
  sourceTitle: $('source-title'),
  sourceNote: $('source-note'),
  play: $('play'),
  pause: $('pause'),
  stop: $('stop'),
  progressFill: $('progress-fill'),
  progressLabel: $('progress-label'),
  rate: $('rate'),
  rateValue: $('rate-value'),
  mute: $('mute'),
  voiceName: $('voice-name'),
  voiceHint: $('voice-hint'),
  askForm: $('ask-form'),
  askInput: $('ask-input'),
  askSubmit: $('ask-submit'),
  answer: $('answer'),
  answerBody: $('answer-body'),
  answerSources: $('answer-sources'),
  answerClose: $('answer-close'),
  toast: $('dh-toast'),
  loading: $('stage-loading'),
};

const speech = window.speechSynthesis || null;
const state = {
  scripts: [],
  activeId: '',
  queue: [],
  index: 0,
  playing: false,
  paused: false,
  muted: false,
  token: 0,
  segmentStarted: 0,
  segmentDuration: 0,
  timer: null,
  boundaryChar: 0,
  boundaryLength: 0,
  voice: null,
  voicePack: null,
  audio: null,
  audioCtx: null,
  audioAnalyser: null,
  audioSource: null,
  audioRaf: 0,
};

function setStatus(text, speaking = false) {
  if (!ui.status) return;
  ui.status.innerHTML = '<span class="dh-dot"></span>';
  ui.status.appendChild(document.createTextNode(text));
  ui.status.classList.toggle('is-speaking', speaking);
}

function toast(text) {
  if (!ui.toast) return;
  ui.toast.textContent = text;
  ui.toast.hidden = false;
  window.clearTimeout(toast.timer);
  toast.timer = window.setTimeout(() => { ui.toast.hidden = true; }, 2600);
}

function escapeHtml(text) {
  return String(text || '').replace(/[&<>"']/g, (ch) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[ch]));
}

function caption(kicker, text, quote = false) {
  if (!ui.captionKicker || !ui.captionText) return;
  ui.captionKicker.textContent = kicker || '';
  if (quote) {
    ui.captionText.innerHTML = `<span class="quote">“${escapeHtml(text)}”</span>`;
  } else {
    ui.captionText.textContent = text || '';
  }
}

function setSource(source) {
  if (!ui.source) return;
  if (!source || !source.title) {
    ui.source.hidden = true;
    return;
  }
  ui.source.hidden = false;
  ui.sourceTitle.textContent = `《${source.title}》`;
  ui.sourceNote.textContent = source.note || '';
}

function renderScripts() {
  if (!ui.scriptList) return;
  ui.scriptCount.textContent = `${state.scripts.length} 段`;
  if (!state.scripts.length) {
    ui.scriptList.innerHTML =
      '<div class="script-skeleton">库里还没有可讲的内容。先去采集或粘贴几篇文稿。</div>';
    return;
  }
  ui.scriptList.innerHTML = state.scripts.map((item, i) => `
    <button type="button" class="script-item${item.id === state.activeId ? ' is-active' : ''}" data-script="${escapeHtml(item.id)}">
      <span class="no">${String(i + 1).padStart(2, '0')}</span>
      <span class="copy"><strong>${escapeHtml(item.label)}</strong><small>${escapeHtml(item.kicker || '')}</small></span>
      <span class="dur">${item.segments ? item.segments.length : 0} 段</span>
    </button>`).join('');
  ui.scriptList.querySelectorAll('[data-script]').forEach((button) => {
    button.addEventListener('click', () => selectScript(button.dataset.script, true));
  });
}

function pickVoice() {
  if (!speech) return null;
  const voices = speech.getVoices();
  if (!voices.length) return null;
  const zh = voices.filter((v) => /^(zh|cmn)/i.test(v.lang || '')
    || /chinese|中文|普通话|国語/i.test(`${v.name} ${v.lang}`));
  // 优先本机女声；问答等动态内容没有预合成音频时使用。
  const female = zh.find((v) => /xiaoxiao|xiaoyi|huihui|yaoyao|female|女/i
    .test(v.name || ''));
  return female || zh[0] || null;
}

function voiceRate() {
  const value = parseFloat(ui.rate && ui.rate.value);
  return Number.isFinite(value) && value > 0 ? value : 1;
}

function voiceLabel(voice) {
  return voice && voice.name ? String(voice.name).split(' - ')[0] : '';
}

function refreshVoice() {
  state.voice = pickVoice();
  if (!ui.voiceName) return;
  if (state.voicePack) {
    ui.voiceName.textContent = '玄一 · 女声 · 本地合成';
    ui.voiceHint.textContent = state.voice
      ? `讲解使用本地合成的女声，不上传文本；问道回答用本机女声（${voiceLabel(state.voice)}）。`
      : '讲解使用本地合成的女声，不上传文本；问道回答时若无本机语音则只显示字幕。';
    return;
  }
  if (!speech) {
    ui.voiceName.textContent = '无语音合成';
    ui.voiceHint.textContent = '当前浏览器不支持语音合成，字幕仍会正常显示。';
    return;
  }
  if (!state.voice) {
    ui.voiceName.textContent = '未找到中文语音';
    ui.voiceHint.textContent = '本机未安装中文语音包；字幕会照常显示，可到系统设置里添加中文语音。';
    return;
  }
  ui.voiceName.textContent = voiceLabel(state.voice);
  ui.voiceHint.textContent = '讲解与问答由本机浏览器女声合成，不上传文本。';
}

async function loadVoicePack() {
  try {
    const response = await fetch('/avatar/voice/manifest.json',
                                 { cache: 'no-store' });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const data = await response.json();
    if (!data || !data.scripts) throw new Error('manifest 格式不正确');
    const first = Object.values(data.scripts)[0];
    const clip = first && first.segments ? first.segments[0] : null;
    if (!clip || !clip.file) throw new Error('manifest 没有可播放片段');
    // 清单可能存在但 WAV 尚未部署或 MIME 未生效，先探测再启用。
    const probe = await fetch(
      `/avatar/voice/${encodeURIComponent(clip.file)}`,
      { method: 'HEAD', cache: 'no-store' });
    if (!probe.ok) throw new Error(`音频探测失败 HTTP ${probe.status}`);
    state.voicePack = data;
    console.info(`讲解语音包已就绪：${data.count || '?'} 段本地合成音频`);
  } catch (_) {
    state.voicePack = null;
    console.info('未找到本地讲解语音包，使用浏览器女声。');
  }
  refreshVoice();
}

if (speech) {
  refreshVoice();
  speech.onvoiceschanged = refreshVoice;
  window.setTimeout(refreshVoice, 700);
} else {
  refreshVoice();
}
loadVoicePack();

function splitSpeech(text) {
  const clean = String(text || '').replace(/\s+/g, ' ').trim();
  if (clean.length <= 90) return [clean];
  const parts = [];
  let rest = clean;
  while (rest.length > 90) {
    let cut = -1;
    for (const mark of ['。', '！', '？', '；', '，', '. ', '! ', '? ', '; ']) {
      const at = rest.lastIndexOf(mark, 90);
      if (at > cut) cut = at + mark.length;
    }
    if (cut < 20) cut = 90;
    parts.push(rest.slice(0, cut).trim());
    rest = rest.slice(cut).trim();
  }
  if (rest) parts.push(rest);
  return parts;
}

function voiceClipFor(scriptId, index, text) {
  const entry = state.voicePack?.scripts?.[scriptId]?.segments?.[index];
  if (!entry || !entry.file || entry.text !== text) return null;
  return entry;
}

function ensureAudioGraph() {
  if (state.audioCtx) {
    if (state.audioCtx.state === 'suspended') {
      state.audioCtx.resume().catch(() => {});
    }
    return state.audioCtx;
  }
  const Ctx = window.AudioContext || window.webkitAudioContext;
  if (!Ctx) return null;
  try {
    state.audioCtx = new Ctx();
    state.audioAnalyser = state.audioCtx.createAnalyser();
    state.audioAnalyser.fftSize = 1024;
    state.audioAnalyser.smoothingTimeConstant = 0.55;
    state.audioAnalyser.connect(state.audioCtx.destination);
    return state.audioCtx;
  } catch (_) {
    state.audioCtx = null;
    state.audioAnalyser = null;
    return null;
  }
}

function stopAudio() {
  if (state.audioRaf) {
    window.cancelAnimationFrame(state.audioRaf);
    state.audioRaf = 0;
  }
  if (state.audio) {
    try { state.audio.pause(); } catch (_) { /* ignore */ }
  }
  if (state.audioSource) {
    try { state.audioSource.disconnect(); } catch (_) { /* ignore */ }
  }
  state.audio = null;
  state.audioSource = null;
  setSpeaking(0);
}

function pumpAudio(token, audio, clip) {
  const analyser = state.audioAnalyser;
  const data = analyser ? new Uint8Array(analyser.fftSize) : null;
  const tick = () => {
    if (token !== state.token || state.audio !== audio) return;
    if (audio.paused) {
      state.audioRaf = window.requestAnimationFrame(tick);
      return;
    }
    const total = Number.isFinite(audio.duration) && audio.duration > 0
      ? audio.duration : (clip.duration || 1);
    const k = clamp(audio.currentTime / total, 0, 1);
    updateProgress((state.index + k) / Math.max(1, state.queue.length));
    if (state.muted) {
      setSpeaking(0);
    } else if (analyser && data && state.audioCtx
               && state.audioCtx.state === 'running') {
      analyser.getByteTimeDomainData(data);
      let sum = 0;
      for (let i = 0; i < data.length; i++) {
        const v = (data[i] - 128) / 128;
        sum += v * v;
      }
      const rms = Math.sqrt(sum / data.length);
      setSpeaking(clamp((rms - 0.004) * 7.5, 0, 0.95));
    } else {
      setSpeaking(0.22 + 0.28 * Math.abs(Math.sin(audio.currentTime * 9.5)));
    }
    state.audioRaf = window.requestAnimationFrame(tick);
  };
  if (state.audioRaf) window.cancelAnimationFrame(state.audioRaf);
  state.audioRaf = window.requestAnimationFrame(tick);
}

function playVoiceClip(clip, token, done) {
  const url = `/avatar/voice/${encodeURIComponent(clip.file)}`;
  stopAudio();
  if (!window.Audio) {
    speakText(clip.text, token, done, null);
    return;
  }
  const audio = new Audio();
  audio.src = url;
  audio.preload = 'auto';
  audio.volume = state.muted ? 0 : 1;
  audio.muted = state.muted;
  audio.playbackRate = voiceRate();
  audio.preservesPitch = true;
  state.audio = audio;
  state.segmentStarted = performance.now();
  state.segmentDuration = (clip.duration || 3) * 1000;
  let finished = false;
  let started = false;

  const finish = () => {
    if (finished) return;
    finished = true;
    if (token !== state.token) return;
    stopAudio();
    done();
  };

  const fallback = () => {
    if (finished) return;
    finished = true;
    if (token !== state.token) return;
    console.warn('讲解音频加载失败，回退到本机女声。', url);
    stopAudio();
    speakText(clip.text, token, done, null);
  };

  const start = () => {
    if (started || finished || token !== state.token
        || state.audio !== audio) return;
    started = true;
    const ctx = ensureAudioGraph();
    // 只有 AudioContext 真正在运行时才接管媒体输出；
    // 否则保持 <audio> 默认输出，避免无声，口型退回节奏驱动。
    if (ctx && ctx.state === 'running' && state.audioAnalyser) {
      try {
        state.audioSource = ctx.createMediaElementSource(audio);
        state.audioSource.connect(state.audioAnalyser);
      } catch (_) {
        state.audioSource = null;
      }
    }
    audio.play().then(() => {
      if (token !== state.token || state.audio !== audio) {
        try { audio.pause(); } catch (_) { /* ignore */ }
        return;
      }
      if (state.paused) audio.pause();
      pumpAudio(token, audio, clip);
    }).catch((error) => {
      if (error && error.name === 'AbortError') return;
      fallback();
    });
  };

  audio.addEventListener('ended', finish);
  audio.addEventListener('error', fallback);
  if (audio.readyState >= 2) start();
  else audio.addEventListener('canplay', start, { once: true });
}

function speakFallback(text, token, done) {
  const duration = clamp(text.length * 175, 1600, 16000);
  const started = performance.now();
  state.segmentStarted = started;
  state.segmentDuration = duration;
  if (state.timer) window.clearInterval(state.timer);
  state.timer = window.setInterval(() => {
    if (token !== state.token) return;
    if (state.paused) return;
    const k = (performance.now() - started) / duration;
    if (k >= 1) {
      window.clearInterval(state.timer);
      state.timer = null;
      setSpeaking(0);
      updateProgress(1);
      done();
      return;
    }
    const level = state.muted ? 0 : 0.3 + 0.35 * Math.abs(
      Math.sin(k * Math.PI * 15 + anim.gestureStart));
    setSpeaking(level);
    updateProgress(k);
  }, 90);
}

function speakText(text, token, done, clip = null) {
  if (clip) {
    playVoiceClip(clip, token, done);
    return;
  }
  const pieces = splitSpeech(text);
  let pieceIndex = 0;
  state.boundaryChar = 0;
  state.boundaryLength = 0;

  const next = () => {
    if (token !== state.token) return;
    if (pieceIndex >= pieces.length) {
      setSpeaking(0);
      done();
      return;
    }
    const piece = pieces[pieceIndex++];
    state.boundaryChar = 0;
    state.boundaryLength = piece.length;

    if (!speech || state.muted) {
      speakFallback(piece, token, next);
      return;
    }

    const utter = new SpeechSynthesisUtterance(piece);
    utter.lang = 'zh-CN';
    utter.rate = voiceRate();
    utter.pitch = 1.0;
    utter.volume = 1;
    if (state.voice) utter.voice = state.voice;
    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      setSpeaking(0);
      next();
    };
    utter.onstart = () => {
      state.segmentStarted = performance.now();
      state.segmentDuration = clamp(piece.length * 230, 1200, 18000);
      setStatus('正在讲给你听', true);
    };
    utter.onboundary = (event) => {
      if (token !== state.token) return;
      state.boundaryChar = event.charIndex || 0;
      const bump = 0.35 + Math.random() * 0.4;
      setSpeaking(bump);
      window.setTimeout(() => {
        if (token === state.token) setSpeaking(0.12);
      }, 90);
    };
    utter.onend = finish;
    utter.onerror = () => {
      if (token !== state.token) return;
      finished = true;
      speakFallback(piece, token, next);
    };
    speech.speak(utter);
  };
  next();
}

function updateProgress(k) {
  if (!ui.progressFill) return;
  const value = clamp(k, 0, 1);
  ui.progressFill.style.width = `${Math.round(value * 100)}%`;
  if (ui.progressLabel) {
    if (!state.playing) {
      ui.progressLabel.textContent = state.queue.length ? '已停' : '未开始';
    } else if (state.paused) {
      ui.progressLabel.textContent = '已暂停';
    } else {
      ui.progressLabel.textContent =
        `${Math.min(state.index + 1, state.queue.length)} / ${state.queue.length}`;
    }
  }
}

function stopPlayback(resetProgress = true) {
  state.token += 1;
  state.playing = false;
  state.paused = false;
  state.queue = [];
  state.index = 0;
  setSpeaking(0);
  if (speech) {
    try { speech.cancel(); } catch (_) { /* ignore */ }
  }
  stopAudio();
  if (state.timer) {
    window.clearInterval(state.timer);
    state.timer = null;
  }
  if (resetProgress) {
    if (ui.progressFill) ui.progressFill.style.width = '0%';
    if (ui.progressLabel) ui.progressLabel.textContent = '未开始';
  }
  if (ui.play) ui.play.textContent = state.activeId ? '重讲' : '开讲';
  if (ui.pause) ui.pause.textContent = '暂停';
  setStatus('静候提问');
}

function playScript(script) {
  if (!script || !script.segments || !script.segments.length) {
    toast('这一段还没有讲稿。');
    return;
  }
  ensureAudioGraph();
  stopPlayback(false);
  const token = state.token;
  state.queue = script.segments;
  state.index = 0;
  state.playing = true;
  state.paused = false;
  if (script.id !== 'ask') {
    state.activeId = script.id;
    renderScripts();
  }
  if (ui.play) ui.play.textContent = '重讲';
  setStatus('正在讲给你听', true);

  const step = () => {
    if (token !== state.token || !state.playing) return;
    if (state.index >= state.queue.length) {
      state.playing = false;
      setSpeaking(0);
      if (ui.progressFill) ui.progressFill.style.width = '100%';
      if (ui.progressLabel) ui.progressLabel.textContent = '讲完了';
      if (ui.play) ui.play.textContent = '重讲';
      setStatus('这一段讲完了');
      playGesture('nod');
      return;
    }
    const segment = state.queue[state.index];
    const quote = Boolean(segment.quote);
    caption(segment.kicker || script.kicker || script.label,
            segment.text, quote);
    setSource(segment.source || null);
    updateProgress(state.index / state.queue.length);
    const delay = state.index === 0 ? 280 : 480;
    window.setTimeout(() => {
      if (token !== state.token || !state.playing) return;
      const clip = voiceClipFor(script.id, state.index, segment.text);
      speakText(segment.text, token, () => {
        if (token !== state.token || !state.playing) return;
        state.index += 1;
        updateProgress(state.index / state.queue.length);
        window.setTimeout(step, 260);
      }, clip);
    }, delay);
  };
  step();
}

function selectScript(id, autoplay) {
  const script = state.scripts.find((item) => item.id === id);
  if (!script) return;
  state.activeId = id;
  renderScripts();
  caption(script.kicker || '请玄一讲一段', script.intro || script.label);
  setSource(null);
  if (autoplay) {
    playScript(script);
  } else if (ui.play) {
    ui.play.textContent = '开讲';
  }
}

async function loadScripts() {
  try {
    const response = await fetch('/avatar/api/scripts', {
      headers: { Accept: 'application/json' },
      cache: 'no-store',
    });
    const data = await response.json();
    if (!data || !data.ok) throw new Error(data && data.error || '读取失败');
    state.scripts = data.scripts || [];
    if (state.scripts.length) {
      state.activeId = state.scripts[0].id;
      renderScripts();
      selectScript(state.scripts[0].id, false);
      setStatus(`已备好 ${state.scripts.length} 段讲解`);
    } else {
      renderScripts();
      setStatus('库里还没有可讲的篇目');
    }
  } catch (error) {
    ui.scriptList.innerHTML =
      '<div class="script-skeleton">讲稿读取失败，请刷新页面再试。</div>';
    setStatus('讲稿读取失败');
    console.error(error);
  }
}

/* ---------- 问道 ---------- */

async function askQuestion(question) {
  const clean = String(question || '').trim();
  if (!clean) {
    toast('先写下想问的问题。');
    return;
  }
  ui.askSubmit.disabled = true;
  ui.answer.hidden = false;
  ui.answerBody.textContent = '玄一正在翻书…';
  ui.answerSources.innerHTML = '';
  setStatus('正在翻书', true);
  playGesture('palms');
  try {
    const response = await fetch('/avatar/api/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question: clean }),
    });
    const data = await response.json();
    if (!data || !data.ok) {
      ui.answerBody.textContent = (data && data.error)
        || '这个问题暂时没有找到答案。';
      ui.answerSources.innerHTML = '';
      setStatus('没有找到有据的回答');
      setSpeaking(0);
      return;
    }
    const answer = data.answer || '';
    ui.answerBody.textContent = answer;
    const citations = data.citations || [];
    ui.answerSources.innerHTML = citations.map((item) => {
      const title = escapeHtml(item.title || '库内文稿');
      const quote = escapeHtml(item.quote || '');
      const href = item.article_id ? `/read/${encodeURIComponent(item.article_id)}`
        : '#';
      return `<a href="${href}" target="_blank" rel="noopener noreferrer">${title}${quote ? `：${quote}` : ''}</a>`;
    }).join('');
    const kicker = data.mode === 'local' ? '据库直答' : '综合回答';
    caption(`问道 · ${kicker}`, answer);
    setSource(citations.length ? {
      title: citations[0].title || '库内文稿',
      note: citations[0].quote || '',
    } : null);
    setStatus('回答完毕');
    playScript({
      id: 'ask',
      label: '问道',
      kicker: '问道',
      segments: [{ text: answer, quote: false, source: citations[0] || null }],
    });
  } catch (error) {
    ui.answerBody.textContent = '问答接口没有响应，请稍后再试。';
    setStatus('问答接口没有响应');
    console.error(error);
  } finally {
    ui.askSubmit.disabled = false;
  }
}

/* ============================================================
   十、事件绑定
   ============================================================ */

document.querySelectorAll('[data-gesture]').forEach((button) => {
  button.addEventListener('click', () => {
    const name = button.dataset.gesture;
    if (name === 'reset') {
      anim.gesture = null;
      anim.gestureName = '';
      window.clearTimeout(anim.gestureTimer);
      applyPose(currentRestPose(), 0.3);
      return;
    }
    playGesture(name);
  });
});

function togglePause() {
  if (!state.playing) return;
  state.paused = !state.paused;
  if (ui.pause) ui.pause.textContent = state.paused ? '继续' : '暂停';
  if (ui.play) ui.play.textContent = state.paused ? '继续' : '重讲';
  if (speech) {
    try {
      if (state.paused) speech.pause();
      else speech.resume();
    } catch (_) { /* ignore */ }
  }
  if (state.audio) {
    if (state.paused) {
      try { state.audio.pause(); } catch (_) { /* ignore */ }
    } else {
      ensureAudioGraph();
      state.audio.play().catch(() => {});
    }
  }
  setSpeaking(state.paused ? 0 : 0.3);
  setStatus(state.paused ? '已暂停' : '正在讲给你听', !state.paused);
  updateProgress(state.index / Math.max(1, state.queue.length));
}

if (ui.play) {
  ui.play.addEventListener('click', () => {
    if (state.playing) {
      if (state.paused) togglePause();
      else stopPlayback();
      return;
    }
    const script = state.scripts.find((item) => item.id === state.activeId);
    if (script) playScript(script);
    else toast('先选一段讲解。');
  });
}

if (ui.pause) {
  ui.pause.addEventListener('click', togglePause);
}

if (ui.stop) {
  ui.stop.addEventListener('click', () => stopPlayback());
}

if (ui.rate) {
  ui.rate.addEventListener('input', () => {
    ui.rateValue.textContent = Number(ui.rate.value).toFixed(2);
    if (state.audio) state.audio.playbackRate = voiceRate();
  });
}

if (ui.mute) {
  ui.mute.addEventListener('click', () => {
    state.muted = !state.muted;
    ui.mute.setAttribute('aria-pressed', state.muted ? 'true' : 'false');
    ui.mute.textContent = state.muted ? '已静音' : '静音';
    if (state.audio) {
      state.audio.muted = state.muted;
      state.audio.volume = state.muted ? 0 : 1;
    } else if (state.muted && speech) {
      try { speech.cancel(); } catch (_) { /* ignore */ }
    }
    setSpeaking(0);
    toast(state.muted ? '已静音，字幕照常显示。' : '已恢复声音。');
  });
}

if (ui.askForm) {
  ui.askForm.addEventListener('submit', (event) => {
    event.preventDefault();
    askQuestion(ui.askInput.value);
  });
  ui.askInput.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      askQuestion(ui.askInput.value);
    }
  });
}

if (ui.answerClose) {
  ui.answerClose.addEventListener('click', () => { ui.answer.hidden = true; });
}

/* ============================================================
   十一、对外接口与启动
   ============================================================ */

window.__avatar = {
  ready: false,
  kind: `vrm-${VRM_STYLE}`,
  presets: ['a', 'i', 'u', 'e', 'o', 'blink', 'joy'],
  bones: 0,
  setSpeaking,
  gesture: (name) => playGesture(name),
  nod,
  blink,
  setMuted: (value) => {
    state.muted = Boolean(value);
    if (ui.mute) {
      ui.mute.setAttribute('aria-pressed', state.muted ? 'true' : 'false');
      ui.mute.textContent = state.muted ? '已静音' : '静音';
    }
  },
  speak: (text) => {
    stopPlayback(false);
    const token = state.token;
    state.playing = true;
    state.queue = [{ text }];
    state.index = 0;
    speakText(text, token, () => {
      state.playing = false;
      setSpeaking(0);
    });
  },
  stop: () => stopPlayback(),
  debug: () => ({
    kind: `vrm-${VRM_STYLE}`,
    ready,
    modelReady: human.ready,
    bones: human.boneCount,
    speaking: anim.speaking,
    gesture: anim.gestureName,
    voice: state.voice ? state.voice.name : null,
    voicePack: state.voicePack ? state.voicePack.count : 0,
    audioCtx: state.audioCtx ? state.audioCtx.state : null,
    scripts: state.scripts.length,
    playing: state.playing,
    paused: state.paused,
    index: state.index,
    audio: state.audio ? {
      time: Math.round(state.audio.currentTime * 100) / 100,
      duration: Number.isFinite(state.audio.duration)
        ? Math.round(state.audio.duration * 100) / 100 : null,
      paused: state.audio.paused,
      muted: state.audio.muted,
      rate: state.audio.playbackRate,
    } : null,
    mouth: human.ready ? human.mouthWeights.a : mouth.scale.y,
    headYaw: human.ready && human.bones['J_Bip_C_Head']
      ? human.bones['J_Bip_C_Head'].rotation.y : head.rotation.y,
  }),
  captureAt: () => renderer.domElement.toDataURL('image/png'),
  setCamera: (x, y, z, tx, ty, tz) => {
    camOverride = {
      pos: new THREE.Vector3(x, y, z),
      look: new THREE.Vector3(tx, ty, tz),
    };
    camera.position.set(x, y, z);
    camera.lookAt(camOverride.look);
  },
  resetCamera: () => {
    camOverride = null;
    camera.position.copy(camBase);
    camera.lookAt(camLook);
  },
  handPos: (side = 'right') => {
    const target = side === 'left' ? armL.hand : armR.hand;
    const p = new THREE.Vector3();
    target.getWorldPosition(p);
    return { x: p.x, y: p.y, z: p.z };
  },
  setPose: (pose) => { debugPose = pose; },
  clearPose: () => { debugPose = null; },
  measurePose: (shoulder, elbow, side = 'right') => {
    const arm = side === 'left' ? armL : armR;
    const saveS = arm.shoulder.rotation.clone();
    const saveE = arm.elbow.rotation.clone();
    arm.shoulder.rotation.set(...shoulder);
    arm.elbow.rotation.set(...elbow);
    arm.shoulder.updateMatrixWorld(true);
    const hand = new THREE.Vector3();
    const joint = new THREE.Vector3();
    arm.hand.getWorldPosition(hand);
    arm.elbow.getWorldPosition(joint);
    arm.shoulder.rotation.copy(saveS);
    arm.elbow.rotation.copy(saveE);
    arm.shoulder.updateMatrixWorld(true);
    return {
      hand: { x: hand.x, y: hand.y, z: hand.z },
      elbow: { x: joint.x, y: joint.y, z: joint.z },
    };
  },
};

tick();
loadScripts();

// 页面离开时停止朗读，避免后台继续发声
window.addEventListener('pagehide', () => {
  stopAudio();
  if (speech) {
    try { speech.cancel(); } catch (_) { /* ignore */ }
  }
});
