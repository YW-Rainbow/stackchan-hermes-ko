"""용어집 바로잡기(custom/stackchan/terms.py) 시험(서버 없이). 설정은 data/config.example.yaml 을 읽는다.

실행: uv run -q --no-project --with pyyaml python voice-server/tools/test_terms.py
"""
import os
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "custom", "stackchan"))
import names  # noqa: E402
import terms  # noqa: E402

cfg = yaml.safe_load(open(os.path.join(HERE, "..", "data", "config.example.yaml"), encoding="utf-8"))
names.configure(cfg)
llm = cfg["LLM"][cfg["selected_module"]["LLM"]]
terms.configure(llm["terms"], llm["terms_hint"])

bad = 0
for said, want, words in [
    ("엘엘엠 비교해 줘", "LLM 비교해 줘", ["LLM"]),
    ("에이 피 아이 연결이 안 돼", "API 연결이 안 돼", ["API"]),
    ("에이피아이라고 했어", "API라고 했어", ["API"]),
    ("티티에스 목소리 바꿔 줘", "TTS 목소리 바꿔 줘", ["TTS"]),
    ("에이아이 시대", "AI 시대", ["AI"]),
    ("오늘 날씨 어때", "오늘 날씨 어때", []),
    ("베스트에스티티는", "베스트에스티티는", []),   # 한글 낱말 가운데서 시작하면 바꾸지 않는다
]:
    got, changed = terms.fix(said)
    ok = got == want and changed == words
    bad += not ok
    print("OK " if ok else "BAD", said, "->", got, changed)
note = terms.note()
ok = all(w in note for w in ("LLM(대규모 언어 모델)", "AI", "TTS")) and llm["terms_hint"] in note
bad += not ok
print("OK " if ok else "BAD", "두뇌에게 줄 용어 목록", len(note), "글자")
print("실패", bad)
sys.exit(1 if bad else 0)
