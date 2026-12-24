// node --test faces/sample/  — 공개 샘플 스킨 조각과 펌웨어 층 이름이 맞는지 본다.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { W, H, SOURCES, EYES, MOUTHS, PANELS, SEAM, build, compose, components, emitC, to565, from565, decodePng, encodePng, preview } from './make_skin.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const FW = path.join(HERE, '../../firmware');
const SKIN = path.join(FW, 'official-overlay/main/stackchan/avatar/skins/picture');
const sk = build(HERE);
const { c, h } = emitC(sk);

// 스킨 소스와 그 위에 얹는 패치가 쓰는 그림 심볼
function usedSymbols() {
  const src = [path.join(SKIN, 'picture.cpp'), path.join(FW, 'official-overlay/17-faces.patch')]
    .map((f) => fs.readFileSync(f, 'utf8')).join('\n');
  return new Set([...src.matchAll(/\b(picture_(?:base|eyes_\w+|mouth_\w+)|PICTURE_(?:EYES|MOUTH)_[XY])\b/g)].map((m) => m[1]));
}

test('샘플 그림 8장이 320×240', () => {
  for (const k of SOURCES) assert.equal(sk.imgs[k].w * sk.imgs[k].h, W * H, k);
});

test('눈·입 상자는 화면 안, 눈이 위, 서로 겹치지 않는다', () => {
  const { eyes, mouth } = sk.boxes;
  for (const b of [eyes, mouth]) {
    assert.ok(b.x >= 0 && b.y >= 0 && b.x + b.w <= W && b.y + b.h <= H, JSON.stringify(b));
    assert.ok(b.w > 0 && b.h > 0);
  }
  assert.ok(eyes.y + eyes.h <= mouth.y, `눈 ${JSON.stringify(eyes)} 입 ${JSON.stringify(mouth)}`);
});

test('표정 차이 덩어리는 모두 상자 안이고, 버린 것은 작은 테두리 잡음뿐이다', () => {
  const inside = (c, b) => c.x0 >= b.x && c.y0 >= b.y && c.x1 < b.x + b.w && c.y1 < b.y + b.h;
  const cs = components(sk.imgs);
  for (const c of cs.filter((c) => c.keep)) assert.ok(inside(c, sk.boxes.eyes) || inside(c, sk.boxes.mouth), JSON.stringify(c));
  const dropped = cs.filter((c) => !c.keep).reduce((a, c) => a + c.size, 0);
  assert.ok(dropped < 200, `버린 차이 화소 ${dropped}개`);
});

// 상자 안에서 바탕과 RGB 차이 합이 SEAM 이하인 화소는 바탕 화소로 바꾼다(따로 그린 그림의 옅은 이음새를 없앤다).
const diff = (a, b, i) => Math.abs(a[i] - b[i]) + Math.abs(a[i + 1] - b[i + 1]) + Math.abs(a[i + 2] - b[i + 2]);
test('다시 얹은 화면: 상자 안은 그 표정 원본(바탕과 거의 같은 화소는 바탕), 상자 밖은 바탕(RGB565 기준)', () => {
  const full = { x: 0, y: 0, w: W, h: H }, { eyes, mouth } = sk.boxes, base = sk.imgs.base.rgb;
  const inBox = (x, y, b) => x >= b.x && y >= b.y && x < b.x + b.w && y < b.y + b.h;
  for (const k of SOURCES) {
    const [e, m] = PANELS[k], got = to565(compose(sk, e, m), full);
    const src = { eyes: sk.imgs[EYES[e]].rgb, mouth: sk.imgs[MOUTHS[m]].rgb };
    const want = Buffer.from(base);
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      const s = inBox(x, y, eyes) ? src.eyes : inBox(x, y, mouth) ? src.mouth : null, i = (y * W + x) * 3;
      if (s && diff(s, base, i) > SEAM) want[i] = s[i], want[i + 1] = s[i + 1], want[i + 2] = s[i + 2];
    }
    const w565 = to565(want, full);
    let bad = 0;
    for (let i = 0; i < W * H * 2; i += 2) if (got.readUInt16LE(i) !== w565.readUInt16LE(i)) bad++;
    assert.equal(bad, 0, `${k}: 다른 화소 ${bad}개`);
  }
});

test('조각 테두리 줄은 모든 표정에서 바탕과 같다(이음새 없음)', () => {
  const full = { x: 0, y: 0, w: W, h: H }, base = to565(sk.imgs.base.rgb, full);
  for (const k of SOURCES) {
    const [e, m] = PANELS[k], got = to565(compose(sk, e, m), full);
    let bad = 0;
    for (const b of Object.values(sk.boxes)) for (let y = b.y; y < b.y + b.h; y++) for (let x = b.x; x < b.x + b.w; x++) {
      if (y !== b.y && y !== b.y + b.h - 1 && x !== b.x && x !== b.x + b.w - 1) continue;
      const i = (y * W + x) * 2;
      if (got.readUInt16LE(i) !== base.readUInt16LE(i)) bad++;
    }
    assert.equal(bad, 0, `${k}: 테두리에서 바탕과 다른 화소 ${bad}개`);
  }
});

test('기기 쪽 이름공간은 sc_picture_ext(공식 stackchan::addon 과 겹치지 않음)', () => {
  for (const p of ['device.patch', '17-faces.patch']) {
    const t = fs.readFileSync(path.join(FW, 'official-overlay', p), 'utf8');
    assert.doesNotMatch(t, /namespace addon\b|(?<!stackchan)::addon::|(?<![:\w])addon::/, p);
    assert.match(t, /sc_picture_ext::/, p);
  }
});

test('스킨이 쓰는 그림 심볼이 모두 헤더에 있다(이름 잇기 헤더는 있을 때만)', () => {
  const lp = path.join(SKIN, 'legacy_assets.h'), legacy = fs.existsSync(lp) ? fs.readFileSync(lp, 'utf8') : null;
  const used = usedSymbols();
  assert.ok(used.size >= 20, `찾은 심볼이 너무 적다: ${used.size}`);
  for (const s of used) {
    assert.match(h, new RegExp(`\\b${s}\\b`), `picture_assets.h 에 ${s} 없음`);
    if (legacy) assert.match(legacy, new RegExp(`#define ${s}\\b`), `legacy_assets.h 에 ${s} 없음`);
  }
  for (const n of [...Object.keys(EYES).map((e) => `picture_eyes_${e}`), ...Object.keys(MOUTHS).map((m) => `picture_mouth_${m}`)])
    assert.match(c, new RegExp(`const lv_image_dsc_t ${n} = `));
});

test('C 자료 크기 = 가로×세로×2', () => {
  for (const m of c.matchAll(/\.header\.w = (\d+),\n {4}\.header\.h = (\d+),\n {4}\.header\.stride = (\d+),\n {4}\.data_size = (\d+)/g))
    assert.equal(+m[4], +m[1] * +m[2] * 2), assert.equal(+m[3], +m[1] * 2);
});

test('PNG 쓰기·읽기, RGB565 되돌리기', () => {
  const rgb = Buffer.from([255, 0, 0, 0, 255, 0, 0, 0, 255, 10, 20, 30]);
  assert.deepEqual(decodePng(encodePng(2, 2, rgb)).rgb, rgb);
  assert.deepEqual(from565(0xffff), [255, 255, 255]);
  const pv = decodePng(preview(sk));
  assert.equal(pv.w, W * 4); assert.equal(pv.h, H * 2);
});

test('덧씌우기 도구의 패치·효과음 파일이 모두 있고 hunk 줄 수가 머리와 맞는다', () => {
  const sh = fs.readFileSync(path.join(FW, 'tools/apply-picture-overlay.sh'), 'utf8');
  const patches = [...sh.matchAll(/^\s+"[^|"]+\|\d\|([^"]+)"/gm)].map((m) => m[1]);
  assert.equal(patches.length, 11);
  assert.deepEqual(patches.slice(-2), ['17-faces.patch', '18-device-aec.patch']);
  assert.match(fs.readFileSync(path.join(FW, 'build-picture-sample.sh'), 'utf8'), /^CONFIG_USE_DEVICE_AEC=y$/m);
  for (const p of patches) assert.ok(fs.existsSync(path.join(FW, 'official-overlay', p)), p);
  for (const s of sh.match(/\$SFX\/[\w.]+/g)) assert.ok(fs.existsSync(path.join(FW, 'sfx/fw', s.slice(5))), s);
  for (const p of patches) {
    const n = fs.readFileSync(path.join(FW, 'official-overlay', p), 'utf8').split('\n');
    let hunks = 0;
    for (let i = 0; i < n.length; i++) {
      const m = n[i].match(/^@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@/);
      if (!m) continue;
      hunks++;
      let a = m[1] === undefined ? 1 : +m[1], b = m[2] === undefined ? 1 : +m[2], j = i + 1;
      for (; j < n.length && (a > 0 || b > 0); j++) {
        const c = n[j][0];
        if (c === ' ' || n[j] === '') a--, b--; else if (c === '-') a--; else if (c === '+') b--; else if (c !== '\\') break;
      }
      assert.deepEqual([a, b], [0, 0], `${p}:${i + 1} hunk 줄 수가 머리와 다르다`);
    }
    assert.ok(hunks > 0, `${p}: hunk 없음`);
  }
});

test('빌드 스크립트: 기준 커밋을 적었고 SDK 폴더 기본값이 없다', () => {
  const read = (f) => fs.readFileSync(path.join(FW, f), 'utf8');
  const ov = read('tools/apply-picture-overlay.sh');
  assert.match(ov, /^BASE_COMMIT=28b9f0c8bd6acd81cb3c70f1a93c3e373b39d400\b/m);
  assert.match(ov, /^XIAOZHI_COMMIT=49b4380b3faa0ceadd28a3e78aaf0f311c46c57e\b/m);
  for (const f of ['build-picture-sample.sh', 'build-official-stackchan.sh', 'tools/apply-picture-overlay.sh']) {
    const s = read(f);
    assert.doesNotMatch(s, /ESP_HOME:-|\/home\/|\/opt\/|\/Users\//, `${f}: 기본 경로가 남았다`);
    assert.doesNotMatch(s, /git -C "\$(HERE|ROOT)"|git rev-parse --show-toplevel/, `${f}: 이 저장소의 git 을 읽는다`);
  }
  assert.match(read('build-official-stackchan.sh'), /: "\$\{ESP_HOME:\?/);
});

test('preview.png 는 지금 조각으로 다시 그린 미리보기와 화소가 같다', () => {
  const want = decodePng(preview(sk)), got = decodePng(fs.readFileSync(path.join(HERE, 'preview.png')));
  assert.equal(got.w, want.w); assert.equal(got.h, want.h);
  assert.ok(got.rgb.equals(want.rgb), 'preview.png 를 make_skin.mjs 로 다시 만든다');
});
