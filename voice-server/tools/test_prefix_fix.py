#!/usr/bin/env python3
"""맨 앞 부르는 말 보정(custom/stackchan/prefix_fix.py)을 서버 없이 시험한다. 설정은 data/config.example.yaml 의 ASR 칸을 읽는다.

  uv run -q --no-project --with pyyaml python voice-server/tools/test_prefix_fix.py
"""
import importlib.util
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("prefix_fix", HERE / "custom/stackchan/prefix_fix.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

cfg = yaml.safe_load((HERE / "data/config.example.yaml").read_text(encoding="utf-8"))
conf = cfg["ASR"][cfg["selected_module"]["ASR"]].get("fix_prefix")
fixer = mod.PrefixFixer(conf)
TO = conf["to"]   # 바른 부르는 말(설정 fix_prefix.to)
W = conf["wrong"]  # 잘못 적힌 모양(설정 fix_prefix.wrong)

CASES = [  # (받아 적은 글, 기대값). 앞 6개는 고칠 말, 나머지는 고치면 안 되는 말
    (f"{W[0]} 안녕.", f"{TO} 안녕."),
    (f"{W[1]} 안녕.", f"{TO} 안녕."),
    (f"그래{W[0]} 너 생각보다", f"그래 {TO} 너 생각보다"),
    (f"안녕 {W[2]} 내가", f"안녕 {TO} 내가"),
    (f"{W[1]} 오늘 날씨", f"{TO} 오늘 날씨"),
    (" ".join(W[0]), TO),   # 글자 사이 띄어쓰기
    (f"{TO} 안녕.", f"{TO} 안녕."),
    (f"안녕 {TO}", f"안녕 {TO}"),
    (f"{W[0]}이라는 로봇 알아?", f"{W[0]}이라는 로봇 알아?"),
    ("무슨 소리야", "무슨 소리야"),
    ("아니야 그냥", "아니야 그냥"),
    (f"내가 {W[0]} 하고 불렀어", f"내가 {W[0]} 하고 불렀어"),
    ("", ""),
]

fail = 0
for src, want in CASES:
    got, note = fixer.fix(src)
    ok = got == want
    fail += not ok
    print(f"{'OK ' if ok else 'BAD'} {src!r} -> {got!r}" + (f"  ({note})" if note else ""))
off = mod.PrefixFixer(None)
off_ok = off.fix(f"{W[0]} 안녕.") == (f"{W[0]} 안녕.", None)
fail += not off_ok
print(f"\n{len(CASES) - (fail - (not off_ok))}/{len(CASES)} 통과, 설정 칸 없음 → 꺼짐 {'확인' if off_ok else '실패'}")
sys.exit(1 if fail else 0)
