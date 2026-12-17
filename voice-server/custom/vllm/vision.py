"""사진 설명: 로봇 카메라 사진을 Azure 배포 모델에 보내 로봇 말투로 답을 받는다(xiaozhi VLLM 자리).

- 로봇이 사진을 서버 /mcp/vision/explain 에 올리면 xiaozhi 가 이 클래스의 response(question, 사진)를 부른다.
- 결과는 장면 설명이다. hermes.py 가 이 설명을 사용자 말에 붙여 두뇌(Hermes)가 로봇 말로 답하고, 그 턴이 Hermes 기록에 남는다.
  사진은 메모리에서만 다루고 파일로 남기지 않는다(원본 처리기도 저장하지 않는다).
- 주소·키는 Hermes .env 한 곳(compose 가 환경 변수로 넘긴다)에서 읽는다. 설정 파일에 키를 적지 않는다.
- 원본 openai 공급자는 질문 끝에 '중국어로 답하라'를 붙여서 쓰지 않는다.
- 모델은 설정의 model_name 으로 고른다. 두뇌(Hermes)를 거치면 사진을 vision 도구로 먼저 풀어 훨씬 느리므로 여기서 바로 부른다.
"""
import json
import os
import time
import urllib.parse
import urllib.request

from config.logger import setup_logging
from core.providers.vllm.base import VLLMProviderBase

TAG = __name__
logger = setup_logging()

SYSTEM = ("로봇 얼굴의 카메라로 방금 앞을 찍은 사진이다. 사용자 질문에 답하는 데 필요한 장면을 한국어로 사실대로 적는다. "
          "보이는 것만 적고, 질문과 관련된 것(물건·글자·색·개수·사람 수·분위기)을 먼저, 2~4문장. 확실하지 않으면 '잘 안 보임'이라고 적는다. "
          "사람의 얼굴로 누구인지 짐작하지 않는다. 이모지·목록·마크다운을 쓰지 않는다. 이 설명은 다른 모델이 읽고 사용자에게 답한다.")


def _usage(u):
    """Azure 응답의 사용량 한 줄. 같은 배포를 다른 작업과 함께 쓰면 청구서로는 사진 몫을 가를 수 없다."""
    if not isinstance(u, dict):
        return "사용량 없음"
    pin = u.get("prompt_tokens_details") or {}
    out = u.get("completion_tokens_details") or {}
    return (f"사용량 입력 {u.get('prompt_tokens', '?')}(캐시 {pin.get('cached_tokens', 0)}) "
            f"출력 {u.get('completion_tokens', '?')}(생각 {out.get('reasoning_tokens', 0)})")


class VLLMProvider(VLLMProviderBase):
    def __init__(self, config):
        self.model = config.get("model_name") or ""   # Azure 배포 이름
        self.effort = config.get("reasoning_effort") or "low"
        self.timeout = float(config.get("timeout") or 12)
        self.key = os.environ.get(config.get("key_env") or "", "")
        host = urllib.parse.urlparse(os.environ.get(config.get("url_env") or "", "")).netloc
        self.url = f"https://{host.split('.')[0]}.openai.azure.com/openai/v1/chat/completions" if host else ""
        if not (self.key and self.url):
            logger.bind(tag=TAG).error("사진 설명: Azure 주소·키 환경 변수가 없다")
        if not self.model:
            logger.bind(tag=TAG).error("사진 설명: 설정의 model_name 이 없다")

    def response(self, question, base64_image):
        body = {"model": self.model, "reasoning_effort": self.effort, "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": [
                {"type": "text", "text": question or "지금 뭐가 보여?"},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{base64_image}"}}]}]}
        started = time.time()
        req = urllib.request.Request(self.url, json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "api-key": self.key})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            data = json.load(r)
        answer = data["choices"][0]["message"]["content"].strip()
        logger.bind(tag=TAG).info(f"사진 설명: {time.time() - started:.1f}초, 사진 {len(base64_image) * 3 // 4 // 1024}KB, "
                                  f"{_usage(data.get('usage'))}")
        return answer
