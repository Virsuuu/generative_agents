"use strict";

const personaWalkDirections = ["left", "right", "up", "down"];

function personaTextureKey(name) {
  return "persona-" + name;
}

function registerPersonaWalks(anims, texture) {
  for (const direction of personaWalkDirections) {
    const key = texture + "-" + direction + "-walk";
    if (!anims.exists(key)) {
      anims.create({
        key,
        frames: anims.generateFrameNames(texture, {
          prefix: direction + "-walk.", start: 0, end: 3, zeroPad: 3,
        }),
        frameRate: 4,
        repeat: -1,
      });
    }
  }
}

function posePersona(sprite, direction) {
  if (direction) {
    sprite.lastDirection = direction;
    sprite.anims.play(sprite.texture.key + "-" + direction + "-walk", true);
  } else {
    sprite.anims.stop();
    sprite.setFrame(sprite.lastDirection || "down");
  }
}

function positionPersonaLabels(sprite, name, bubble) {
  const x = sprite.body.x + sprite.displayWidth / 2;
  name.setPosition(x, sprite.body.y - 4);
  bubble.setPosition(x, sprite.body.y - 23);
}
