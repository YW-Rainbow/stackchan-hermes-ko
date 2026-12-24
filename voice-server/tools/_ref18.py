"""시험(test_barge18·test_multi18·test_rhythm18)이 함께 쓰는 원본 판 맞추기.

- 원본 core 위치: 환경 변수 REF_CORE, 없으면 명령 첫 인수, 그것도 없으면 저장소 맨 위 .reference/core.
- xiaozhi-server 0.9.8 과 0.9.9 를 모두 받는다. 판마다 달라진 이름(tail_bytes, SpeakerIdentification, 대기열 메서드)은
  원본 파일에서 그 정의만 읽어 그대로 쓴다. 새로 흉내 내지 않는다. 원본에 없으면(0.9.8) 넣지 않는다.
- 원본 파일은 읽기만 한다. 고치거나 복사해 두지 않는다.
"""
import ast
import os
import queue
import sys
import threading
import types
import typing

_LOCAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".reference", "core")


def ref_core():
    """원본 core 폴더. 찾지 못하면 안내하고 끝낸다(종료 코드 2)."""
    ref = os.environ.get("REF_CORE") or (sys.argv[1] if len(sys.argv) > 1 else "") or _LOCAL
    if not os.path.isfile(os.path.join(ref, "handle", "receiveAudioHandle.py")):
        print("원본 core 를 찾지 못함: REF_CORE=<xiaozhi-server 0.9.8 또는 0.9.9 의 core 폴더> 로 알려 주세요.")
        sys.exit(2)
    return os.path.abspath(ref)


def _defs(path, names):
    """원본 파일에서 이름이 맞는 최상위 정의(함수·클래스·대입)의 소스만 꺼낸다. 없는 이름은 뺀다."""
    if not os.path.isfile(path):
        return {}
    src = open(path, encoding="utf-8").read()
    out = {}
    for node in ast.parse(src).body:
        name = getattr(node, "name", None)
        if name is None and isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
        if name in names:
            out[name] = ast.get_source_segment(src, node)
    return out


def _methods(path, cls, names):
    src = open(path, encoding="utf-8").read()
    for node in ast.parse(src).body:
        if isinstance(node, ast.ClassDef) and node.name == cls:
            return [n for n in node.body if getattr(n, "name", None) in names], src
    return [], src


def _run(code, extra=None):
    ns = {"queue": queue, "threading": threading, **{k: getattr(typing, k) for k in typing.__all__}}
    ns.update(extra or {})
    exec(compile(code, "<원본에서 읽음>", "exec"), ns)
    return ns


def is_099(ref):
    """0.9.9 처럼 listen start 에서 대기열(asr_audio_queue)을 따로 비우는 판인가."""
    return "discard_queued_audio" in open(os.path.join(ref, "handle", "textHandler", "listenMessageHandler.py"),
                                          encoding="utf-8").read()


def util_extra(ref, noop):
    """core.utils.util 가짜에 더할 이름: 0.9.9 의 audio_to_conn_data(소리 보내기는 시험 밖)와 원본 tail_bytes."""
    found = _defs(os.path.join(ref, "utils", "util.py"), {"tail_bytes"})
    extra = {k: v for k, v in _run("\n\n".join(found.values())).items() if k in found} if found else {}
    if "audio_to_conn_data" in open(os.path.join(ref, "handle", "receiveAudioHandle.py"), encoding="utf-8").read():
        extra["audio_to_conn_data"] = noop
    return extra


def install_voiceprint(ref, module):
    """0.9.9 의 core.utils.voiceprint_provider 에서 SpeakerIdentification 만 원본 정의로 올린다(서버 연결 부분은 읽지 않는다)."""
    found = _defs(os.path.join(ref, "utils", "voiceprint_provider.py"), {"SpeakerIdentification"})
    if found:
        module("core.utils.voiceprint_provider", SpeakerIdentification=_run(found["SpeakerIdentification"])["SpeakerIdentification"])


_QUEUE = ("_enqueue_audio_frame", "_mark_asr_ready", "discard_queued_audio", "mark_pending_voice_stop")


def queue_mixin(ref):
    """원본 ConnectionHandler 의 대기열 메서드를 그대로 붙인 클래스. 0.9.8 처럼 없으면 빈 클래스."""
    path = os.path.join(ref, "connection.py")
    nodes, src = _methods(path, "ConnectionHandler", _QUEUE)
    if not nodes:
        return type("NoQueue", (), {"queue_init": lambda self: None})
    consts = _defs(path, {"PENDING_AUDIO_MAX_BYTES", "TAG"})
    body = "\n".join(consts.values()) + "\nclass RefQueue:\n" + "\n".join(
        "\n".join("    " + line for line in ast.get_source_segment(src, n, padded=True).splitlines()) for n in nodes)
    cls = _run(body, {"__name__": "core.connection"})["RefQueue"]

    def queue_init(self):   # 원본 __init__ 의 같은 칸 초기값
        self.asr_audio_queue, self._asr_ready = queue.Queue(), True
        self._pending_audio_bytes, self._pending_audio_lock, self._pending_voice_stop = 0, threading.Lock(), False

    cls.queue_init = queue_init
    return cls


def queued(conn):
    """대기열에 남은 프레임(꺼내지 않고 본다). 대기열이 없는 판이면 빈 목록."""
    q = getattr(conn, "asr_audio_queue", None)
    return list(q.queue) if q is not None else []


def submit(record):
    """원본 conn.executor.submit 자리: 0.9.9 는 chat 에 depth·speaker 를 더 넘긴다. 받은 글만 적는다."""
    return types.SimpleNamespace(submit=lambda fn, text, *a, **k: record(text))
