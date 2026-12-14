import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import type { Telemetry } from '../types/ui';
import type { TelemetryFeed } from '../components/SimulatorPanel';

/** World coordinates are meters, +X forward, +Y left, +Z up. No device commands. */
export function createRobotScene(host: HTMLElement, feed: TelemetryFeed) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color('#151c22');
  const camera = new THREE.PerspectiveCamera(48, 1, .01, 100);
  camera.up.set(0, 0, 1);
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'low-power' });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
  host.appendChild(renderer.domElement);
  renderer.domElement.setAttribute('aria-label', 'SIM 三维麦克纳姆机器人场景');
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.maxPolarAngle = Math.PI * .49;
  controls.minDistance = .7;
  controls.maxDistance = 18;
  // Camera home is a physical camera+OrbitControls reset, not a backend reset.
  const reset = () => {
    if (disposed) throw new Error('3D 渲染器已释放，无法重置视角。');
    // OrbitControls.reset() clears any orbit/pan/zoom state left by mouse gestures.
    controls.reset();
    camera.up.set(0, 0, 1);
    camera.position.set(3, -4, 3.6);
    camera.zoom = 1;
    camera.updateProjectionMatrix();
    controls.target.set(0, 0, .1);
    controls.update();
    // Do not rely solely on a later animation frame. Repaint the current view now.
    if (host.clientWidth > 0 && host.clientHeight > 0) renderer.render(scene, camera);
    schedule();
    return { position: camera.position.toArray(), target: controls.target.toArray() };
  };
  scene.add(new THREE.HemisphereLight(0xc1d9e4, 0x28343e, 2.4));
  const light = new THREE.DirectionalLight(0xffffff, 2.5);
  light.position.set(2, -3, 7);
  scene.add(light);
  const grid = new THREE.GridHelper(8, 16, 0x476272, 0x293943);
  grid.rotation.x = Math.PI / 2;
  scene.add(grid, new THREE.AxesHelper(.8));

  const material = (color: number) => new THREE.MeshStandardMaterial({ color, roughness: .72, metalness: .2 });
  const hull = material(0x3b6977), dark = material(0x20272e), armMaterial = material(0xb39564);
  const box = (parent: THREE.Object3D, size: number[], position: number[], mat: THREE.Material) => {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(...size as [number, number, number]), mat);
    mesh.position.set(...position as [number, number, number]); parent.add(mesh); return mesh;
  };
  const robot = new THREE.Group(); scene.add(robot);
  box(robot, [.45, .32, .12], [0, 0, .18], hull);
  box(robot, [.22, .25, .04], [.08, 0, .26], dark);
  const wheels: THREE.Group[] = [];
  for (const x of [-.16, .16]) for (const y of [-.2, .2]) {
    const wheel = new THREE.Group(); wheel.position.set(x, y, .1); robot.add(wheel); wheels.push(wheel);
    wheel.add(new THREE.Mesh(new THREE.CylinderGeometry(.09, .09, .07, 16), dark));
    for (let i = 0; i < 8; i++) {
      const roller = new THREE.Mesh(new THREE.CylinderGeometry(.017, .017, .085, 6), hull);
      const a = i * Math.PI / 4;
      roller.position.set(.085 * Math.cos(a), 0, .085 * Math.sin(a));
      roller.rotation.z = (x * y > 0 ? 1 : -1) * Math.PI / 4;
      wheel.add(roller);
    }
  }
  const base = new THREE.Group(); base.position.set(-.09, 0, .25); robot.add(base);
  box(base, [.1, .1, .08], [0, 0, .04], armMaterial);
  const shoulder = new THREE.Group(); shoulder.position.z = .08; base.add(shoulder);
  box(shoulder, [.045, .045, .25], [0, 0, .125], armMaterial);
  const elbow = new THREE.Group(); elbow.position.z = .25; shoulder.add(elbow);
  box(elbow, [.035, .035, .21], [0, 0, .105], armMaterial);
  for (const y of [-.04, .04]) box(elbow, [.08, .018, .025], [.025, y, .21], dark);
  const leds = [0xe2925b, 0x72b69a, 0x65a9bf].map((color, i) => {
    const mat = new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 0 });
    const led = new THREE.Mesh(new THREE.SphereGeometry(.025, 12, 8), mat);
    led.position.set(.19, (i - 1) * .075, .26); robot.add(led); return mat;
  });
  const obstacles = new THREE.Group(); scene.add(obstacles);
  const obstacleMaterial = material(0x4d555e);
  let obstacleKey = '';
  const line = (count: number, color: number, points = false) => {
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(count * 3), 3));
    geometry.setDrawRange(0, 0);
    const object = points
      ? new THREE.Points(geometry, new THREE.PointsMaterial({ color, size: .035 }))
      : new THREE.Line(geometry, new THREE.LineBasicMaterial({ color }));
    object.frustumCulled = false; scene.add(object); return object;
  };
  const trail = line(500, 0x558899), path = line(500, 0xbba16f), scan = line(36, 0x71b6a2, true);
  const tof = [line(2, 0x7baebb), line(2, 0x7baebb), line(2, 0x7baebb)];
  const updateLine = (object: typeof trail, points: {x: number; y: number}[], z: number) => {
    const attr = object.geometry.getAttribute('position') as THREE.BufferAttribute;
    const clipped = points.slice(-attr.count);
    clipped.forEach((p, i) => attr.setXYZ(i, p.x, p.y, z));
    attr.needsUpdate = true; object.geometry.setDrawRange(0, clipped.length);
  };
  let previous: Telemetry | null = null;
  let lastResetEpoch: number | null = null;
  let frame = 0, disposed = false;
  function schedule() {
    if (disposed || frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      if (!disposed && host.clientWidth && host.clientHeight && !document.hidden) renderer.render(scene, camera);
    });
  }
  // The backend reset reinitializes pose and actuator state, but Three.js keeps
  // transient rotations/history in this closure. Reset both, not only the camera.
  const resetSimulation = () => {
    previous = null;
    robot.position.set(0, 0, 0);
    robot.rotation.set(0, 0, 0);
    wheels.forEach(wheel => wheel.rotation.set(0, 0, 0));
    base.rotation.set(0, 0, 0);
    shoulder.rotation.set(0, 0, 0);
    elbow.rotation.set(0, 0, 0);
    leds.forEach(mat => { mat.emissiveIntensity = 0; });
    [trail, path, scan, ...tof].forEach(object => object.geometry.setDrawRange(0, 0));
    reset();
    schedule();
  };
  const update = () => {
    const data = feed.getSnapshot();
    if (!data || data.source !== 'simulation') return;
    if (lastResetEpoch !== null && data.reset_epoch !== undefined && data.reset_epoch !== lastResetEpoch) {
      // Handle resets initiated outside this scene (e.g. new project).
      resetSimulation();
    }
    if (typeof data.reset_epoch === 'number') lastResetEpoch = data.reset_epoch;
    robot.position.set(data.x, data.y, 0); robot.rotation.z = THREE.MathUtils.degToRad(data.yaw);
    if (previous) {
      const distance = Math.hypot(data.x - previous.x, data.y - previous.y);
      wheels.forEach((wheel, i) => { wheel.rotation.y += distance / .09 + (data.yaw - previous!.yaw) * .01 * (i % 2 ? 1 : -1); });
    }
    previous = data;
    base.rotation.z = THREE.MathUtils.degToRad((data.joints[0] ?? 90) - 90);
    shoulder.rotation.y = THREE.MathUtils.degToRad((data.joints[1] ?? 90) - 90);
    elbow.rotation.y = THREE.MathUtils.degToRad((data.joints[2] ?? 90) - 90);
    leds.forEach((mat, i) => { mat.emissiveIntensity = (data.leds?.[i + 1] ?? 0) / 100 * 3; });
    const nextKey = JSON.stringify(data.obstacles);
    if (nextKey !== obstacleKey) {
      obstacles.children.slice().forEach(child => { (child as THREE.Mesh).geometry.dispose(); obstacles.remove(child); });
      data.obstacles.forEach(o => box(obstacles, [o.width, o.height, .5], [o.x, o.y, .25], obstacleMaterial));
      obstacleKey = nextKey;
    }
    updateLine(trail, data.trail, .015); updateLine(path, data.path, .025);
    updateLine(scan, data.lidar_scan ?? [], .12);
    [data.front_distance, data.left_distance, data.right_distance].forEach((d, i) => {
      const a = THREE.MathUtils.degToRad(data.yaw + [0, 90, -90][i]);
      updateLine(tof[i], typeof d === 'number' ? [data, { x: data.x + Math.cos(a) * (d + .16), y: data.y + Math.sin(a) * (d + .16) }] : [], .17);
    });
    schedule();
  };
  const resize = new ResizeObserver(() => {
    const width = Math.max(1, host.clientWidth), height = Math.max(1, host.clientHeight);
    renderer.setSize(width, height); camera.aspect = width / height; camera.updateProjectionMatrix(); schedule();
  });
  resize.observe(host); controls.addEventListener('change', schedule);
  document.addEventListener('visibilitychange', schedule);
  const unsubscribe = feed.subscribe(update);
  reset(); controls.saveState(); update();
  return { reset, resetSimulation, dispose() {
    disposed = true; cancelAnimationFrame(frame); unsubscribe(); resize.disconnect(); controls.dispose();
    document.removeEventListener('visibilitychange', schedule);
    const geometries = new Set<THREE.BufferGeometry>(), materials = new Set<THREE.Material>();
    scene.traverse(object => {
      const mesh = object as THREE.Mesh;
      if (mesh.geometry) geometries.add(mesh.geometry);
      if (mesh.material) (Array.isArray(mesh.material) ? mesh.material : [mesh.material]).forEach(m => materials.add(m));
    });
    geometries.forEach(g => g.dispose()); materials.forEach(m => m.dispose());
    renderer.dispose(); renderer.forceContextLoss(); renderer.domElement.remove();
  } };
}
