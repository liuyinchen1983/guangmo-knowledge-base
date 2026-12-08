import * as THREE from './vendor/three.module.js';

/* ============================================================
   《神亭交锋》 · 通用工具
   固定种子随机、材质缓存、低模几何辅助、时间轨采样
   ============================================================ */

export const TAU = Math.PI * 2;

export const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
export const lerp = (a, b, t) => a + (b - a) * t;
export const smooth = (t) => {
  t = clamp(t, 0, 1);
  return t * t * (3 - 2 * t);
};
export const smoother = (t) => {
  t = clamp(t, 0, 1);
  return t * t * t * (t * (t * 6 - 15) + 10);
};
export const ramp = (a, b, v) => smooth((v - a) / (b - a));

export function lerpAngle(a, b, t) {
  let d = ((b - a + Math.PI) % TAU + TAU) % TAU - Math.PI;
  return a + d * t;
}

/** 在一个或多个属性关键帧之间平滑采样。keys: [{t, v:[...numbers]}] */
export function sampleTrack(keys, t) {
  if (t <= keys[0].t) return keys[0].v.slice();
  const last = keys[keys.length - 1];
  if (t >= last.t) return last.v.slice();
  let i = 0;
  while (i < keys.length - 2 && t > keys[i + 1].t) i++;
  const a = keys[i];
  const b = keys[i + 1];
  const k = smooth((t - a.t) / (b.t - a.t));
  return a.v.map((x, j) => x + (b.v[j] - x) * k);
}

/** 位置采样，角度分量单独按最短弧插值 */
export function samplePath(keys, t) {
  if (t <= keys[0].t) return keys[0].v.slice();
  const last = keys[keys.length - 1];
  if (t >= last.t) return last.v.slice();
  let i = 0;
  while (i < keys.length - 2 && t > keys[i + 1].t) i++;
  const a = keys[i];
  const b = keys[i + 1];
  const k = smooth((t - a.t) / (b.t - a.t));
  return [
    lerp(a.v[0], b.v[0], k),
    lerp(a.v[1], b.v[1], k),
    lerpAngle(a.v[2], b.v[2], k),
  ];
}

/** 固定种子伪随机 */
export function mulberry32(seed) {
  let a = seed >>> 0;
  return function () {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function makeRng(seed) {
  const r = mulberry32(seed);
  return {
    next: r,
    range: (a = 0, b = 1) => a + (b - a) * r(),
    int: (a, b) => Math.floor(a + (b - a + 1) * r()),
    pick: (arr) => arr[Math.floor(r() * arr.length)],
  };
}

/* ---------------- 材质与几何 ---------------- */

const materialCache = new Map();

export function material(color, opts = {}) {
  const key = `${color}|${JSON.stringify(opts)}`;
  if (materialCache.has(key)) return materialCache.get(key);
  const m = new THREE.MeshStandardMaterial({
    color,
    roughness: 0.93,
    metalness: 0,
    flatShading: true,
    ...opts,
  });
  materialCache.set(key, m);
  return m;
}

export function shade(color, amount) {
  const c = new THREE.Color(color);
  if (amount >= 0) c.lerp(new THREE.Color(0xffffff), amount);
  else c.lerp(new THREE.Color(0x000000), -amount);
  return c.getHex();
}

export function mesh(parent, geometry, mat, position = [0, 0, 0], rotation = [0, 0, 0], opts = {}) {
  const m = new THREE.Mesh(geometry, mat);
  m.position.set(...position);
  m.rotation.set(...rotation);
  m.castShadow = opts.cast !== false;
  m.receiveShadow = opts.receive !== false;
  if (opts.scale) m.scale.set(...opts.scale);
  parent.add(m);
  return m;
}

export function box(parent, w, h, d, mat, position = [0, 0, 0], rotation = [0, 0, 0], opts = {}) {
  return mesh(parent, new THREE.BoxGeometry(w, h, d), mat, position, rotation, opts);
}

export function cylinder(parent, rTop, rBottom, h, mat, position = [0, 0, 0], rotation = [0, 0, 0], seg = 7, opts = {}) {
  return mesh(parent, new THREE.CylinderGeometry(rTop, rBottom, h, seg, 1), mat, position, rotation, opts);
}

export function ico(parent, radius, mat, position = [0, 0, 0], scale = [1, 1, 1], detail = 1, opts = {}) {
  return mesh(parent, new THREE.IcosahedronGeometry(radius, detail), mat, position, [0, 0, 0], { ...opts, scale });
}

export function cone(parent, r, h, mat, position = [0, 0, 0], rotation = [0, 0, 0], seg = 6, opts = {}) {
  return mesh(parent, new THREE.ConeGeometry(r, h, seg), mat, position, rotation, opts);
}

export function cylinderBetween(parent, from, to, r1, r2, mat, seg = 6, opts = {}) {
  const a = new THREE.Vector3(...from);
  const b = new THREE.Vector3(...to);
  const dir = new THREE.Vector3().subVectors(b, a);
  const len = dir.length();
  const g = new THREE.CylinderGeometry(r2, r1, len, seg, 1);
  const m = new THREE.Mesh(g, mat);
  m.position.copy(a).add(b).multiplyScalar(0.5);
  m.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize());
  m.castShadow = opts.cast !== false;
  m.receiveShadow = opts.receive !== false;
  parent.add(m);
  return m;
}

export function makeCanvasTexture(w, h, draw) {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const ctx = c.getContext('2d');
  draw(ctx, w, h);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/** 柔和的径向渐变贴图，用于扬尘、接触阴影、光晕 */
export function radialTexture(stops) {
  return makeCanvasTexture(128, 128, (ctx, w, h) => {
    const g = ctx.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, w / 2);
    for (const [p, c] of stops) g.addColorStop(p, c);
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, w, h);
  });
}

export const dustTexture = () => radialTexture([
  [0, 'rgba(232,218,190,0.75)'],
  [0.45, 'rgba(220,204,172,0.34)'],
  [1, 'rgba(210,192,160,0)'],
]);

export const shadowTexture = () => radialTexture([
  [0, 'rgba(20,18,12,0.55)'],
  [0.55, 'rgba(20,18,12,0.25)'],
  [1, 'rgba(20,18,12,0)'],
]);

export const glowTexture = () => radialTexture([
  [0, 'rgba(255,246,214,0.95)'],
  [0.25, 'rgba(255,225,150,0.55)'],
  [0.6, 'rgba(255,200,110,0.12)'],
  [1, 'rgba(255,190,90,0)'],
]);

export function groundBlob(parent, tex, sizeX = 2.4, sizeZ = 1.2, opacity = 0.32) {
  const mat = new THREE.MeshBasicMaterial({
    map: tex,
    transparent: true,
    opacity,
    depthWrite: false,
    color: 0xffffff,
  });
  const m = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), mat);
  m.rotation.x = -Math.PI / 2;
  m.scale.set(sizeX, sizeZ, 1);
  m.position.y = 0.03;
  parent.add(m);
  return m;
}

/** 地面高度：中间土路走廊（|z| < 3）保持严格平坦，远处缓缓起伏 */
export function groundHeight(x, z) {
  const zMask = smooth((Math.abs(z) - 3.2) / 8.0);
  const xMask = smooth((Math.abs(x) - 26.0) / 10.0);
  const undulate =
    Math.sin(x * 0.13 + 0.4) * 0.55 +
    Math.cos(z * 0.19 - 0.7) * 0.42 +
    Math.sin((x + z) * 0.07) * 0.6;
  const rise = Math.max(0, Math.abs(z) - 10) * 0.12 + Math.max(0, Math.abs(x) - 30) * 0.045;
  return undulate * zMask * (0.3 + 0.7 * xMask) + rise * zMask;
}

/** 判定是否在可放置树木的区域 */
export function isClearing(x, z) {
  if (Math.abs(z) < 5.2) return false;
  if (Math.abs(z) < 8 && Math.abs(x) < 24) return false;
  // 摄影机在道路上方活动，清空这段视线走廊，避免前景树木遮挡
  if (z > 4.2 && z < 31 && x > -17 && x < 11) return false;
  return true;
}
