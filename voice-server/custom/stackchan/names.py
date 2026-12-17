"""사람마다 다른 이름: 소유자 이름표와 로봇 이름·부르는 말. 설정 맨 위 owner·assistant 칸 한 곳에서 읽는다.

    owner:
      name: 소유자            # 목소리 등록 파일의 이름과 같게(말한 사람 이름표 '[소유자]')
    assistant:
      name: 스택찬            # 로봇 이름. 이 이름이 든 말은 로봇에게 한 말로 본다
      call_words: [스택찬]    # 부르는 말. 맞장구 고를 때 말 맨 앞에서 뗀다
      misheard: []            # (골라 씀) 받아쓰기가 부르는 말을 잘못 적은 모양. 맞장구 고를 때 함께 뗀다

- 서버 안에서는 처음 쓸 때 data/.config.yaml(서버 작업 폴더 기준)을 읽는다. 시험은 configure(설정 전체)로 넣는다.
- xiaozhi 모듈을 부르지 않으므로 서버 밖 python으로 시험할 수 있다.
"""
import re

DEFAULT_OWNER = "소유자"
DEFAULT_ASSISTANT = "스택찬"
CONFIG_PATH = "data/.config.yaml"

_state = {}


def configure(config, source="설정"):
    """설정 전체(dict)에서 owner·assistant 칸을 읽는다. 칸이 없으면 기본값."""
    config = config or {}
    owner = config.get("owner") or {}
    assistant = config.get("assistant") or {}
    name = str(assistant.get("name") or DEFAULT_ASSISTANT).strip()
    calls = [str(w).strip() for w in assistant.get("call_words") or [name] if str(w).strip()]
    misheard = [str(w).strip() for w in assistant.get("misheard") or [] if str(w).strip()]
    _state.clear()
    _state.update(owner=str(owner.get("name") or DEFAULT_OWNER).strip(), assistant=name,
                  calls=calls, misheard=misheard, source=source)
    words = sorted(set(calls + [name] + misheard), key=len, reverse=True)   # 긴 것 먼저('스택찬아'가 '스택찬'보다)
    _state["call_re"] = re.compile("^(" + "|".join(re.escape(re.sub(r"\s+", "", w)) for w in words) + ")")


def _load():
    if _state:
        return
    config, source = {}, CONFIG_PATH
    try:
        try:
            import yaml
            with open(CONFIG_PATH, encoding="utf-8") as f:
                config = yaml.safe_load(f) or {}
        except ImportError:
            from ruamel.yaml import YAML
            with open(CONFIG_PATH, encoding="utf-8") as f:
                config = YAML(typ="safe").load(f) or {}
    except Exception as e:
        config, source = {}, f"기본값({CONFIG_PATH} 읽기 실패: {type(e).__name__})"
    configure(config, source)


def summary():
    """기록용 한 줄: 어디서 읽은 어떤 이름인지."""
    _load()
    return (f"소유자 '{_state['owner']}', 로봇 '{_state['assistant']}', 부르는 말 {_state['calls']}"
            f"{', 잘못 적힌 모양 ' + str(len(_state['misheard'])) + '개' if _state['misheard'] else ''} ({_state['source']})")


def owner():
    """소유자 이름표(말한 사람 표시 '[이름표]'와 같다)."""
    _load()
    return _state["owner"]


def assistant():
    """로봇 이름."""
    _load()
    return _state["assistant"]


def call_words():
    """부르는 말 목록."""
    _load()
    return list(_state["calls"])


def addressed(text):
    """로봇 이름이나 부르는 말이 들어 있는 말인가."""
    _load()
    text = text or ""
    return _state["assistant"] in text or any(w in text for w in _state["calls"])


def strip_call(compact):
    """띄어쓰기를 지운 글 맨 앞의 부르는 말(잘못 적힌 모양 포함)을 뗀다."""
    _load()
    return _state["call_re"].sub("", compact)


def josa(word, with_final, without_final):
    """받침에 맞는 조사. josa('소유자', '이', '가') → '가', josa('스택찬', '이', '가') → '이'."""
    last = (word or " ")[-1]
    if "가" <= last <= "힣":
        return with_final if (ord(last) - 0xAC00) % 28 else without_final
    return without_final
