/* 서울 25개 구 3D 도시 — 구마다 신축·구축·초구축 단지 수를 쌓은 기둥, 15억 이하 신규 진입은 빨간 신호등.
   three.js r128 (UMD). WebGL이 없으면 평면 지도로 자동 전환. */
{
const SB = window.SB, $ = id => document.getElementById(id);
const POS = {은평구:[2,0],강북구:[4,0],도봉구:[5,0],노원구:[6,0],서대문구:[2,1],종로구:[3,1],성북구:[4,1],동대문구:[5,1],중랑구:[6,1],
  강서구:[0,2],마포구:[1,2],용산구:[2,2],중구:[3,2],성동구:[4,2],광진구:[5,2],강동구:[6,2],
  양천구:[0,3],영등포구:[1,3],동작구:[2,3],서초구:[3,3],강남구:[4,3],송파구:[5,3],구로구:[0,4],금천구:[1,4],관악구:[2,4]};
const CATS = ['신축','구축','초구축'], STEP = 1.2, RIVER = 0.75, MAXH = 3.6;
const wx = c => c * STEP - 3 * STEP, wz = r => r * STEP - 2 * STEP + (r >= 3 ? RIVER : 0);
const RM = matchMedia('(prefers-reduced-motion: reduce)').matches;

function fallback() {
  $('scene3d').hidden = true; $('flat').hidden = false; $('viewtabs').hidden = true;
}
function webgl() {
  try { const c = document.createElement('canvas'); return !!(window.WebGLRenderingContext && (c.getContext('webgl') || c.getContext('experimental-webgl'))); }
  catch (e) { return false; }
}
if (!window.THREE || !THREE.OrbitControls || !webgl()) { fallback(); }
else {
  const box = $('scene3d'), tip = $('tip3'), lblBox = $('labels');
  const probe = document.createElement('i'); probe.style.display = 'none'; box.appendChild(probe);
  const css = v => { probe.style.color = `var(${v})`; return getComputedStyle(probe).color; };   // light-dark()까지 실제 rgb로 풀어줌
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  box.prepend(renderer.domElement);

  const scene = new THREE.Scene();
  const cam = new THREE.PerspectiveCamera(32, 1, 0.1, 200);
  cam.position.set(2.5, 10.5, 12.5);
  const ctl = new THREE.OrbitControls(cam, renderer.domElement);
  ctl.target.set(0, 0.6, 0.4); ctl.enableDamping = true; ctl.enablePan = false;
  ctl.minDistance = 8; ctl.maxDistance = 26; ctl.maxPolarAngle = 1.22; ctl.minPolarAngle = 0.35;
  ctl.autoRotate = !RM; ctl.autoRotateSpeed = 0.45;
  ctl.addEventListener('start', () => { ctl.autoRotate = false; });

  scene.add(new THREE.HemisphereLight(0xffffff, 0x8a8a8a, 0.75));
  const sun = new THREE.DirectionalLight(0xffffff, 0.75);
  sun.position.set(-6, 12, 7); sun.castShadow = true;
  sun.shadow.mapSize.set(1024, 1024); sun.shadow.bias = -0.002;
  Object.assign(sun.shadow.camera, { left: -8, right: 8, top: 8, bottom: -8, near: 1, far: 40 });
  scene.add(sun);

  const ground = new THREE.Mesh(new THREE.PlaneGeometry(60, 60), new THREE.ShadowMaterial({ opacity: 0.12 }));
  ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; scene.add(ground);

  // 한강: 2행과 3행 사이를 흐르는 리본
  const rz = (wz(2) + wz(3)) / 2, pts = [];
  for (let i = 0; i <= 60; i++) { const x = -5.2 + i * 10.4 / 60; pts.push([x, rz + Math.sin(i / 60 * Math.PI * 2.2) * 0.22 - (x > 2.5 ? (x - 2.5) * 0.12 : 0)]); }
  const rv = [], ri = [];
  pts.forEach(([x, z], i) => { rv.push(x, 0.002, z - 0.3, x, 0.002, z + 0.3); if (i) { const k = i * 2; ri.push(k - 2, k, k - 1, k - 1, k, k + 1); } });
  const rg = new THREE.BufferGeometry(); rg.setAttribute('position', new THREE.Float32BufferAttribute(rv, 3)); rg.setIndex(ri); rg.computeVertexNormals();
  const riverMat = new THREE.MeshLambertMaterial({ side: THREE.DoubleSide });
  scene.add(new THREE.Mesh(rg, riverMat));

  const unit = new THREE.BoxGeometry(1, 1, 1); unit.translate(0, 0.5, 0);
  const mats = { base: new THREE.MeshLambertMaterial(), sel: new THREE.MeshLambertMaterial({ color: 0xe4002b }) };
  CATS.forEach(c => mats[c] = new THREE.MeshLambertMaterial());
  const redMat = new THREE.MeshBasicMaterial({ color: 0xe4002b });
  const ringMat = new THREE.MeshBasicMaterial({ color: 0xe4002b, transparent: true, opacity: 0.6, side: THREE.DoubleSide });
  function paint() {
    const ink = css('--ink') || 'rgb(17,17,17)', soft = css('--soft') || 'rgb(236,236,236)';
    const dark = new THREE.Color(ink).getHSL({}).l > 0.5;
    mats.base.color.set(soft); mats['신축'].color.set(ink); mats['구축'].color.set('#8a8a8a'); mats['초구축'].color.set('#c08a1e');
    riverMat.color.set(dark ? '#1d3a52' : '#a9cde6');
  }
  paint();
  matchMedia('(prefers-color-scheme: dark)').addEventListener?.('change', paint);
  new MutationObserver(paint).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });

  const G = {}, pickables = [];
  for (const [g, [c, r]] of Object.entries(POS)) {
    const grp = new THREE.Group(); grp.position.set(wx(c), 0, wz(r)); scene.add(grp);
    const base = new THREE.Mesh(unit, mats.base); base.scale.set(1.02, 0.08, 1.02); base.receiveShadow = true; base.userData.g = g; grp.add(base); pickables.push(base);
    const segs = CATS.map(k => { const m = new THREE.Mesh(unit, mats[k]); m.scale.set(0.56, 0.0001, 0.56); m.castShadow = true; m.userData.g = g; grp.add(m); pickables.push(m); return m; });
    const beacon = new THREE.Group();
    const dot = new THREE.Mesh(new THREE.SphereGeometry(0.11, 16, 12), redMat);
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.16, 0.2, 32), ringMat.clone()); ring.rotation.x = -Math.PI / 2;
    beacon.add(dot, ring); beacon.visible = false; grp.add(beacon);
    const lbl = document.createElement('div'); lbl.className = 'lbl'; lblBox.appendChild(lbl);
    G[g] = { grp, base, segs, beacon, ring, lbl, cur: [0, 0, 0], to: [0, 0, 0], info: null };
  }

  let t0 = performance.now();
  function update() {
    const S = window.SB, D = S.D; if (!D) return;
    const rows = (D.rows || []).filter(r => S.cat === '전체' || r.cat === S.cat);
    const by = {}; for (const r of rows) (by[r.gu] ??= []).push(r);
    const max = Math.max(1, ...Object.values(by).map(a => a.length));
    for (const [g, o] of Object.entries(G)) {
      const a = by[g] || [], n = CATS.map(k => a.filter(r => r.cat === k).length);
      o.to = n.map(v => v / max * MAXH);
      const e = a.filter(r => r.entry).length, m = a.length ? S.med(a.map(r => r.price)) : null;
      o.info = { n: a.length, parts: n, e, m };
      o.base.material = S.gu === g ? mats.sel : mats.base;
      o.beacon.visible = e > 0;
      o.lbl.className = 'lbl' + (S.gu === g ? ' on' : (S.gu ? ' dim' : ''));
      o.lbl.innerHTML = `${S.esc(g.replace(/구$/, ''))}<b>${a.length ? S.esc(S.eok(m)) : '–'}</b>`;
      o.key = e > 0 || S.gu === g;
    }
    t0 = performance.now();
  }

  function resize() {
    const w = box.clientWidth, h = box.clientHeight; if (!w || !h) return;
    renderer.setSize(w, h, false); cam.aspect = w / h;
    cam.fov = w < 520 ? 40 : 32; cam.updateProjectionMatrix(); box.classList.toggle('narrow', w < 600);
  }
  const ro = new ResizeObserver(resize); ro.observe(box);

  const ray = new THREE.Raycaster(), mouse = new THREE.Vector2(); let hover = null, down = null;
  function hit(e) {
    const b = renderer.domElement.getBoundingClientRect();
    mouse.set((e.clientX - b.left) / b.width * 2 - 1, -(e.clientY - b.top) / b.height * 2 + 1);
    ray.setFromCamera(mouse, cam); const h = ray.intersectObjects(pickables)[0];
    return h ? h.object.userData.g : null;
  }
  renderer.domElement.addEventListener('pointermove', e => {
    hover = hit(e); const o = hover && G[hover];
    renderer.domElement.style.cursor = hover ? 'pointer' : 'grab';
    if (!o || !o.info) { tip.style.display = 'none'; return; }
    const i = o.info, b = box.getBoundingClientRect();
    tip.innerHTML = `<b>${SB.esc(hover)}</b> · 단지·평형 ${i.n}<br>신축 ${i.parts[0]} · 구축 ${i.parts[1]} · 초구축 ${i.parts[2]}<br>중위 ${SB.esc(SB.eok(i.m))}${i.e ? ` · <span style="color:#ff6b84">15억↓ 진입 ${i.e}</span>` : ''}`;
    tip.style.display = 'block';
    tip.style.left = Math.min(e.clientX - b.left + 12, b.width - tip.offsetWidth - 4) + 'px';
    tip.style.top = Math.max(4, e.clientY - b.top - tip.offsetHeight - 10) + 'px';
  });
  renderer.domElement.addEventListener('pointerleave', () => { hover = null; tip.style.display = 'none'; });
  renderer.domElement.addEventListener('pointerdown', e => { down = [e.clientX, e.clientY]; });
  renderer.domElement.addEventListener('pointerup', e => {
    if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 6) { const g = hit(e); if (g) SB.pick(g); }
    down = null;
  });

  const v = new THREE.Vector3();
  function frame(t) {
    let i = 0;
    for (const o of Object.values(G)) {
      const delay = RM ? 0 : i++ * 18, kk = Math.max(0, Math.min(1, (t - t0 - delay) / 1100)), e = 1 - Math.pow(1 - kk, 3);
      let y = 0.08;
      o.segs.forEach((m, j) => {
        o.cur[j] += (o.to[j] - o.cur[j]) * (kk >= 1 ? 1 : e * 0.25 + 0.02);
        const h = Math.max(0.0001, o.cur[j]); m.visible = h > 0.004; m.scale.y = h; m.position.y = y; y += o.cur[j];
      });
      const top = y;
      o.beacon.position.y = top + 0.32 + (RM ? 0 : Math.sin(t / 380 + i) * 0.06);
      if (!RM) { const p = (t / 1300 + i * 0.1) % 1; o.ring.scale.setScalar(1 + p * 1.6); o.ring.material.opacity = 0.65 * (1 - p); }
      const hov = hover === o.grp.children[0].userData.g;
      o.grp.scale.setScalar(hov ? 1.05 : 1);
      v.set(0, top + (o.beacon.visible ? 0.55 : 0.2), 0).applyMatrix4(o.grp.matrixWorld).project(cam);
      const show = v.z < 1;
      o.lbl.style.display = show ? '' : 'none';
      if (show) o.lbl.style.transform = `translate(${(v.x + 1) / 2 * box.clientWidth}px,${(1 - v.y) / 2 * box.clientHeight}px) translate(-50%,-100%)`;
    }
    ctl.update(); renderer.render(scene, cam);
    requestAnimationFrame(frame);
  }
  window.SB3 = { update, resize };
  resize(); update(); requestAnimationFrame(frame);
  try { if (localStorage.getItem('seoulaptv') === 'flat') document.querySelector('#viewtabs [data-v=flat]').click(); } catch (e) {}
}
}
