// C6 Blender export uses millimetres, +X for feed and +Z up. Only measured
// samples may move the material, carriage, blade or synchronization indicator.
import * as THREE from 'three';
import { CutHistory } from './shear-state.mjs';

const scale = 3;
const x0 = -452, x1 = 662;

// A local reflection studio gives the brushed and polished parts differently
// sized highlights. It is baked once, independently of the feedback clock.
function studio(renderer, scene) {
  const room = new THREE.Scene();
  room.background = new THREE.Color().setRGB(.47, .49, .52);
  const panelGeometry = new THREE.PlaneGeometry(1, 1);
  function panel(x, y, z, width, height, r, g, b) {
    const panel = new THREE.Mesh(panelGeometry, new THREE.MeshBasicMaterial({
      color: new THREE.Color().setRGB(r, g, b), side: THREE.DoubleSide,
    }));
    panel.position.set(x, y, z);
    panel.scale.set(width, height, 1);
    panel.lookAt(0, 0, 0);
    room.add(panel);
  }
  panel(0, 0, -5, 14, 14, .18, .20, .22);    // floor
  panel(-2, -4, 5, 7.2, 3.8, 3.1, 2.98, 2.8);
  panel(1, 4, 4, 9, 1.7, 3.0, 3.15, 3.4);
  panel(5, -1, 1.2, 2, 5, 1.8, 1.86, 1.93);
  panel(-5, .5, 1.5, 1.1, 5.6, 2.35, 2.42, 2.5);
  panel(-3, -3.6, -.1, .8, 5, .08, .09, .1);
  const filter = new THREE.PMREMGenerator(renderer);
  scene.environment = filter.fromScene(room, .035, .1, 30, {size: 128}).texture;
  scene.environmentIntensity = .93;
  filter.dispose();
  panelGeometry.dispose();
  room.children.forEach(p => p.material.dispose());

  const key = new THREE.DirectionalLight(0xfff8ef, 1.7);
  key.position.set(-270, -525, 1010);
  key.target.position.set(105, 0, 140);
  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);
  const camera = key.shadow.camera;
  Object.assign(camera, {left: -700, right: 700, top: 560, bottom: -560, near: 50, far: 2200});
  camera.up.set(0, 0, 1);
  camera.updateProjectionMatrix();
  key.shadow.bias = -.00014;
  key.shadow.normalBias = .5;
  const rim = new THREE.DirectionalLight(0xe5efff, .87);
  rim.position.set(600, 280, 460);
  scene.add(key, key.target, rim);
}

function floor(scene) {
  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(1700, 950),
    new THREE.ShadowMaterial({color: 0x354353, opacity: .14, depthWrite: false}));
  shadow.position.set(110, 0, -.5);
  shadow.receiveShadow = true;
  scene.add(shadow);

  // Tight contact under the twelve levelling pads and a broad diffuse shadow
  // under the fixed bed. Both share one static texture.
  const canvas = document.createElement('canvas');
  canvas.width = 1400;
  canvas.height = 560;
  const ctx = canvas.getContext('2d');
  function shade(x, y, rx, ry, alpha) {
    ctx.save();
    ctx.translate(595 + x, 280 - y);
    ctx.scale(rx, ry);
    const blur = ctx.createRadialGradient(0, 0, 0, 0, 0, 1);
    blur.addColorStop(0, 'rgba(32,44,56,' + alpha + ')');
    blur.addColorStop(.54, 'rgba(32,44,56,' + alpha * .65 + ')');
    blur.addColorStop(1, 'rgba(32,44,56,0)');
    ctx.fillStyle = blur;
    ctx.fillRect(-1, -1, 2, 2);
    ctx.restore();
  }
  shade(105, 0, 675, 202, .21);
  for (const x of [-412, -179, -75, 345, 456, 616]) {
    for (const y of [-78, 78]) {
      shade(x, y, 48, 44, .22);
      shade(x, y, 24, 24, .57);
    }
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  const contact = new THREE.Mesh(new THREE.PlaneGeometry(canvas.width, canvas.height),
    new THREE.MeshBasicMaterial({map: tex, transparent: true, depthWrite: false, toneMapped: false}));
  contact.position.set(105, 0, -.25);
  scene.add(contact);
}

function materialTrack(scene, finishes) {
  const stock = finishes.get('strip') ?? new THREE.MeshStandardMaterial({
    color: 0xc5ae85, roughness: .31, metalness: .63,
  });
  const ink = finishes.get('ink') ?? new THREE.MeshStandardMaterial({
    color: 0x686157, roughness: .45, metalness: .28,
  });
  const edge = new THREE.MeshStandardMaterial({color: 0x514738, roughness: .54, metalness: .32});
  const cube = new THREE.BoxGeometry(1, 1, 1);
  function bars(n, mat, dx, dy, dz, y, z) {
    return Array.from({length: n}, () => {
      const mesh = new THREE.Mesh(cube, mat);
      mesh.scale.set(dx, dy, dz);
      mesh.position.set(0, y, z);
      mesh.receiveShadow = true;
      mesh.castShadow = mat === stock;
      scene.add(mesh);
      return mesh;
    });
  }
  const pieces = bars(9, stock, 1, 84, 4, 0, 156);
  const seams = bars(8, edge, 1.7, 84, 3.9, 0, 156);
  const marks = bars(11, ink, 3, 10, .16, -34, 158.08);
  // The rightmost edge is the visible end of the material window.
  bars(1, edge, .45, 84, 4, 0, 156)[0].position.x = x1 - .225;
  return function track(feed, cuts) {
    for (let i = 0; i < pieces.length; ++i) {
      const l = i ? cuts[i - 1] + 1.15 : x0;
      const r = i < cuts.length ? cuts[i] - 1.15 : x1 - .45;
      pieces[i].visible = i <= cuts.length && r > l;
      if (pieces[i].visible) {
        pieces[i].scale.x = r - l;
        pieces[i].position.x = (l + r) * .5;
      }
      if (i < seams.length) {
        seams[i].visible = i < cuts.length;
        if (seams[i].visible) seams[i].position.x = cuts[i];
      }
    }
    // Same spacing and phase as the Blender assembly at FeedActual = 0.
    const offset = ((feed % 40) + 40) % 40 * scale;
    marks.forEach((mark, i) => {
      const x = -406 + (i - 1) * 120 + offset;
      mark.position.x = x;
      mark.visible = x > x0 + 1.5 && x < x1 - 2 && !cuts.some(c => Math.abs(c - x) < 3);
    });
    return offset;
  };
}

export async function createFlyingShear(element, machine) {
  const {width, height} = element.getBoundingClientRect();
  const renderer = new THREE.WebGLRenderer({antialias: true});
  renderer.setSize(width, height);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.toneMappingExposure = 1;
  const canvas = renderer.domElement;
  element.prepend(canvas);
  const scene = new THREE.Scene();
  scene.background = new THREE.Color('#f0f2f4');
  studio(renderer, scene);
  floor(scene);

  const response = await fetch('machine.bin');
  if (!response.ok) throw Error('Missing machine mesh data');
  const buffer = await response.arrayBuffer();
  const finishes = new Map(Object.entries(machine.materials).map(([key, data]) =>
    [key, new THREE.MeshStandardMaterial(data)]));
  const lamp = new THREE.MeshStandardMaterial({roughness: .32, metalness: .09});
  const cart = new THREE.Group(), knife = new THREE.Group();
  cart.add(knife);
  scene.add(cart);
  const parents = {bed: scene, cart, knife, lens: cart};
  for (const {group, material, offset, length} of machine.meshes) {
    const geom = new THREE.BufferGeometry();
    geom.setAttribute('position', new THREE.BufferAttribute(new Float32Array(buffer, offset, length), 3));
    geom.setAttribute('normal', new THREE.BufferAttribute(new Float32Array(buffer, offset + 4 * length, length), 3));
    const mesh = new THREE.Mesh(geom, group === 'lens' ? lamp : finishes.get(material));
    mesh.castShadow = mesh.receiveShadow = true;
    parents[group].add(mesh);
  }
  const track = materialTrack(scene, finishes);
  const history = new CutHistory();
  const camera = new THREE.OrthographicCamera(-540, 540, 350, -350, 1, 4400);
  function view(top = false) {
    const aspect = width / height;
    const halfHeight = top ? Math.max(220, 590 / aspect) : Math.max(334, 520 / aspect);
    Object.assign(camera, {left: -halfHeight * aspect, right: halfHeight * aspect,
      top: halfHeight, bottom: -halfHeight});
    if (top) {
      camera.position.set(105, 0, 2100);
      camera.up.set(0, 1, 0);
    } else {
      const phi = THREE.MathUtils.degToRad(40), el = THREE.MathUtils.degToRad(30);
      const radius = 1900 * Math.cos(el);
      camera.position.set(105 + radius * Math.sin(phi), -radius * Math.cos(phi), 108 + 1900 * Math.sin(el));
      camera.up.set(0, 0, 1);
    }
    camera.lookAt(105, 0, 108);
    camera.updateProjectionMatrix();
  }

  function update(frame) {
    const s = frame.state;
    history.accept(frame);
    cart.position.x = s.CarriageActual * scale;
    knife.position.z = -s.KnifeActual * scale;
    lamp.color.set(s.Synchronized ? 0x12bf9c : 0x739195);
    lamp.emissive.set(s.Synchronized ? 0x00b38f : 0x000000);
    const cuts = history.worldBoundaries(s.FeedActual).map(x => x * scale)
      .filter(x => x > x0 && x < x1).sort((a, b) => a - b);
    const offset = track(s.FeedActual, cuts);
    Object.assign(canvas.dataset, {
      feed: String(s.FeedActual), carriage: String(s.CarriageActual), knife: String(s.KnifeActual),
      carriageWorld: String(cart.position.x), knifeWorld: String(knife.position.z),
      materialOffsetWorld: String(offset), sequence: String(frame.sequence), session: frame.session,
      cutCount: String(s.CutCount), cutBoundaries: JSON.stringify(cuts.map(x => x / scale)),
    });
  }
  function draw() {
    if (renderer.getContext().isContextLost()) throw Error('WebGL context lost');
    renderer.render(scene, camera);
  }
  view();
  return {update, view, draw};
}
