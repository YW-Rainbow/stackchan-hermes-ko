"""맞장구 고르기: 받아쓴 말을 보고 그 말에 맞는 맞장구를 고른다(모델 없음, 글자 비교만).

설정 LLM.Hermes.filler_rules(위에서부터 먼저 맞는 것):
  - {name: 인사, match: "<정규식>", unless: "<정규식>", say: []}          # say 가 비면 맞장구 없이 바로 답
  - {name: 조회, match: "...", say: ["네 확인해 볼게요.", "잠시만요."]}    # 여럿이면 직전과 다른 것
맞는 규칙이 없으면 원래 맞장구 목록(fillers)에서 무작위. 비교는 띄어쓰기·문장부호를 지우고, 앞의 부르는 말(설정 assistant.call_words)을 뗀 글로 한다
(받아쓰기가 '날 씨'처럼 띄어 적는다). 시험: tools/test_fillers.py
"""
import random
import re

_rules = []
try:  # 부르는 말(설정 assistant 칸). 서버 안은 core.stackchan, 시험은 같은 폴더에서 읽는다
    from . import names
except ImportError:
    import names


def configure(rules, log=None):
    _rules.clear()
    for r in rules or []:
        try:
            _rules.append({"name": r.get("name", "?"), "match": re.compile(r["match"]),
                           "unless": re.compile(r["unless"]) if r.get("unless") else None,
                           "max_len": int(r.get("max_len") or 0),
                           "no_question": bool(r.get("no_question")),   # 물음표로 끝난 말에는 쓰지 않음('노래?'에 '아 그랬어요?'로 받지 않게)
                           "say": list(r.get("say") or []),
                           "reply": list(r.get("reply") or []), "reply_other": list(r.get("reply_other") or [])})
        except Exception as e:
            if log:
                log(f"맞장구 규칙 건너뜀({r.get('name')}): {type(e).__name__}: {e}")
    return len(_rules)


def norm(said):
    s = re.sub(r"[\s.,!?~…·'\"]+", "", said or "")
    return names.strip_call(s) or s


def _rule(said):
    s = norm(said)
    asked = (said or "").strip().endswith("?")
    for r in _rules:
        if r["max_len"] and len(s) > r["max_len"]:
            continue
        if r["no_question"] and asked:
            continue
        if r["match"].search(s) and not (r["unless"] and r["unless"].search(s)):
            return r
    return None


def classify(said):
    """(규칙 이름, 맞장구 후보 목록) 또는 (None, None)."""
    r = _rule(said)
    return (r["name"], r["say"]) if r else (None, None)


def local_reply(said, owner=True):
    """두뇌 없이 서버가 바로 답할 말(인사만 한 말 등) 또는 None. reply 가 있는 규칙만."""
    r = _rule(said)
    if not r or not r["reply"]:
        return None
    pool = r["reply"] if owner or not r["reply_other"] else r["reply_other"]
    return random.choice(pool)


_last = {}


def pick(said, fallback, last=None):
    """(규칙 이름, 맞장구 또는 '' = 맞장구 없음). 규칙이 없으면 fallback 목록에서 무작위."""
    name, say = classify(said)
    if name is None:
        name, say = "기본", list(fallback or [])
    if not say:
        return name, ""
    choices = [x for x in say if x != _last.get("x")] or say
    _last["x"] = random.choice(choices)
    return name, _last["x"]
