'use strict';

const assert = require('node:assert/strict');
const {webcrypto} = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const {test} = require('node:test');
const vm = require('node:vm');
const {videoGauge} = require('../pvpoke_battle_video_mp4.js');

const width = 360;
const height = 800;
const leftCenter = 111;
const rightCenter = 248;
const buttonY = 716;
const empty = [60, 75, 90, 255];
const halfTone = [84, 99, 114, 255];
const filled = [108, 123, 138, 255];
const secondHalfTone = [132, 147, 162, 255];
const secondFill = [156, 171, 186, 255];

function portrait() {
  const pixels = new Uint8ClampedArray(width * height * 4);
  for (let i = 0; i < pixels.length; i += 4) pixels.set([34, 47, 60, 255], i);
  return pixels;
}

function disk(pixels, cx, paint, radius = 28) {
  for (let dy = -radius; dy <= radius; dy++) {
    for (let dx = -radius; dx <= radius; dx++) {
      const distance = Math.hypot(dx, dy);
      if (distance > radius) continue;
      const color = paint(dy, distance);
      if (color) pixels.set(color, 4 * ((buttonY + dy) * width + cx + dx));
    }
  }
}

function fillBoundary(pixels, cx, depth) {
  disk(pixels, cx, dy => dy < depth ? empty : dy === depth ? halfTone : filled);
}

function healthBar(pixels, x0, y0, size) {
  for (let dy = 0; dy <= 9; dy++) {
    for (let dx = 0; dx < 98; dx++) {
      const color = dy === 0 || dy === 9 ? [230, 230, 230, 255] :
        dy >= 2 && dy <= 7 && dx < size ? [55, 200, 120, 255] : [68, 65, 66, 255];
      pixels.set(color, 4 * ((y0 + dy) * width + x0 + dx));
    }
  }
}

test('reads distinct left and right fill heights in display-depth permille', () => {
  const pixels = portrait();
  fillBoundary(pixels, leftCenter, 14);
  fillBoundary(pixels, rightCenter, -14);
  assert.equal(videoGauge(pixels, leftCenter), 250);
  assert.equal(videoGauge(pixels, rightCenter), 750);
});

test('returns unknown for unverified, obscured or ambiguous buttons', () => {
  const cases = {
    absent() {},
    'straight edge without a button'(pixels) {
      for (let y = buttonY - 10; y <= buttonY + 10; y++) {
        for (let x = leftCenter - 36; x <= leftCenter + 36; x++) {
          pixels.set(y < buttonY ? empty : filled, 4 * (y * width + x));
        }
      }
    },
    'circle with no fill boundary'(pixels) {
      disk(pixels, leftCenter, () => filled);
    },
    'saturated outer ring'(pixels) {
      fillBoundary(pixels, leftCenter, 0);
      disk(pixels, leftCenter, (_, distance) => distance >= 31 ? [240, 240, 240, 255] : null, 35);
    },
    'competing fill boundaries'(pixels) {
      disk(pixels, leftCenter, dy => {
        if (dy < -10) return empty;
        if (dy === -10) return halfTone;
        if (dy < 10) return filled;
        return dy === 10 ? secondHalfTone : secondFill;
      });
    },
    'boundary at the edge of the circle'(pixels) {
      fillBoundary(pixels, leftCenter, 25);
    },
  };
  for (const [name, draw] of Object.entries(cases)) {
    const pixels = portrait();
    draw(pixels);
    fillBoundary(pixels, rightCenter, 0);
    assert.equal(videoGauge(pixels, leftCenter), null, name);
    assert.equal(videoGauge(pixels, rightCenter), 500, name);
  }
});

// This fixture has a real sample table and synthetic sample bytes. The decoder
// stub supplies portrait RGBA, so no media, codec, or browser install is needed.
function uint32(...values) {
  const bytes = Buffer.alloc(4 * values.length);
  values.forEach((value, i) => bytes.writeUInt32BE(value, 4 * i));
  return bytes;
}

function box(name, ...parts) {
  const payload = Buffer.concat(parts);
  return Buffer.concat([uint32(payload.length + 8), Buffer.from(name), payload]);
}

const sourceWidth = 400;
const pts = [0, 125, 250, 375, 500, 750, 875, 1000];

function mp4(sampleByte) {
  const avc1 = Buffer.alloc(78);
  avc1.writeUInt16BE(sourceWidth, 24);
  avc1.writeUInt16BE(height, 26);
  const tkhd = Buffer.alloc(84);
  tkhd.writeUInt32BE(1125, 20);
  tkhd.writeUInt32BE(65536, 40);
  tkhd.writeUInt32BE(65536, 56);
  const table = box('stbl',
    box('stsd', uint32(0, 1), box('avc1', avc1, box('avcC', Buffer.from([1, 66, 0, 30, 0, 0, 0])))),
    box('stsz', uint32(0, 1, pts.length)),
    box('stco', uint32(0, 1, 8)),
    box('stsc', uint32(0, 1, 1, pts.length, 1)),
    box('stts', uint32(0, 3, 4, 125, 1, 250, 3, 125)));
  const timeHeader = uint32(0, 0, 0, 1000, 1125);
  const bytes = Buffer.concat([
    box('mdat', Buffer.alloc(pts.length, sampleByte)),
    box('moov', box('mvhd', timeHeader), box('trak', box('tkhd', tkhd),
      box('mdia', box('hdlr', uint32(0, 0), Buffer.from('vide')),
        box('mdhd', timeHeader), box('minf', table)))),
  ]);
  return {
    size: bytes.length,
    arrayBuffer: async () => bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.length),
  };
}

function localStreamHarness() {
  let salt = 0;
  let drawn = null;
  const ctx = {
    drawImage(frame, ...rect) {
      assert.deepEqual(rect, [20, 0, width, height, 0, 0, width, height]);
      drawn = portrait();
      healthBar(drawn, 44, 430, 49);
      healthBar(drawn, 185, 264, 74);
      if (frame.timestamp !== 500000) fillBoundary(drawn, leftCenter, 14);
      if (frame.timestamp !== 1000000) fillBoundary(drawn, rightCenter, -14);
    },
    getImageData(x, y, w, h) {
      assert.deepEqual([x, y, w, h], [0, 0, width, height]);
      return {data: drawn};
    },
  };
  class VideoDecoder {
    static async isConfigSupported(config) {
      assert.equal(config.codec, 'avc1.42001e');
      return {supported: true};
    }
    constructor({output}) {
      this.output = output;
    }
    configure() {}
    decode(chunk) {
      this.output({
        timestamp: chunk.timestamp,
        displayWidth: sourceWidth,
        displayHeight: height,
        close() {},
      });
    }
    async flush() {}
    close() {}
  }
  class EncodedVideoChunk {
    constructor({timestamp}) {
      this.timestamp = timestamp;
    }
  }
  const scripts = ['mp4', 'stream', 'stream_ui', 'review_ui'].map(name =>
    fs.readFileSync(path.join(__dirname, '..', 'pvpoke_battle_video_' + name + '.js'), 'utf8'));
  return vm.runInNewContext(scripts.join('\n') +
    '\n;({measureLocalStream,videoStreamReview,videoSourceUs})', {
    VideoDecoder,
    EncodedVideoChunk,
    window: {VideoDecoder, EncodedVideoChunk},
    crypto: {subtle: webcrypto.subtle, getRandomValues: bytes => bytes.fill(++salt)},
    TextEncoder,
    document: {
      createElement(tag) {
        assert.equal(tag, 'canvas');
        return {getContext: () => ctx};
      },
    },
  });
}

test('carries decoded gauges into review points without changing HP, PTS, gaps or evidence', async () => {
  const {measureLocalStream, videoStreamReview, videoSourceUs} = localStreamHarness();
  const active = () => true;
  const progress = () => {};
  const file = mp4(17);
  const measured = await measureLocalStream(file, 50, active, progress);
  assert.match(measured.asset, /^[a-f0-9]{64}$/);
  assert.equal(measured.end, 1125000);
  assert.deepEqual(structuredClone(measured.frames), [
    [0, 500, 755, false, 0, 0, 250, 750],
    [500000, 500, 755, false, 4, 500, null, 750],
    [1000000, 500, 755, true, 7, 1000, 250, null],
  ]);
  const all = videoStreamReview(measured, 0, measured.end, 9000000, 'auto');
  assert.equal(all.points[0][7], 'ok');
  const doc = videoStreamReview(measured, 500000, measured.end, 9000000, 'manual');
  assert.deepEqual(structuredClone(doc.points), [
    [4, 500, 0, 500, 755, null, 750, 'partial'],
    [7, 1000, 500000, 500, 755, 250, null, 'gap'],
  ]);
  assert.equal(videoSourceUs(doc, 1), 10000000);
  assert.deepEqual(structuredClone(doc.clock), [1, 1000, 0, 500000]);
  assert.deepEqual(structuredClone(doc.events), []);
  assert.deepEqual(structuredClone(doc.windows), []);
  assert.equal(doc.engine, null);

  const old = {...measured, frames: measured.frames.map(frame => frame.slice(0, 6))};
  const oldDoc = videoStreamReview(old, 500000, old.end, 9000000, 'manual');
  assert.deepEqual(structuredClone(oldDoc.points), [
    [4, 500, 0, 500, 755, null, null, 'partial'],
    [7, 1000, 500000, 500, 755, null, null, 'gap'],
  ]);

  const same = await measureLocalStream(mp4(17), 50, active, progress, measured.asset);
  assert.equal(same.asset, measured.asset);
  const different = await measureLocalStream(mp4(18), 50, active, progress, measured.asset);
  assert.match(different.asset, /^[a-f0-9]{64}$/);
  assert.notEqual(different.asset.slice(0, 32), measured.asset.slice(0, 32));
});
