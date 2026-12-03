"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const root = path.join(__dirname, "..");
const load = file => fs.readFileSync(path.join(root, file), "utf8");
const assets = JSON.parse(load("static_dirs/assets/characters/atlas.json"));
const frames = new Set(assets.frames.map(frame => frame.filename));
const source = load("templates/home/main_script.html");
const update = source.slice(source.indexOf("function update("), source.indexOf("// Control button binders"));
const names = ["Isabella Rodriguez", "Maria Lopez", "Klaus Mueller"];
const textures = names.map(name => fs.readFileSync(path.join(
  root, "static_dirs/assets/characters", name.replaceAll(" ", "_") + ".png"
)));
assert.equal(new Set(textures.map(data => data.toString("base64"))).size, 3);

function label() {
  return {
    setText(text) { this.text = text; return this; },
    setVisible(visible) { this.visible = visible; return this; },
    setPosition(x, y) { this.position = [x, y]; },
  };
}

for (const isReplay of [false, true]) {
  const elements = {};
  const context = vm.createContext({
    document: { getElementById: id => elements[id] ||= {} },
    cursors: { left: {}, right: {}, up: {}, down: {} },
    play_button: {}, pause_button: {},
    phase: "execute", step: 0, execute_count: 1, execute_count_max: 1,
    tile_width: 32, movement_speed: 32, isReplay,
    movement_target: {}, personas: {}, pronunciatios: {}, personaLabels: {},
    execute_movement: { persona: {}, meta: { completed_time: "00:00:10" } },
  });
  const scene = vm.runInContext(
    load("static_dirs/js/persona_sprites.js") + "\n" + update
      + "\n({ registerPersonaWalks, personaTextureKey, update });", context,
  );
  const animations = new Map();
  const anims = {
    exists: key => animations.has(key),
    create: animation => animations.set(animation.key, animation.frames),
    generateFrameNames: (texture, { prefix }) => Array.from({ length: 4 }, (_, i) => {
      const frame = prefix + "00" + i;
      assert.ok(frames.has(frame));
      return { texture, frame };
    }),
  };
  names.forEach((name, i) => {
    const key = scene.personaTextureKey(name);
    scene.registerPersonaWalks(anims, key);
    scene.registerPersonaWalks(anims, key);
    context.personas[name] = {
      texture: { key }, body: { x: 32, y: 32 }, displayWidth: 32,
      anims: { play(value) { this.playing = value; }, stop() { this.playing = null; } },
      setFrame(frame) { assert.ok(frames.has(frame)); this.frame = frame; },
    };
    context.personaLabels[name] = label();
    context.pronunciatios[name] = label();
    context.execute_movement.persona[name] = {
      movement: [[2, 1], [1, 0], [1, 2]][i], pronunciatio: "!", description: "walking @ town",
    };
  });

  elements["game-time-content"] = { textContent: "00:00:00" };
  scene.update(0, 16);
  assert.equal(animations.size, 12);
  assert.equal(elements["game-time-content"].textContent, "00:00:00");
  assert.equal(context.step, 0);
  names.forEach((name, i) => {
    const sprite = context.personas[name];
    const direction = ["right", "up", "down"][i];
    assert.equal(sprite.anims.playing, sprite.texture.key + "-" + direction + "-walk");
    assert.deepEqual(context.personaLabels[name].position, [sprite.body.x + 16, sprite.body.y - 4]);
  });

  scene.update(16, 16);
  assert.equal(elements["game-time-content"].textContent, "00:00:10");
  assert.equal(context.step, 1);
  assert.equal(context.phase, isReplay ? "update" : "process");
  names.forEach((name, i) => assert.equal(context.personas[name].frame, ["right", "up", "down"][i]));
}

console.log("Persona sprites, labels, and completed-frame clock checks passed.");
