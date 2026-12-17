#!/usr/bin/env node
// 공개 샘플 얼굴(faces/sample/*.png, 320×240)로 그림 얼굴 스킨 조각을 만든다. 의존 패키지 없음(Node 22 이상).
//
//   node faces/sample/make_skin.mjs <assets 폴더> [미리보기.png]
//
// 출력: <assets>/picture_assets.c, picture_assets.h (LVGL 9, RGB565). 바탕은 base.png 한 장 그대로,
// 눈·입 조각은 모든 표정 그림이 base.png 와 다른 화소를 재어 정한 고정 상자에서 잘라 낸다.
// 미리보기: 기본·기쁨·생각·슬픔·화남·잠·작은입·큰입을 4×2로, 조각을 다시 얹어 원본 크기로 그린다.
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import { fileURLToPath } from 'node:url';

export const W = 320, H = 240;
export const SOURCES = ['base', 'happy', 'doubt', 'sad', 'angry', 'sleepy', 'small', 'wide']; // 미리보기 순서
// 스킨(picture.cpp)이 쓰는 심볼 → 샘플 그림. 샘플에 없는 표정은 가까운 표정을 다시 쓴다.
export const EYES = {
  open: 'base', sleepy: 'sleepy', happy: 'happy', sad: 'sad', angry: 'angry', doubt: 'doubt',
  dizzy: 'sleepy', embarrassed: 'happy', surprised: 'base', left: 'base', right: 'base',
};
export const MOUTHS = {
  closed: 'base', half: 'small', o: 'wide', e: 'wide', open: 'wide', happy: 'happy', sad: 'sad',
  angry: 'angry', doubt: 'doubt', sleepy: 'sleepy', dizzy: 'sleepy', embarrassed: 'happy', surprised: 'wide',
};
// 미리보기 한 칸 = 그 그림을 스킨이 보여 줄 때의 조합
export const PANELS = {
  base: ['open', 'closed'], happy: ['happy', 'happy'], doubt: ['doubt', 'doubt'], sad: ['sad', 'sad'],
  angry: ['angry', 'angry'], sleepy: ['sleepy', 'sleepy'], small: ['open', 'half'], wide: ['open', 'o'],
};
const PAD = 2;

// ---- PNG 읽기·쓰기 (8비트, 비월 없음) ----
export function decodePng(buf) {
  if (buf.readUInt32BE(0) !== 0x89504e47) throw new Error('PNG가 아니다');
  let p = 8, w, h, depth, ct, interlace, pal = null;
  const idat = [];
  while (p < buf.length) {
    const len = buf.readUInt32BE(p), type = buf.toString('latin1', p + 4, p + 8), d = buf.subarray(p + 8, p + 8 + len);
    if (type === 'IHDR') { w = d.readUInt32BE(0); h = d.readUInt32BE(4); depth = d[8]; ct = d[9]; interlace = d[12]; }
    else if (type === 'PLTE') pal = d;
    else if (type === 'IDAT') idat.push(d);
    else if (type === 'IEND') break;
    p += 12 + len;
  }
  if (depth !== 8 || interlace) throw new Error(`지원하지 않는 PNG(비트 ${depth}, 비월 ${interlace})`);
  const ch = { 0: 1, 2: 3, 3: 1, 4: 2, 6: 4 }[ct];
  const raw = zlib.inflateSync(Buffer.concat(idat)), stride = w * ch, out = Buffer.alloc(w * h * 3);
  let prev = Buffer.alloc(stride), cur = Buffer.alloc(stride);
  for (let y = 0; y < h; y++) {
    const f = raw[y * (stride + 1)], row = raw.subarray(y * (stride + 1) + 1, (y + 1) * (stride + 1));
    for (let i = 0; i < stride; i++) {
      const a = i >= ch ? cur[i - ch] : 0, b = prev[i], c = i >= ch ? prev[i - ch] : 0;
      const pr = (() => { const q = a + b - c, pa = Math.abs(q - a), pb = Math.abs(q - b), pc = Math.abs(q - c);
        return pa <= pb && pa <= pc ? a : pb <= pc ? b : c; })();
      cur[i] = (row[i] + [0, a, b, (a + b) >> 1, pr][f]) & 255;
    }
    for (let x = 0; x < w; x++) {
      const s = x * ch, o = (y * w + x) * 3;
      let r, g, bl, al = 255;
      if (ct === 2 || ct === 6) { r = cur[s]; g = cur[s + 1]; bl = cur[s + 2]; if (ct === 6) al = cur[s + 3]; }
      else if (ct === 3) { r = pal[cur[s] * 3]; g = pal[cur[s] * 3 + 1]; bl = pal[cur[s] * 3 + 2]; }
      else { r = g = bl = cur[s]; if (ct === 4) al = cur[s + 1]; }
      out[o] = (r * al) / 255; out[o + 1] = (g * al) / 255; out[o + 2] = (bl * al) / 255; // 투명은 검은 바탕에 얹는다
    }
    [prev, cur] = [cur, prev];
  }
  return { w, h, rgb: out };
}

export function encodePng(w, h, rgb) {
  const raw = Buffer.alloc((w * 3 + 1) * h);
  for (let y = 0; y < h; y++) rgb.copy(raw, y * (w * 3 + 1) + 1, y * w * 3, (y + 1) * w * 3);
  const chunk = (t, d) => { const b = Buffer.alloc(12 + d.length); b.writeUInt32BE(d.length, 0); b.write(t, 4, 'latin1');
    d.copy(b, 8); b.writeUInt32BE(zlib.crc32(b.subarray(4, 8 + d.length)), 8 + d.length); return b; };
  const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(w, 0); ihdr.writeUInt32BE(h, 4); ihdr[8] = 8; ihdr[9] = 2;
  return Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), chunk('IHDR', ihdr),
    chunk('IDAT', zlib.deflateSync(raw, { level: 9 })), chunk('IEND', Buffer.alloc(0))]);
}

// ---- 상자 재기 ----
// 샘플 그림은 따로 그린 것이라 테두리·바탕도 화소가 조금씩 다르다. 그래서
// 1) 바탕(base)과 RGB 차이 합이 THR 넘는 화소를 모든 표정에서 모으고, 2) 이어진 덩어리로 묶어
// 작은 덩어리(MIN_SIZE 미만)와 가장자리 띠(MARGIN 안에 걸친 것, 테두리 선)를 버린 뒤,
// 3) 남은 덩어리의 세로 구간에서 가장 넓은 빈 틈 위를 눈, 아래를 입으로 본다.
const THR = 96, MIN_SIZE = 30, MARGIN = { x: 32, y: 24 };
export function components(imgs) {
  const mask = new Uint8Array(W * H), a = imgs.base.rgb;
  for (const k of SOURCES.slice(1)) { const b = imgs[k].rgb;
    for (let i = 0; i < W * H; i++)
      if (Math.abs(a[i * 3] - b[i * 3]) + Math.abs(a[i * 3 + 1] - b[i * 3 + 1]) + Math.abs(a[i * 3 + 2] - b[i * 3 + 2]) > THR) mask[i] = 1; }
  const seen = new Uint8Array(W * H), out = [];
  for (let s = 0; s < W * H; s++) {
    if (!mask[s] || seen[s]) continue;
    const st = [s], c = { x0: W, y0: H, x1: -1, y1: -1, size: 0 }; seen[s] = 1;
    while (st.length) {
      const i = st.pop(), x = i % W, y = (i / W) | 0;
      c.size++; c.x0 = Math.min(c.x0, x); c.x1 = Math.max(c.x1, x); c.y0 = Math.min(c.y0, y); c.y1 = Math.max(c.y1, y);
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
        const nx = x + dx, ny = y + dy, j = ny * W + nx;
        if (nx >= 0 && ny >= 0 && nx < W && ny < H && mask[j] && !seen[j]) { seen[j] = 1; st.push(j); }
      }
    }
    c.keep = c.size >= MIN_SIZE && c.x0 >= MARGIN.x && c.x1 < W - MARGIN.x && c.y0 >= MARGIN.y && c.y1 < H - MARGIN.y;
    out.push(c);
  }
  return out;
}

export function measureBoxes(imgs) {
  const kept = components(imgs).filter((c) => c.keep).sort((p, q) => p.y0 - q.y0);
  if (kept.length < 2) throw new Error('눈·입 덩어리를 찾지 못했다');
  let reach = kept[0].y1, gap = { len: -1, at: -1 };
  for (let i = 1; i < kept.length; i++) {
    if (kept[i].y0 - reach > gap.len) gap = { len: kept[i].y0 - reach, at: i };
    reach = Math.max(reach, kept[i].y1);
  }
  if (gap.len < 2) throw new Error('눈과 입 사이에 빈 줄이 없다');
  const box = (cs) => {
    const x0 = Math.max(0, Math.min(...cs.map((c) => c.x0)) - PAD), y0 = Math.max(0, Math.min(...cs.map((c) => c.y0)) - PAD);
    const x1 = Math.min(W - 1, Math.max(...cs.map((c) => c.x1)) + PAD), y1 = Math.min(H - 1, Math.max(...cs.map((c) => c.y1)) + PAD);
    return { x: x0, y: y0, w: x1 - x0 + 1, h: y1 - y0 + 1 };
  };
  const eyes = box(kept.slice(0, gap.at)), mouth = box(kept.slice(gap.at));
  if (eyes.y + eyes.h > mouth.y) { // 덧댄 여백이 겹치면 틈 가운데서 자른다
    const cut = (eyes.y + eyes.h + mouth.y) >> 1;
    eyes.h = cut - eyes.y; mouth.h -= cut - mouth.y; mouth.y = cut;
  }
  return { eyes, mouth };
}

// ---- RGB565 ----
export function to565(rgb, b, w = W) { // b = 상자({x,y,w,h}), 작은 끝 먼저
  const out = Buffer.alloc(b.w * b.h * 2);
  for (let y = 0; y < b.h; y++) for (let x = 0; x < b.w; x++) {
    const i = ((b.y + y) * w + b.x + x) * 3;
    out.writeUInt16LE(((rgb[i] >> 3) << 11) | ((rgb[i + 1] >> 2) << 5) | (rgb[i + 2] >> 3), (y * b.w + x) * 2);
  }
  return out;
}
export const from565 = (v) => [((v >> 11) & 31) * 255 / 31 | 0, ((v >> 5) & 63) * 255 / 63 | 0, (v & 31) * 255 / 31 | 0];

// 이음새 없애기: 표정 그림은 따로 그려 바탕색이 화소마다 조금씩(상자 테두리에서 RGB 차이 합 최대 15) 다르다.
// 그대로 잘라 얹으면 상자 둘레에 옅은 네모가 보이므로, 상자(눈·입 둘레) 안에서 바탕과 차이 합이 SEAM 이하인
// 화소만 바탕 화소로 바꾼다. 눈·입 선(차이 96 넘음)과 그 가장자리 번짐(25~96)은 그대로 둔다. 상자 밖은 건드리지 않는다.
export const SEAM = 24;
export function matchBase(rgb, base, b) {
  const out = Buffer.from(rgb);
  for (let y = b.y; y < b.y + b.h; y++) for (let x = b.x; x < b.x + b.w; x++) {
    const i = (y * W + x) * 3;
    if (Math.abs(rgb[i] - base[i]) + Math.abs(rgb[i + 1] - base[i + 1]) + Math.abs(rgb[i + 2] - base[i + 2]) <= SEAM)
      out[i] = base[i], out[i + 1] = base[i + 1], out[i + 2] = base[i + 2];
  }
  return out;
}

export function build(dir) {
  const imgs = {};
  for (const k of SOURCES) {
    const im = decodePng(fs.readFileSync(path.join(dir, `${k}.png`)));
    if (im.w !== W || im.h !== H) throw new Error(`${k}.png 는 ${W}×${H}여야 한다(${im.w}×${im.h})`);
    imgs[k] = im;
  }
  const boxes = measureBoxes(imgs), full = { x: 0, y: 0, w: W, h: H }, base = imgs.base.rgb;
  const data = { base: to565(base, full) };
  for (const k of new Set(Object.values(EYES))) data[`eyes_${k}`] = to565(matchBase(imgs[k].rgb, base, boxes.eyes), boxes.eyes);
  for (const k of new Set(Object.values(MOUTHS))) data[`mouth_${k}`] = to565(matchBase(imgs[k].rgb, base, boxes.mouth), boxes.mouth);
  return { imgs, boxes, data };
}

// 바탕 위에 눈·입 조각을 얹은 화면(RGB888)
export function compose({ boxes, data }, eyeName, mouthName) {
  const scr = Buffer.alloc(W * H * 3), put = (buf, b) => {
    for (let y = 0; y < b.h; y++) for (let x = 0; x < b.w; x++)
      scr.set(from565(buf.readUInt16LE((y * b.w + x) * 2)), ((b.y + y) * W + b.x + x) * 3);
  };
  put(data.base, { x: 0, y: 0, w: W, h: H });
  put(data[`eyes_${EYES[eyeName]}`], boxes.eyes);
  put(data[`mouth_${MOUTHS[mouthName]}`], boxes.mouth);
  return scr;
}

export function preview(sk) {
  const cols = 4, out = Buffer.alloc(W * cols * H * 2 * 3);
  SOURCES.forEach((k, n) => {
    const scr = compose(sk, ...PANELS[k]), ox = (n % cols) * W, oy = ((n / cols) | 0) * H;
    for (let y = 0; y < H; y++) scr.copy(out, ((oy + y) * W * cols + ox) * 3, y * W * 3, (y + 1) * W * 3);
  });
  return encodePng(W * cols, H * 2, out);
}

const hexRows = (buf) => buf.toString('hex').match(/.{1,48}/g).map((r) => '    ' + r.match(/../g).map((b) => `0x${b}`).join(', ') + ',').join('\n');

export function emitC({ boxes, data }) {
  const head = '// faces/sample/make_skin.mjs 가 만든 파일. 직접 고치지 않는다.\n';
  const dsc = (sym, key, b) => `const lv_image_dsc_t ${sym} = {\n    .header.magic = LV_IMAGE_HEADER_MAGIC,\n` +
    `    .header.cf = LV_COLOR_FORMAT_RGB565,\n    .header.w = ${b.w},\n    .header.h = ${b.h},\n    .header.stride = ${b.w * 2},\n` +
    `    .data_size = ${data[key].length},\n    .data = map_${key},\n};\n`;
  const syms = [['picture_base', 'base', { w: W, h: H }],
    ...Object.entries(EYES).map(([n, k]) => [`picture_eyes_${n}`, `eyes_${k}`, boxes.eyes]),
    ...Object.entries(MOUTHS).map(([n, k]) => [`picture_mouth_${n}`, `mouth_${k}`, boxes.mouth])];
  const c = head + '#include "picture_assets.h"\n\n' +
    Object.entries(data).map(([k, buf]) => `static const uint8_t map_${k}[] = {\n${hexRows(buf)}\n};\n`).join('\n') + '\n' +
    syms.map((s) => dsc(...s)).join('\n');
  const h = head + '#pragma once\n#include <lvgl.h>\n\n#ifdef __cplusplus\nextern "C" {\n#endif\n\n' +
    `#define PICTURE_EYES_X ${boxes.eyes.x}\n#define PICTURE_EYES_Y ${boxes.eyes.y}\n` +
    `#define PICTURE_MOUTH_X ${boxes.mouth.x}\n#define PICTURE_MOUTH_Y ${boxes.mouth.y}\n\n` +
    syms.map(([s]) => `extern const lv_image_dsc_t ${s};\n`).join('') + '\n#ifdef __cplusplus\n}\n#endif\n';
  return { c, h, bytes: Object.values(data).reduce((a, b) => a + b.length, 0) };
}

if (process.argv[1] && fs.realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [out, prev] = process.argv.slice(2);
  if (!out) { console.error('쓰는 법: node faces/sample/make_skin.mjs <assets 폴더> [미리보기.png]'); process.exit(2); }
  const sk = build(path.dirname(fileURLToPath(import.meta.url)));
  const { c, h, bytes } = emitC(sk);
  fs.mkdirSync(out, { recursive: true });
  fs.writeFileSync(path.join(out, 'picture_assets.c'), c);
  fs.writeFileSync(path.join(out, 'picture_assets.h'), h);
  console.log('눈 상자', sk.boxes.eyes, '입 상자', sk.boxes.mouth, `그림 자료 ${bytes} 바이트`);
  if (prev) { fs.mkdirSync(path.dirname(prev), { recursive: true }); fs.writeFileSync(prev, preview(sk)); console.log('미리보기', prev); }
}
