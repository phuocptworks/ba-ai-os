"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { test } = require("node:test");

// Chạy các quy tắc đồ thị bằng Node, không mở socket hoặc cần WebGL.
function loadUI(options = {}) {
  const frames = new Map();
  const timers = new Map();
  let nextId = 1;
  const element = () => ({
    style: {}, hidden: false, clientWidth: 800, clientHeight: 600,
    appendChild() {}, replaceChildren() {}, setAttribute() {}
  });
  const context = vm.createContext({
    console, Float32Array, performance: { now: () => 100 },
    document: { getElementById: element, createElement: element, hidden: false },
    window: {
      matchMedia: () => ({ matches: Boolean(options.reduced) }),
      requestAnimationFrame: (fn) => { const id = nextId++; frames.set(id, fn); return id; },
      cancelAnimationFrame: (id) => frames.delete(id),
      setTimeout: (fn) => { const id = nextId++; timers.set(id, fn); return id; },
      clearTimeout: (id) => timers.delete(id)
    }
  });
  const source = fs.readFileSync(path.join(__dirname, "../packs/tools/local-memory/ui/app.js"), "utf8");
  assert.ok(source.includes("  bindEvents();\n  init();"));
  vm.runInContext(source.replace("  bindEvents();\n  init();", `
    globalThis.ui = { state, dom, ensure3DMentionBatch, dispose3DMentions,
      update3DMentionPositions, update3DMentionColors, mention3DVisibility,
      start3DParticles, directional3DArrowAccessor, rotation3DFitDistance,
      schedule3DLabelSync, sync3DLabelsNow, stop3DLabelSync, syncAutoRotate3D,
      handleGraphNodeClick, cardCollisionForce, relationCurve };
  `), context);
  return { ...context.ui, timers, frame() {
    const [id, fn] = frames.entries().next().value;
    frames.delete(id);
    fn();
  } };
}

class Attribute {
  constructor(array, size) { this.array = array; this.itemSize = size; }
  setXYZ(index, x, y, z) { this.array.set([x, y, z], index * this.itemSize); }
  setXYZW(index, x, y, z, w) { this.array.set([x, y, z, w], index * this.itemSize); }
}
class Geometry {
  constructor() { this.attributes = {}; }
  setAttribute(key, value) { this.attributes[key] = value; }
  dispose() { this.disposed = true; }
}
class Color {
  clone() { return new Color(); }
  set(css) {
    const values = css.match(/[\d.]+/g).map(Number);
    [this.r, this.g, this.b] = values.map((v) => v / 255);
  }
}
class Material {
  constructor(options) { Object.assign(this, options); this.color = new Color(); this.isLineBasicMaterial = true; }
  dispose() { this.disposed = true; }
}
class Line {
  constructor(geometry, material) { Object.assign(this, { geometry, material, isLine: true }); }
  removeFromParent() { this.removed = true; }
}

test("mention gộp đủ cặp điểm, đổi màu/alpha, theo nút kéo và giải phóng", () => {
  const ui = loadUI();
  const source = { id: "a", x: 1, y: 2, z: 3 };
  const target = { id: "b", x: 4, y: 5, z: 6 };
  const links = Array.from({ length: 401 }, (_, i) => ({ id: String(i), kind: "mention", source, target }));
  const geometry = new Geometry();
  geometry.setAttribute("position", new Attribute(new Float32Array(6), 3));
  const template = new Line(geometry, new Material());
  const scene = { traverse: (fn) => fn(template), add: (object) => { scene.batch = object; } };
  let visible;
  const graph = { scene: () => scene, graphData: () => ({ links }), linkVisibility: (fn) => { visible = fn; } };
  ui.ensure3DMentionBatch(graph);
  assert.equal(scene.batch, undefined);
  ui.state.light3D = true;
  ui.ensure3DMentionBatch(graph);
  const batch = scene.batch;
  assert.equal(batch.isLineSegments, true);
  assert.equal(batch.frustumCulled, false);
  assert.equal(batch.geometry.attributes.position.array.length, links.length * 6);
  assert.deepEqual(Array.from(batch.geometry.attributes.position.array.slice(-6)), [1, 2, 3, 4, 5, 6]);
  assert.equal(visible(links[0]), false);
  assert.equal(visible({ kind: "relation" }), true);
  assert.ok(Math.abs(batch.geometry.attributes.color.array[3] - 0.24) < 1e-6);
  ui.state.highlightLinks.add("0");
  ui.update3DMentionColors();
  assert.ok(Math.abs(batch.geometry.attributes.color.array[3] - 0.8) < 1e-6);
  ui.state.selectedNodeId = "a";
  ui.state.graphNodeById.set("a", source);
  ui.update3DMentionColors();
  assert.ok(Math.abs(batch.geometry.attributes.color.array[11] - 0.12) < 1e-6);
  source.x = -50;
  ui.update3DMentionPositions();
  assert.equal(batch.geometry.attributes.position.array[0], -50);
  ui.dispose3DMentions();
  assert.ok(batch.removed && batch.geometry.disposed && batch.material.disposed);
  assert.equal(ui.state.mention3DBatch, null);
});

test("hạt và ngưỡng mũi tên dùng dữ liệu mới trên cùng instance", () => {
  const ui = loadUI();
  const oldLink = { kind: "relation", source: "a", target: "b" };
  const newLink = { kind: "supersedes", source: "a", target: "c" };
  let data = { links: [oldLink] };
  const emitted = [];
  const graph = { graphData: () => data, emitParticle: (link) => emitted.push(link) };
  ui.state.graphInstance = graph;
  ui.state.graphInstanceMode = "3d";
  ui.start3DParticles(graph);
  for (let i = 0; i < 100; i++) ui.frame();
  assert.ok(emitted.length >= 4 && emitted.length <= 6, "một liên kết chỉ phát thưa");
  assert.equal(emitted[0], oldLink);
  data = { links: [newLink] };
  emitted.length = 0;
  for (let i = 0; i < 40; i++) ui.frame();
  assert.ok(emitted.length > 0 && emitted.every((link) => link === newLink));
  data = { links: [] };
  emitted.length = 0;
  ui.frame();
  assert.equal(emitted.length, 0);
  assert.equal(ui.directional3DArrowAccessor({ links: Array(400).fill(newLink) })(newLink), 4.2);
  assert.equal(ui.directional3DArrowAccessor({ links: Array(401).fill(newLink) })(newLink), 0);
  assert.equal(ui.directional3DArrowAccessor({ links: [newLink] })(newLink), 4.2);
});

test("khung cuối còn cache nhãn vẫn được bố trí đầy đủ sau khi dừng", () => {
  const ui = loadUI();
  const pill = { style: {}, hidden: false };
  ui.state.autoRotate3D = false;
  ui.state.graphInstanceMode = "3d";
  ui.state.graphInstance = {
    graphData: () => ({ nodes: [] }), graph2ScreenCoords: () => ({ x: 0, y: 0 }),
    cameraPosition: () => ({ x: 0, y: 0, z: 100 }), controls: () => ({ target: { x: 0, y: 0, z: 0 } })
  };
  ui.state.label3DPool = [pill];
  ui.state.label3DLayout = [{ pill, node: { id: "old", x: 0, y: 0, z: 0 }, dx: 0, dy: 0 }];
  ui.state.label3DLayoutAt = 80;
  ui.state.label3DLayoutKey = "null::800:600";
  ui.schedule3DLabelSync();
  ui.frame();
  assert.equal(pill.hidden, false);
  assert.equal(ui.timers.size, 1);
  [...ui.timers.values()][0]();
  assert.equal(pill.hidden, true);
  assert.equal(ui.state.label3DLayout.length, 0);
  ui.stop3DLabelSync();
  assert.equal(ui.timers.size, 0);
});

test("vừa khung giữ mọi nút trong khung qua 360 độ và các góc nghiêng", () => {
  const { rotation3DFitDistance } = loadUI();
  const nodes = Array.from({ length: 100 }, (_, i) => ({
    x: 300 * Math.cos(i * 1.71), y: 110 * Math.sin(i * 0.7), z: 180 * Math.sin(i * 1.31)
  }));
  const center = { x: 0, y: 0, z: 0 };
  const halfX = 0.55;
  const halfY = 0.4;
  for (const elevation of [-1.2, -0.4, 0, 0.7, 1.2]) {
    const by = Math.sin(elevation);
    const horizontal = Math.cos(elevation);
    const distance = rotation3DFitDistance(nodes, center, { x: 0, y: by, z: horizontal }, halfX, halfY);
    for (let degrees = 0; degrees < 360; degrees++) {
      const angle = degrees * Math.PI / 180;
      for (const node of nodes) {
        const radial = node.x * Math.sin(angle) + node.z * Math.cos(angle);
        const depth = distance - radial * horizontal - node.y * by;
        const x = node.x * Math.cos(angle) - node.z * Math.sin(angle);
        const y = node.y * horizontal - radial * by;
        assert.ok(depth > 0 && (Math.abs(x) + 8) / depth <= halfX + 1e-10);
        assert.ok((Math.abs(y) + 8) / depth <= halfY + 1e-10);
      }
    }
  }
  const flat = [{ x: 300, y: 0, z: 0 }];
  assert.ok(rotation3DFitDistance(flat, center, { x: 0, y: 0, z: 1 }, halfX, halfY) < 0.75 * (308 + 308 / halfY));
});

test("3D luôn xoay, kể cả sau khi bấm nút; chỉ đứng yên khi hệ thống giảm chuyển động", () => {
  for (const reduced of [false, true]) {
    const ui = loadUI({ reduced });
    const controls = {};
    ui.state.graphInstance = { controls: () => controls };
    ui.state.graphInstanceMode = "3d";
    ui.syncAutoRotate3D();
    assert.equal(controls.autoRotate, !reduced);
    ui.handleGraphNodeClick({ type: "none" });
    ui.syncAutoRotate3D();
    assert.equal(controls.autoRotate, !reduced);
  }
});

test("thẻ 2D không chồng nhau sau khi mô phỏng nguội", () => {
  const ui = loadUI();
  const nodes = Array.from({ length: 120 }, (_, i) => ({
    type: i % 3 ? "entity" : "fact", x: Math.cos(i) * 60, y: Math.sin(i * 1.7) * 60,
    w: i % 3 ? 60 + (i % 7) * 20 : 11, h: i % 3 ? 26 + (i % 2) * 14 : 11
  }));
  const force = ui.cardCollisionForce();
  force.initialize(nodes);
  for (let i = 0; i < 60; i++) force(Math.pow(1 - 0.085, i));
  force.settle(5000);
  for (let i = 0; i < nodes.length; i++) {
    for (let j = i + 1; j < nodes.length; j++) {
      const [a, b] = [nodes[i], nodes[j]];
      assert.ok(Math.abs(a.x - b.x) >= (a.w + b.w) / 2 || Math.abs(a.y - b.y) >= (a.h + b.h) / 2, i + "-" + j);
    }
  }
});

test("đường quan hệ 2D bắt đầu và kết thúc ở mép thẻ", () => {
  const { relationCurve } = loadUI();
  const source = { x: 0, y: 0, w: 100, h: 30 };
  const down = relationCurve({ source, target: { x: 40, y: 200, w: 80, h: 40 } });
  assert.deepEqual([down[0], down[1], down[6], down[7]], [0, 15, 40, 180]);
  const side = relationCurve({ source, target: { x: 300, y: 5, w: 80, h: 40 } });
  assert.deepEqual([side[0], side[1], side[6], side[7]], [50, 0, 260, 5]);
  assert.ok(relationCurve({ source, target: source }).every(Number.isFinite));
});
