"""받아 적은 글의 '맨 앞' 부르는 말만 바로잡는다(로봇 마이크에서 부르는 말이 비슷한 다른 말로 적히는 것).

- 고칠 목록은 설정(data/.config.yaml의 ASR 항목 fix_prefix 칸)에서만 읽는다. 칸이 없으면 아무것도 하지 않는다.
    fix_prefix:
      to: 스택찬                 # 바른 말
      wrong: [스택짠, 스댁찬]    # 맨 앞에서만 고칠 오인식
      lead: [안녕, 그래]         # 부르는 말 앞에 올 수 있는 말(그대로 두고 뒤만 고친다)
- 문장 중간에 오인식과 같은 말이 나와도 건드리지 않는다. 오인식 뒤에는 띄어쓰기·문장부호·글 끝만 올 수 있다.
- 받아쓰기가 글자 사이에 띄어쓰기를 끼워 넣는 일('스 택짠')이 있어 글자 사이 공백은 무시한다.
- xiaozhi 모듈을 부르지 않으므로 서버 밖 python으로 시험할 수 있다(tools/test_prefix_fix.py).
"""
import re


def _loose(word):
    """글자 사이 공백을 허용하는 정규식 조각."""
    return r"\s*".join(re.escape(ch) for ch in word if not ch.isspace())


class PrefixFixer:
    def __init__(self, conf):
        conf = conf or {}
        self.to = str(conf.get("to") or "").strip()
        wrong = sorted({str(w).strip() for w in conf.get("wrong") or [] if str(w).strip()}, key=len, reverse=True)
        lead = sorted({str(w).strip() for w in conf.get("lead") or [] if str(w).strip()}, key=len, reverse=True)
        self.enabled = bool(self.to and wrong)
        if not self.enabled:
            return
        lead_part = f"(?P<lead>(?:{'|'.join(_loose(w) for w in lead)})[\\s,]*)?" if lead else "(?P<lead>)"
        self.pattern = re.compile(
            rf"^(?P<pre>\s*){lead_part}(?P<wrong>{'|'.join(_loose(w) for w in wrong)})(?=[\s,.!?~…]|$)"
        )

    def fix(self, text):
        """(고친 글, 바뀐 앞부분 설명 또는 None)."""
        if not self.enabled or not isinstance(text, str) or not text:
            return text, None
        m = self.pattern.match(text)
        if not m:
            return text, None
        lead = (m.group("lead") or "").strip().rstrip(",").strip()
        head = f"{lead} {self.to}" if lead else self.to
        wrong = m.group("wrong")
        if re.sub(r"\s", "", wrong) == self.to:
            return text, None
        return head + text[m.end():], f"{wrong} → {self.to}"
