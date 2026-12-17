"""두뇌 답 조각의 'a.m.'·'p.m.' 바꾸기 시험(custom/llm/hermes/hermes.py 의 _speakable, xiaozhi 없이 그 부분만 읽어 돌린다).

실행: python3 voice-server/tools/test_speakable.py
"""
import os
import re
import sys

src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "custom", "llm", "hermes", "hermes.py"),
           encoding="utf-8").read()
ns = {"re": re}
exec(src[src.index("_AMPM_END ="):src.index("\ndef _with_photo_note")], ns)


class F(str):   # 맞장구 조각 대신
    pass


bad = 0
for chunks, exp in [
    (["The library opens at 9 a", ".m. and the park closes at 8:30 p.", "m.", " The bus leaves at 7 a.m. and 6 p.m."],
     "The library opens at 9 AM and the park closes at 8:30 PM. The bus leaves at 7 AM and 6 PM."),
    (["I have a", " cat. Call me at 3 P.M.!"], "I have a cat. Call me at 3 PM!"),
    (["오전 9시부터 ", "도서관이 열려요."], "오전 9시부터 도서관이 열려요."),
    ([F("Okay. "), "It is 10 a. m. now."], "Okay. It is 10 AM now."),
]:
    got = "".join(ns["_speakable"](chunks, F))
    ok = got == exp
    bad += not ok
    print("OK " if ok else "BAD", got)
print("실패", bad)
sys.exit(1 if bad else 0)
