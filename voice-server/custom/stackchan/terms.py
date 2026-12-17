"""소유자 용어집: 받아쓰기가 한글 소리로 적은 영어 용어를 바로잡고, 두뇌에게 용어 목록을 알려 준다.

받아쓰기는 한국어로 고정돼 있어(짧은 말이 다른 언어로 적히지 않게) 'API'를 '에이피아이'처럼 한글 소리로 적는다.
설정 LLM.Hermes.terms 한 곳에서 읽는다:
  - word: 바로잡을 표기, meaning: 두뇌에게 알려 줄 뜻(없어도 됨)
  - heard: 받아쓰기가 적는 모양. 낱말 사이 띄어쓰기는 상관없다. 서버가 바로 바꾼다.
    두 글자 이하로 짧게 깨진 모양은 다른 말일 수 있어 쓰지 않는다(두뇌가 흐름으로 짐작).
"""
import re

try:  # 소유자 이름표(설정 맨 위 owner.name)
    from . import names as _names
except ImportError:
    import names as _names

_rules = []      # (정규식, 바꿀 말)
_note = ""       # 두뇌 지시문 끝에 붙일 용어 목록


def configure(terms, guess_hint=""):
    global _note
    _rules.clear()
    names = []
    for t in terms or []:
        word = str(t.get("word", "")).strip()
        if not word:
            continue
        names.append(f"{word}({t['meaning']})" if t.get("meaning") else word)
        for h in t.get("heard") or []:
            letters = [c for c in str(h) if not c.isspace()]
            if len(letters) < 3:
                continue
            # 글자 사이 띄어쓰기를 허용한다('에이 피 아이'). 한글 낱말 중간에서 시작하면 바꾸지 않는다.
            # 뒤는 막지 않는다: '에이피아이라고'처럼 조사가 바로 붙는다
            pat = r"(?<![가-힣])" + r"\s*".join(re.escape(c) for c in letters)
            _rules.append((re.compile(pat), word))
    _rules.sort(key=lambda r: -len(r[0].pattern))   # 긴 모양 먼저('오픈 에이피아이' > '에이피아이')
    _note = (f"{_names.owner()}{_names.josa(_names.owner(), '이', '가')} 자주 쓰는 용어: " + ", ".join(names) + ". " + guess_hint).strip() if names else ""


def fix(text):
    """받아쓴 말에서 용어를 바로잡는다. (새 글, 바꾼 것 목록)."""
    if not isinstance(text, str) or not _rules:
        return text, []
    changed = []
    for pat, word in _rules:
        new = pat.sub(word, text)
        if new != text:
            changed.append(word)
            text = new
    return text, changed


def note():
    return _note
