"""문지기: 소유자 목소리가 아닌 말은 가벼운 것만 두뇌(Hermes)로 보내고, 나머지는 미리 녹음한 안내로 답한다.

- 소유자 목소리면 아무것도 묻지 않고 통과시킨다(지연 없음).
- 다른 사람 말은 빠른 결정 모델에 "가벼운 질문인가"만 묻는다. 주소·모델·질문 문구·기준값은 설정에서만 정한다.
- 소유자가 여는 말을 하면 모두에게 열린다. 닫는 말을 할 때까지 유지하고, 잊어도 정한 시간(open_hours) 뒤 저절로 닫힌다.
  여는 말(open_phrases)이 설정에 없으면 열리지 않는다. 닫는 낱말(close_word)이 비면 그 규칙은 쓰지 않는다.
- 열린 상태는 서버 메모리에만 있다. 로봇 연결이 끊겨도 유지되고, 서버를 다시 시작하면 닫힌다.
- 목소리 점수가 애매한 말은 두뇌로 보내지 않고 "다시 한번 말씀해 주시겠어요?"로 되묻는다. 연달아 또 애매하면 되묻지 않고
  다른 사람으로 다룬다. 모두에게 열려 있는 동안에는 되묻지 않는다.
- 결정 모델이 답하지 못하면 닫힌 쪽(안내 문장)으로 처리한다.
- 목소리 판정은 틀릴 수 있다. 편의용 통제이지 자물쇠가 아니다.
"""
import http.client
import json
import os
import random
import re
import threading
import time
from urllib.parse import urlparse

try:  # 서버 안(core.stackchan)·시험(stackchan 꾸러미) 모두 같은 폴더의 names
    from . import names
except ImportError:
    import names


_open_until = [0.0]   # 이 시각(time.monotonic)까지 모두에게 열림. 연결·대화와 상관없이 서버 하나에 값 하나


def _norm(text):
    return re.sub(r"[\W_]+", "", text or "")


def _rule(phrase):
    """여닫는 말 하나 → 낱말 목록. 낱말이 이 순서로 들어 있으면 맞는 것으로 본다(사이에 다른 말이 있어도 된다).
    '권한을 열어'처럼 붙은 말만 찾으면 '권한을 모두에게 열어 봐'를 놓친다."""
    return [w for w in (_norm(x) for x in str(phrase or "").split()) if w]


def _rules(phrases):
    """설정의 여닫는 말 목록 → 규칙 목록. 빈 규칙은 버린다. 목록 대신 글 하나를 적어도 한 줄로 본다
    (글자마다 규칙이 되어 아무 말에나 열리는 일을 막는다)."""
    if isinstance(phrases, str):
        phrases = [phrases]
    if not isinstance(phrases, (list, tuple)):
        return []
    return [r for r in (_rule(p) for p in phrases) if r]


def _has(said, rule):
    pos = 0
    for w in rule:
        i = said.find(w, pos)
        if i < 0:
            return False
        pos = i + len(w)
    return bool(rule)


class Gate:
    def __init__(self, config, log=None):
        config = config or {}
        self.log = log
        self.owner = config.get("owner") or names.owner()   # 소유자 이름표(설정 맨 위 owner.name)
        self.refusals = list(config.get("refusals") or [])
        self.retries = list(config.get("retries") or [])   # 목소리 점수가 애매할 때 되묻는 말
        self._unsure = {}       # session_id -> 연달아 애매했던 횟수
        self.threshold = float(config.get("threshold", 0.5))
        self.instructions = config.get("instructions") or ""
        self.model = config.get("model")
        self.timeout = float(config.get("timeout", 4.0))
        self.open_phrases = _rules(config.get("open_phrases"))
        self.close_phrases = _rules(config.get("close_phrases"))
        self.close_word = _norm(config.get("close_word") or "")
        self.open_reply = config.get("open_reply")
        self.close_reply = config.get("close_reply")
        self.open_seconds = float(config.get("open_hours", 3)) * 3600
        self.key = os.environ.get(config.get("key_env") or "", "")
        url = config.get("url") or os.environ.get(config.get("url_env") or "", "")
        if url and config.get("path"):
            url = url.rstrip("/") + config["path"]
        self.url = urlparse(url)
        self.enabled = bool(self.owner and self.refusals and self.url.hostname and self.model and self.key)
        self._conn = None
        self._lock = threading.Lock()
        self._last_refusal = None

    def _say(self, text):
        if self.log:
            self.log(text)

    def light_probability(self, text):
        """가벼운 질문일 확률(0~1). 결정 모델이 답하지 못하면 None."""
        body = json.dumps(
            {"model": self.model, "state": text,
             "questions": {"light": {"type": "noul", "instructions": self.instructions}}},
            ensure_ascii=False,
        ).encode()
        headers = {"api-key": self.key, "Content-Type": "application/json"}
        with self._lock:
            for attempt in range(2):   # 끊긴 연결이면 한 번만 새로 연결
                try:
                    if self._conn is None:
                        self._conn = http.client.HTTPSConnection(self.url.hostname, timeout=self.timeout)
                    self._conn.request("POST", self.url.path, body, headers)
                    r = self._conn.getresponse()
                    data = json.loads(r.read())
                    if r.status != 200:
                        self._say(f"문지기 결정 모델 오류: HTTP {r.status}")
                        return None
                    return float(data["answers"]["light"]["noul"])
                except (OSError, http.client.HTTPException, ValueError, KeyError) as e:
                    self._conn = None
                    if attempt == 1:
                        self._say(f"문지기 결정 모델 연결 실패: {type(e).__name__}")
        return None

    def warm_up(self):
        """첫 연결(약 1초)을 미리 해 둔다."""
        try:
            self.light_probability("안녕")
        except Exception:
            pass

    def _opens(self, said):
        """_norm 한 글이 여는 말인가. 여는 말이 설정에 없으면 늘 False."""
        return bool(self.open_phrases) and any(_has(said, p) for p in self.open_phrases)

    def _closes(self, said):
        """_norm 한 글이 닫는 말인가. 닫기는 안전한 쪽이라 close_word 로 끝나기만 해도 닫는다.
        받아쓰기가 닫는 말을 자주 잘못 적어도 닫히게 하려는 것이다. 열기는 _opens 가 정확히 본다."""
        if any(_has(said, p) for p in self.close_phrases):
            return True
        return bool(self.close_word) and said.endswith(self.close_word)

    def is_toggle(self, text):
        """여닫는 말(open_phrases·close_phrases·close_word)에 해당하는 말인가. 설정이 비어 있으면 늘 False.
        짧은 대답 이어받기에서 이런 말을 빼려는 용도라 close_word 는 말 끝이 아니어도 들어 있으면 해당한다."""
        said = _norm(text)
        if not said:
            return False
        return self._opens(said) or self._closes(said) or (bool(self.close_word) and self.close_word in said)

    def check(self, session_id, label, text, unsure=False):
        """(두뇌로 보낼지, 보내지 않을 때 대신 할 말, 기록용 설명)을 돌려준다.

        unsure: 목소리 점수가 애매한 구간에 든 말인지(speaker.in_unsure_band).
        """
        if not self.enabled:
            return True, None, "문지기 꺼짐"
        said = _norm(text)
        streak = self._unsure.pop(session_id, 0) + 1   # 연달아 애매했던 횟수
        if not unsure:
            streak = 0                                 # 분명한 판정이 나오면 처음부터 다시 센다
        if label == self.owner:
            if self._opens(said):
                _open_until[0] = time.monotonic() + self.open_seconds
                # 답 문장이 있으면 두뇌를 부르지 않고 그 문장으로 답한다
                return not self.open_reply, self.open_reply, f"{self.owner}: 모두에게 엶({self.open_seconds / 3600:g}시간 뒤 저절로 닫힘)"
            if self._closes(said):
                _open_until[0] = 0.0
                return not self.close_reply, self.close_reply, f"{self.owner}: 다시 닫음"
            return True, None, self.owner
        left = _open_until[0] - time.monotonic()
        if left > 0:
            return True, None, f"모두에게 열림(남은 시간 {left / 60:.0f}분)"
        # 가벼운 말이면 목소리가 애매해도 되묻지 않고 바로 답한다. 목소리가 늘 애매 구간에 드는 사람이
        # 인사에도 되묻기만 듣지 않게 하려는 것이다. 되묻기는 개인 정보가 걸린 말에만.
        start = time.time()
        p = self.light_probability(text)
        took = time.time() - start
        if p is not None and p >= self.threshold:
            again = "또 애매해 다른 사람으로 다룸, " if streak > 1 else ("목소리 애매, " if unsure else "")
            return True, None, f"{again}가벼운 질문 {p:.2f} ({took:.2f}초)"
        if unsure and self.retries:
            if len(self._unsure) > 500:
                self._unsure.clear()
            self._unsure[session_id] = streak
            if streak == 1:
                return False, random.choice(self.retries), "목소리 애매: 다시 여쭘(가벼운 말 아님)"
        choices = [r for r in self.refusals if r != self._last_refusal] or self.refusals
        self._last_refusal = random.choice(choices)
        shown = "응답 없음" if p is None else f"{p:.2f}"
        again = "또 애매해 다른 사람으로 다룸, " if streak > 1 else ""
        return False, self._last_refusal, f"{again}안내로 답함 {shown} ({took:.2f}초)"

