"""로봇 글꼴에 없는 글자 모양을 서버가 보내 준다(glyph_push v1).

로봇 글꼴에는 '자주 쓰는 글자(common)'만 들어 있어 '섯·갔·깐·놓' 같은 글자가 화면에서 빠진다.
로봇이 첫 인사(hello)에서 features.glyph_push=true 와 text_font(bundle·charset·size·bpp)를 알리면,
서버는 보내는 글(tts sentence_start, stt)에서 로봇에 없는 글자만 골라 그 비트맵을 함께 보낸다.

- 규격: 펌웨어 xiaozhi-esp32 docs/glyph-push.md (기기 쪽 검증 main/protocols/text_glyph_payload.cc).
- 글꼴: 같은 bundle(noto-v1)의 full CBIN 묶음에서 비트맵·메트릭을 그대로 꺼낸다(다른 글꼴로 그리지 않음).
  받는 곳 https://files.xiaozhi.me/assets/fonts/noto-v1-full.tar.gz (78/noto-fonts README가 안내하는 주소).
- CBIN 읽기는 78/noto-fonts scripts/glyph_provider.py(Apache-2.0)를 따라 다시 썼다.
- 표준 라이브러리만 쓴다(서버 밖에서도 시험할 수 있게). 서버 연결(감싸기)은 이 파일에 없다.
"""
from __future__ import annotations

import base64
import bisect
import json
import struct
import threading
from pathlib import Path

VERSION = 1
MAX_GLYPHS = 64                 # 한 메시지에 실을 수 있는 글자 수
MAX_BITMAP_BYTES = 64 * 1024    # 한 메시지의 비트맵 합계(풀었을 때)
MAX_BOX = 64                    # box_w, box_h 상한
MAX_TEXT_CHARS = 4096           # 서버 쪽 일 상한: 이보다 긴 글은 앞부분만 본다
_CMAP_FORMAT0_FULL, _CMAP_SPARSE_FULL, _CMAP_FORMAT0_TINY, _CMAP_SPARSE_TINY = 0, 1, 2, 3


class CbinFont:
    """LVGL 'CBIN'(lv_font_conv 바이너리) 글꼴 하나. 펌웨어가 쓰는 배치를 그대로 읽는다."""

    def __init__(self, data: bytes):
        self.data = data
        dsc = struct.unpack_from("<I", data, 24)[0]
        bitmap_off, glyph_dsc_off, cmap_off = struct.unpack_from("<III", data, dsc)
        bits = struct.unpack_from("<H", data, dsc + 18)[0]
        self.bitmap_abs = dsc + bitmap_off
        self.glyph_dsc_abs = dsc + glyph_dsc_off
        self.cmap_abs = dsc + cmap_off
        self.bpp = (bits >> 9) & 0xF
        self.bitmap_format = (bits >> 14) & 0x3
        self.stride = data[dsc + 20]
        if self.bpp not in (1, 4) or self.bitmap_format != 0 or self.stride != 0:
            raise ValueError(f"CBIN 배치가 맞지 않음: bpp={self.bpp} "
                             f"format={self.bitmap_format} stride={self.stride}")
        self.cmaps = []
        ptr = self.cmap_abs
        for _ in range(bits & 0x1FF):
            start, length, glyph_start, uni_off, gofs_off, count, kind = struct.unpack_from(
                "<IHHIIHBx", data, ptr)
            uni = self.cmap_abs + uni_off if uni_off else 0
            values = (struct.unpack_from(f"<{count}H", data, uni) if uni and count else ())
            self.cmaps.append((start, length, glyph_start, values,
                               self.cmap_abs + gofs_off if gofs_off else 0, kind))
            ptr += 20

    def glyph_id(self, cp: int) -> int:
        for start, length, glyph_start, values, gofs, kind in self.cmaps:
            rel = cp - start
            if rel < 0 or rel >= length:
                continue
            if kind == _CMAP_FORMAT0_TINY:
                return glyph_start + rel
            if kind == _CMAP_FORMAT0_FULL:
                return glyph_start + (self.data[gofs + rel] if gofs else rel)
            i = bisect.bisect_left(values, rel)
            if i >= len(values) or values[i] != rel:
                continue
            if kind == _CMAP_SPARSE_TINY:
                return glyph_start + i
            if kind == _CMAP_SPARSE_FULL:
                return glyph_start + (struct.unpack_from("<H", self.data, gofs + i * 2)[0]
                                      if gofs else i)
        return 0

    def glyph(self, cp: int) -> dict | None:
        """메트릭과 비트맵(base64)을 펌웨어가 받는 이름 그대로 돌려준다. 없으면 None."""
        gid = self.glyph_id(cp)
        if gid == 0:
            return None
        bidx, adv, w, h, ox, oy = struct.unpack_from("<IIHHhh", self.data, self.glyph_dsc_abs + gid * 16)
        n = (w * h * self.bpp + 7) // 8
        raw = self.data[self.bitmap_abs + bidx:self.bitmap_abs + bidx + n]
        if len(raw) != n:
            return None
        return {"codepoint": cp, "adv_w": adv, "box_w": w, "box_h": h,
                "ofs_x": ox, "ofs_y": oy, "bitmap": base64.b64encode(raw).decode("ascii")}


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _skip_codepoint(cp: int) -> bool:
    """제어 문자·대리 영역은 보내지 않는다."""
    return cp < 0x20 or 0x7F <= cp <= 0x9F or 0xD800 <= cp <= 0xDFFF or cp > 0x10FFFF


class GlyphBundle:
    """full 묶음 하나(manifest.json + 프로필별 CBIN 조각). 서버 프로세스에서 한 번 만들어 모든 연결이 같이 쓴다."""

    def __init__(self, manifest_path, charset_paths=None, preload=((20, 4),)):
        manifest_path = Path(manifest_path)
        self.root = manifest_path.parent
        m = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.bundle = m["bundle_id"]
        self.charsets = {name: frozenset(v["codepoints"])
                         for name, v in (m.get("charsets") or {}).items() if v}
        for name, path in (charset_paths or {}).items():   # 따로 준 목록이 있으면 그것을 쓴다
            self.charsets[name] = frozenset(json.loads(Path(path).read_text(encoding="utf-8"))["codepoints"])
        self.shards = []
        for s in m["shards"]:
            ranges = sorted((int(a), int(b)) for a, b in s["ranges"])
            self.shards.append((s["id"], [a for a, _ in ranges], ranges, s["profiles"]))
        # 파일이 실제로 있는 프로필만 쓴다(models/ 에는 쓰는 프로필만 복사해 둘 수 있다)
        self.profiles = {}
        for p in m["profiles"]:
            key, name = (int(p["size"]), int(p["bpp"])), p["name"]
            if all(name in prof and (self.root / prof[name]).is_file() for *_, prof in self.shards):
                self.profiles[key] = name
        self._fonts = {}
        self._lock = threading.Lock()
        self._cache = {}
        for size, bpp in preload or ():
            if (size, bpp) in self.profiles:
                for sid, *_ in self.shards:
                    self._font(sid, size, bpp)

    def supports(self, bundle, charset, size, bpp) -> bool:
        return bundle == self.bundle and charset in self.charsets and (size, bpp) in self.profiles

    def _font(self, shard_id, size, bpp):
        key = (shard_id, size, bpp)
        font = self._fonts.get(key)
        if font is None:
            with self._lock:
                font = self._fonts.get(key)
                if font is None:
                    prof = next(p for sid, _, _, p in self.shards if sid == shard_id)
                    font = CbinFont((self.root / prof[self.profiles[(size, bpp)]]).read_bytes())
                    if font.bpp != bpp:
                        raise ValueError(f"{shard_id} {size}_{bpp}: CBIN bpp={font.bpp}")
                    self._fonts[key] = font
        return font

    def glyph(self, cp: int, size: int, bpp: int):
        key = (cp, size, bpp)
        if key in self._cache:
            return self._cache[key]
        found = None
        for sid, starts, ranges, _ in self.shards:
            i = bisect.bisect_right(starts, cp) - 1
            if i >= 0 and ranges[i][0] <= cp <= ranges[i][1]:
                found = self._font(sid, size, bpp).glyph(cp)
                break
        if len(self._cache) < 20000:
            self._cache[key] = found
        return found

    def build_payload(self, text, capability):
        """보낼 글에서 로봇에 없는 글자만 골라 glyph_push 객체를 만든다. 보낼 것이 없으면 None."""
        if not isinstance(text, str) or not text or not isinstance(capability, dict):
            return None
        features = capability.get("features")
        font = capability.get("text_font")
        if not isinstance(features, dict) or features.get("glyph_push") is not True:
            return None
        if not isinstance(font, dict):
            return None
        bundle, charset, size, bpp = (font.get(k) for k in ("bundle", "charset", "size", "bpp"))
        if not (isinstance(bundle, str) and isinstance(charset, str) and _is_int(size) and _is_int(bpp)):
            return None
        if not self.supports(bundle, charset, size, bpp):
            return None
        installed = self.charsets[charset]
        glyphs, seen, total = [], set(), 0
        for ch in text[:MAX_TEXT_CHARS]:
            cp = ord(ch)
            if cp in seen or cp in installed or _skip_codepoint(cp):
                continue
            seen.add(cp)
            g = self.glyph(cp, size, bpp)
            if g is None or g["box_w"] > MAX_BOX or g["box_h"] > MAX_BOX:
                continue
            n = (g["box_w"] * g["box_h"] * bpp + 7) // 8
            if len(glyphs) >= MAX_GLYPHS or total + n > MAX_BITMAP_BYTES:
                break
            glyphs.append(g)
            total += n
        if not glyphs:
            return None
        payload = {"v": VERSION, "bundle": bundle, "size": size, "bpp": bpp, "glyphs": glyphs}
        return payload if not validate_payload(payload, font) else None


def validate_payload(payload, text_font) -> list:
    """기기(text_glyph_payload.cc)와 같은 규칙으로 검사한다. 문제 목록을 돌려준다(비면 통과)."""
    errs = []
    if not isinstance(payload, dict) or not isinstance(text_font, dict):
        return ["형식"]
    if payload.get("v") != VERSION:
        errs.append("v")
    for k in ("bundle", "size", "bpp"):
        if payload.get(k) != text_font.get(k):
            errs.append(f"{k} 불일치")
    bpp = payload.get("bpp")
    glyphs = payload.get("glyphs")
    if bpp not in (1, 4) or not isinstance(glyphs, list) or len(glyphs) > MAX_GLYPHS:
        return errs + ["bpp/glyphs"]
    total, seen = 0, set()
    for g in glyphs:
        cp = g.get("codepoint") if isinstance(g, dict) else None
        if not isinstance(g, dict) or not _is_int(cp) or not 1 <= cp <= 0x10FFFF:
            errs.append(f"codepoint {cp}")
            continue
        if cp in seen:
            errs.append(f"U+{cp:04X} 중복")
        seen.add(cp)
        w, h = g.get("box_w"), g.get("box_h")
        ok = (_is_int(g.get("adv_w")) and 0 <= g["adv_w"] <= 0xFFFFFFFF
              and _is_int(w) and 0 <= w <= MAX_BOX and _is_int(h) and 0 <= h <= MAX_BOX
              and all(_is_int(g.get(k)) and -32768 <= g[k] <= 32767 for k in ("ofs_x", "ofs_y"))
              and isinstance(g.get("bitmap"), str))
        if not ok:
            errs.append(f"U+{cp:04X} 메트릭")
            continue
        n = (w * h * bpp + 7) // 8
        total += n
        enc = g["bitmap"]
        if len(enc) > ((n + 2) // 3) * 4 + 4:
            errs.append(f"U+{cp:04X} base64 길이")
            continue
        try:
            raw = base64.b64decode(enc, validate=True)
        except ValueError:
            raw = None
        if raw is None or len(raw) != n:
            errs.append(f"U+{cp:04X} 비트맵 길이")
    if total > MAX_BITMAP_BYTES:
        errs.append(f"비트맵 합계 {total}")
    return errs


def attach_to_json(raw, capability, bundle=None):
    """서버가 로봇에 보낼 JSON 문자열에 glyph_push를 붙인다.

    tts sentence_start 와 stt 만 다룬다. 그 밖의 메시지·소리(bytes)·이미 붙은 것·실패는 원래 값을 그대로 돌려준다.
    서버가 이모지·문장부호를 정리한 '실제로 나가는 글'을 보므로, 보내기 직전에 부르는 것이 맞다.
    """
    bundle = bundle or _default["bundle"]
    if bundle is None or not isinstance(raw, str) or not raw.startswith("{") or len(raw) > 65536:
        return raw
    if '"tts"' not in raw and '"stt"' not in raw:
        return raw
    try:
        msg = json.loads(raw)
    except ValueError:
        return raw
    if not isinstance(msg, dict) or "glyph_push" in msg:
        return raw
    kind = msg.get("type")
    if not (kind == "stt" or (kind == "tts" and msg.get("state") == "sentence_start")):
        return raw
    try:
        payload = bundle.build_payload(msg.get("text"), capability)
    except Exception:   # 글꼴 문제로 대화가 멈추면 안 된다: 글자만 빠진 채로 보낸다
        return raw
    if not payload:
        return raw
    msg["glyph_push"] = payload
    return json.dumps(msg)


_default = {"bundle": None}


def load(manifest_path, charset_paths=None, preload=((20, 4),)):
    """서버 시작 때 한 번 부른다. 실패하면 None(이후 build_payload는 늘 None)."""
    try:
        _default["bundle"] = GlyphBundle(manifest_path, charset_paths, preload)
    except (OSError, ValueError, KeyError, StopIteration, struct.error):
        _default["bundle"] = None
    return _default["bundle"]


def build_payload(text, capability):
    """load()로 읽은 묶음으로 glyph_push 객체를 만든다. capability = hello의 {features, text_font}."""
    bundle = _default["bundle"]
    return bundle.build_payload(text, capability) if bundle else None
