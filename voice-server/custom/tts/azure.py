"""Azure Speech(REST)로 말한다. 목소리·속도·문장 뒤 쉼은 설정에서 고르고, 주소·키는 환경 변수로 받는다.

- 주소·키는 Hermes의 .env 한 곳에만 둔다(AZURE_OPENAI_ENDPOINT·AZURE_OPENAI_API_KEY).
  docker-compose.yml이 그 두 값만 이 컨테이너의 환경 변수로 넘긴다. 변수 이름은 설정의 endpoint_env·key_env로 바꿀 수 있다.
- 소리는 24kHz WAV로 받아 문장 끝에 '완전 무음'을 붙인다. SSML 쉼(<break>)은 숨소리가 섞여서 쓰지 않는다.
- 문장 하나에 호출 한 번. 연결은 계속 열어 두어 문장마다 새로 연결하지 않는다.
"""
import io
import os
import re
import wave
from xml.sax.saxutils import escape, quoteattr

import requests

from config.logger import setup_logging
from core.providers.tts.base import TTSProviderBase

TAG = __name__
logger = setup_logging()

RATE = 24000  # riff-24khz-16bit-mono-pcm
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]")
_session = requests.Session()


def _pcm(wav_bytes):
    """WAV 응답에서 소리 데이터만 꺼낸다(스트리밍 응답은 길이 칸이 비어 있을 수 있어 직접 읽는다)."""
    if wav_bytes[:4] != b"RIFF" or wav_bytes[8:12] != b"WAVE":
        raise Exception("Azure TTS 응답이 WAV가 아님")
    pos = 12
    while pos + 8 <= len(wav_bytes):
        name = wav_bytes[pos:pos + 4]
        size = int.from_bytes(wav_bytes[pos + 4:pos + 8], "little")
        if name == b"data":
            return wav_bytes[pos + 8:]
        pos += 8 + size + (size & 1)
    raise Exception("Azure TTS 응답에 소리 데이터가 없음")


def _wav(pcm):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    return buf.getvalue()


def _silence(ms):
    return b"\0" * (int(RATE * ms / 1000) * 2)


class TTSProvider(TTSProviderBase):
    def __init__(self, config, delete_audio_file):
        super().__init__(config, delete_audio_file)
        self.audio_file_type = "wav"
        self.voice = config["voice"]
        self.lang = config.get("lang", "ko-KR")
        self.rate = config.get("rate", "+0%")
        self.pitch = config.get("pitch")
        self.style = config.get("style")  # 말투(예: joyful·excited·happy, 목소리마다 되는 말투가 다르다). 비우면 기본 말투
        self.style_degree = config.get("style_degree")
        self.pause_ms = int(config.get("pause_ms", 0))
        endpoint = config.get("endpoint") or os.environ.get(config.get("endpoint_env", "AZURE_OPENAI_ENDPOINT"), "")
        self.api_key = config.get("api_key") or os.environ.get(config.get("key_env", "AZURE_OPENAI_API_KEY"), "")
        name = re.sub(r"^\w+://", "", endpoint).split("/")[0].split(".")[0]
        self.api_url = config.get("api_url") or f"https://{name}.cognitiveservices.azure.com/tts/cognitiveservices/v1"
        if not name or not self.api_key:
            logger.bind(tag=TAG).error("Azure 주소·키가 없음: Hermes .env의 AZURE_OPENAI_ENDPOINT·AZURE_OPENAI_API_KEY와 compose의 environment를 확인")

    def _ssml(self, text):
        attrs = f"rate={quoteattr(str(self.rate))}"
        if self.pitch:
            attrs += f" pitch={quoteattr(str(self.pitch))}"
        body = f"<prosody {attrs}>{escape(text)}</prosody>"
        if self.style:
            degree = f" styledegree={quoteattr(str(self.style_degree))}" if self.style_degree else ""
            body = f"<mstts:express-as style={quoteattr(str(self.style))}{degree}>{body}</mstts:express-as>"
        return (f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' "
                f"xmlns:mstts='https://www.w3.org/2001/mstts' xml:lang={quoteattr(self.lang)}>"
                f"<voice name={quoteattr(self.voice)}>{body}</voice></speak>")

    async def text_to_speak(self, text, output_file):
        text = EMOJI.sub("", text or "").strip()
        if re.search(r"\w", text):
            r = _session.post(self.api_url, data=self._ssml(text).encode("utf-8"), timeout=self.tts_timeout, headers={
                "Ocp-Apim-Subscription-Key": self.api_key,
                "Content-Type": "application/ssml+xml",
                "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm",
                "User-Agent": "stackchan-tts",
            })
            if r.status_code != 200:
                raise Exception(f"Azure TTS {r.status_code}: {r.text[:200]}")
            pcm = _pcm(r.content)
        else:  # 읽을 글자가 없는 조각(기호만)은 호출하지 않고 쉼만 낸다
            pcm = _silence(50)
        data = _wav(pcm + _silence(self.pause_ms))
        if output_file:
            os.makedirs(os.path.dirname(output_file) or ".", exist_ok=True)
            with open(output_file, "wb") as f:
                f.write(data)
            return None
        return data
