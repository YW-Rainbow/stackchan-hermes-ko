"""custom/stackchan/glyphs.py 서버 밖 시험: 빠지는 글자만 고르는지, 규칙을 지키는지, 비트맵을 PNG로 그려 본다.

uv run -q --no-project --with pillow --with numpy python \
    voice-server/tools/glyphs_check.py voice-server/models/fonts/noto-v1-full/manifest.json OUT.png ['문장']
"""
import importlib.util
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("glyphs", HERE / "custom/stackchan/glyphs.py")
G = importlib.util.module_from_spec(spec)
spec.loader.exec_module(G)

CAP = {"features": {"mcp": True, "glyph_push": True},
       "text_font": {"bundle": "noto-v1", "charset": "common", "size": 20, "bpp": 4}}


def render(text, bundle, payload, out_png, scale=4):
    """로봇처럼 글자를 이어 그린다: common에 있는 글자는 회색, 서버가 보낸 글자는 검정, 빠진 글자는 빨간 칸."""
    from PIL import Image
    import base64
    pushed = {g["codepoint"]: g for g in (payload or {}).get("glyphs", [])}
    installed = bundle.charsets["common"]
    line_h, base = 31, 11            # 기기 common 20_4 글꼴의 line_height·base_line
    width = sum(((pushed.get(ord(c)) or bundle.glyph(ord(c), 20, 4) or {"adv_w": 160})["adv_w"] + 15) // 16
                for c in text) + 8
    img = Image.new("RGB", (width, line_h + 8), "white")
    x = 4
    for c in text:
        cp = ord(c)
        g = pushed.get(cp) or (bundle.glyph(cp, 20, 4) if cp in installed else None)
        if g is None:
            for yy in range(4, 4 + line_h):
                img.putpixel((x, yy), (230, 0, 0))
            x += 10
            continue
        raw = base64.b64decode(g["bitmap"])
        color = (0, 0, 0) if cp in pushed else (140, 140, 140)
        top = 4 + line_h - base - g["ofs_y"] - g["box_h"]
        for i in range(g["box_w"] * g["box_h"]):
            byte = raw[i // 2]
            a = (byte >> 4) if i % 2 == 0 else (byte & 0xF)   # 4bpp, 앞 화소가 위쪽 4비트
            if a:
                px, py = x + g["ofs_x"] + i % g["box_w"], top + i // g["box_w"]
                k = a / 15
                img.putpixel((px, py), tuple(int(255 - (255 - v) * k) for v in color))
        x += (g["adv_w"] + 15) // 16
    img.resize((img.width * scale, img.height * scale), Image.NEAREST).save(out_png)


def main():
    manifest, out_png = sys.argv[1], sys.argv[2]
    text = sys.argv[3] if len(sys.argv) > 3 else "오늘은 맑고 바람이 선선해요 겉옷을 챙기세요"
    t = time.perf_counter()
    bundle = G.load(manifest)
    print(f"load {time.perf_counter() - t:.2f}s profiles={sorted(bundle.profiles)}")
    t = time.perf_counter()
    payload = G.build_payload(text, CAP)
    print(f"build {1000 * (time.perf_counter() - t):.1f}ms")
    want = [c for c in dict.fromkeys(text) if ord(c) not in bundle.charsets["common"] and ord(c) >= 0x20]
    got = [chr(g["codepoint"]) for g in payload["glyphs"]] if payload else []
    print("빠지는 글자:", want, "보낸 글자:", got, "같음" if want == got else "다름!")
    print("검증:", G.validate_payload(payload, CAP["text_font"]) or "통과")
    size = len(json.dumps({"type": "tts", "state": "sentence_start", "text": text, "glyph_push": payload}))
    print("메시지 크기(bytes):", size)
    for g in (payload or {}).get("glyphs", []):
        print({k: v for k, v in g.items() if k != "bitmap"}, "bitmap", len(g["bitmap"]), "b64")
    # 거절해야 하는 경우들
    off = dict(CAP, features={"glyph_push": False})
    other = dict(CAP, text_font=dict(CAP["text_font"], bundle="noto-v2"))
    size30 = dict(CAP, text_font=dict(CAP["text_font"], size=30))
    print("glyph_push 꺼짐:", G.build_payload(text, off), "| 다른 bundle:", G.build_payload(text, other),
          "| 없는 프로필(30_4):", G.build_payload(text, size30), "| 모두 있는 글:",
          G.build_payload("안녕하세요", CAP))
    many = "".join(chr(c) for c in range(0xAC00, 0xD7A4))   # 한글 음절 전체 11172자
    big = G.build_payload(many, CAP)
    total = sum((g["box_w"] * g["box_h"] * 4 + 7) // 8 for g in big["glyphs"])
    print("상한:", len(big["glyphs"]), "글자", total, "bytes", G.validate_payload(big, CAP["text_font"]) or "통과")
    raw = json.dumps({"type": "tts", "state": "sentence_start", "text": text, "session_id": "s"})
    print("attach tts:", "glyph_push" in json.loads(G.attach_to_json(raw, CAP)),
          "| stop 그대로:", G.attach_to_json('{"type": "tts", "state": "stop"}', CAP) == '{"type": "tts", "state": "stop"}',
          "| stt:", "glyph_push" in json.loads(G.attach_to_json(json.dumps({"type": "stt", "text": text}), CAP)),
          "| bytes 그대로:", G.attach_to_json(b"\x00", CAP) == b"\x00")
    render(text, bundle, payload, out_png)
    render(text, bundle, None, out_png.replace(".png", "-before.png"))
    print("PNG:", out_png)


if __name__ == "__main__":
    main()
