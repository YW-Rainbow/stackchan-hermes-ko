"""타입캐스트(REST)로 말한다. 목소리·모델·감정·문장 뒤 쉼은 설정에서 고르고, 키는 환경 변수로 받는다.

- 키는 Hermes의 .env 한 곳에만 둔다(TYPECAST_API_KEY). docker-compose.yml이 그 값만 넘긴다. 변수 이름은 key_env로 바꿀 수 있다.
- 감정 emotion: smart면 앞사람 말(conn.dialogue의 마지막 user 말, 이름표 "[…] "는 뗌)을 보고 타입캐스트가 말투를 고른다.
  happy 같은 이름이면 그 감정(preset)으로, 비우면 감정 지시 없이.
- 소리는 WAV로 받아 받은 표본화율 그대로 문장 끝에 '완전 무음'을 붙인다(서버가 pydub로 기기 표본화율에 맞춘다).
- 무료 크레딧이 모자라거나(402) 막히면(429·5xx·연결 오류) 설정 fallback 블록의 말하기(예: azure)로 같은 글을 말한다.
  말이 끊기지 않게 하려는 것. 경고는 오류 종류마다 한 번만 남긴다.
- 문장 하나에 호출 한 번. 연결은 계속 열어 두어 문장마다 새로 연결하지 않는다.
"""
import io
import os
import re
import wave

import requests

from config.logger import setup_logging
from core.providers.tts.base import TTSProviderBase
from core.utils import tts as tts_factory

TAG = __name__
logger = setup_logging()

API_URL = "https://api.typecast.ai/v1/text-to-speech"
USER_AGENT = "typecast-direct/1 requests typecast-integration/1 (source=api-docs; generated_by=claude-code)"
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿️‍]")
LABEL = re.compile(r"^\s*\[[^\]]*\]\s*")  # 두뇌 연결이 붙이는 "[소유자] " 같은 이름표
_session = requests.Session()


class _Retryable(Exception):
    """대신 말하기로 넘길 오류. kind는 경고를 한 번만 남기는 데 쓴다."""

    def __init__(self, kind, message):
        super().__init__(message)
        self.kind = kind


def _wav_parts(wav_bytes):
    """WAV 응답에서 (채널 수, 표본 크기, 표본화율, 소리 데이터)를 꺼낸다. 길이 칸이 비어도 되게 직접 읽는다."""
    if wav_bytes[:4] != b"RIFF" or wav_bytes[8:12] != b"WAVE":
        raise Exception("타입캐스트 응답이 WAV가 아님")
    fmt, pos = None, 12
    while pos + 8 <= len(wav_bytes):
        name = wav_bytes[pos:pos + 4]
        size = int.from_bytes(wav_bytes[pos + 4:pos + 8], "little")
        if name == b"fmt ":
            f = wav_bytes[pos + 8:pos + 24]
            fmt = (int.from_bytes(f[2:4], "little"), int.from_bytes(f[14:16], "little") // 8,
                   int.from_bytes(f[4:8], "little"))
        elif name == b"data":
            if not fmt:
                break
            return fmt + (wav_bytes[pos + 8:],)
        pos += 8 + size + (size & 1)
    raise Exception("타입캐스트 응답에 소리 형식·데이터가 없음")


def _wav(channels, width, rate, pcm):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def _previous_text(conn):
    """대화의 마지막 user 말(이름표 뗌). 없으면 None. 서버 Message는 role·content 속성을 가진다."""
    dialogue = getattr(getattr(conn, "dialogue", None), "dialogue", None) or []
    for msg in reversed(dialogue):
        role = msg.get("role") if isinstance(msg, dict) else getattr(msg, "role", None)
        if role != "user":
            continue
        content = msg.get("content") if isinstance(msg, dict) else getattr(msg, "content", None)
        text = LABEL.sub("", content).strip() if isinstance(content, str) else ""
        return text or None
    return None


class TTSProvider(TTSProviderBase):
    def __init__(self, config, delete_audio_file):
        super().__init__(config, delete_audio_file)
        self.audio_file_type = "wav"
        self.voice_id = config["voice_id"]
        self.model = config.get("model", "ssfm-v31")
        self.language = config.get("language", "kor")
        self.emotion = (config.get("emotion") or "").strip()
        self.emotion_intensity = config.get("emotion_intensity")
        self.audio_tempo = config.get("audio_tempo")
        self.audio_pitch = config.get("audio_pitch")
        self.pause_ms = int(config.get("pause_ms", 0))
        self.seed = config.get("seed")   # 같은 seed면 억양이 거의 같게 나온다(짧은 '음...' 말꼬리 고정용)
        self.api_key = os.environ.get(config.get("key_env", "TYPECAST_API_KEY"), "")
        self.fallback = None
        if config.get("fallback"):
            fb_cfg = dict(config["fallback"])
            self.fallback = tts_factory.create_instance(fb_cfg["type"], fb_cfg, delete_audio_file)
        self._warned = set()
        if not self.api_key:
            logger.bind(tag=TAG).error("타입캐스트 키가 없음: Hermes .env의 TYPECAST_API_KEY와 compose의 environment를 확인")

    def _body(self, text):
        output = {"audio_format": "wav"}
        if self.audio_tempo is not None:
            output["audio_tempo"] = self.audio_tempo
        if self.audio_pitch is not None:
            output["audio_pitch"] = self.audio_pitch
        body = {"voice_id": self.voice_id, "text": text, "model": self.model,
                "language": self.language, "output": output}
        if self.seed is not None:
            body["seed"] = self.seed
        if self.emotion == "smart":
            prompt = {"emotion_type": "smart"}
            prev = _previous_text(self.conn) if self.conn is not None else None
            if prev:
                prompt["previous_text"] = prev
            body["prompt"] = prompt
        elif self.emotion:
            prompt = {"emotion_type": "preset", "emotion_preset": self.emotion}
            if self.emotion_intensity is not None:
                prompt["emotion_intensity"] = self.emotion_intensity
            body["prompt"] = prompt
        return body

    def _call(self, text):
        try:
            r = _session.post(API_URL, json=self._body(text), timeout=self.tts_timeout, headers={
                "X-API-KEY": self.api_key,
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
            })
        except requests.RequestException as e:
            raise _Retryable("연결", f"타입캐스트 연결 오류: {e}") from e
        if r.status_code == 200:
            return r.content
        message = f"타입캐스트 TTS {r.status_code}: {r.text[:200]}"
        # 키 오류(401·403)·요청 오류(400)도 넘긴다: 로봇이 말을 못 하고 멈추는 것보다 대신 말할 목소리로라도 말하는 편이 낫다
        raise _Retryable(str(r.status_code) if r.status_code < 500 else "5xx", message)

    async def text_to_speak(self, text, output_file):
        text = EMOJI.sub("", text or "").strip()
        self.used_fallback = False   # cache(custom/tts/cache.py)가 보고, 대신 말한 소리는 미리 만든 소리로 저장하지 않는다
        if re.search(r"\w", text):
            try:
                channels, width, rate, pcm = _wav_parts(self._call(text))
            except _Retryable as e:
                if self.fallback is None:
                    raise
                if e.kind not in self._warned:
                    self._warned.add(e.kind)
                    logger.bind(tag=TAG).warning(f"{e} → 대신 말하기로 넘김(같은 종류 오류는 다시 남기지 않음)")
                self.used_fallback = True
                self.fallback.conn = self.conn
                return await self.fallback.text_to_speak(text, output_file)
        else:  # 읽을 글자가 없는 조각(기호만)은 호출하지 않고 쉼만 낸다
            channels, width, rate, pcm = 1, 2, 24000, b"\0" * (24000 * 50 // 1000 * 2)
        pcm += b"\0" * (rate * self.pause_ms // 1000 * channels * width)
        data = _wav(channels, width, rate, pcm)
        if output_file:
            os.makedirs(os.path.dirname(output_file) or ".", exist_ok=True)
            with open(output_file, "wb") as f:
                f.write(data)
            return None
        return data
