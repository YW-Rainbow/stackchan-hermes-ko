"""키 파일(.env) 읽기: 비교 스크립트(bench/)와 시험 도구(tools/)가 함께 쓴다.

- 파일 위치: 환경 변수 ENV_FILE, 없으면 voice-server/.env(이 파일 기준 ../.env).
- 줄 모양: 이름=값. 값 양끝의 따옴표는 뗀다. 값은 출력하지 않는다.
- 파일에 없는 이름은 이미 있는 환경 변수에서 찾는다(서버 컨테이너처럼 compose 가 넘긴 경우).
bench/ 에서 쓸 때: sys.path 에 ../tools 를 넣고 `from _env import ...`.
"""
import os
import re
import sys

AZURE = ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY")


def env_path():
    return os.environ.get("ENV_FILE") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env")


def read_env(keys=None, prefix=None):
    """keys(이름 목록)나 prefix(앞글자)에 맞는 값만 dict 로 돌려준다. 둘 다 없으면 파일 전체."""
    want = (lambda k: (keys is None or k in keys) and (prefix is None or k.startswith(prefix)))
    out, path = {}, env_path()
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            k, sep, v = line.strip().partition("=")
            if sep and not k.startswith("#") and want(k):
                out[k] = v.strip().strip("\"'")
    else:
        print(f"키 파일 없음({path}): 환경 변수에서 찾는다. 다른 곳이면 ENV_FILE=경로 로 알려 준다.",
              file=sys.stderr)
    for k, v in os.environ.items():
        if want(k) and k not in out and k != "ENV_FILE":
            out[k] = v
    for k in keys or ():
        if k not in out:
            raise KeyError(f"{k} 가 키 파일({path})에도 환경 변수에도 없다")
    return out


def export_env(keys=AZURE):
    """keys 값을 os.environ 에 넣는다(서버 코드가 환경 변수로 읽는 시험용)."""
    os.environ.update(read_env(keys))


def azure_resource():
    """(Azure 리소스 이름, 키). 리소스 이름은 AZURE_OPENAI_ENDPOINT 주소의 첫 마디."""
    e = read_env(AZURE)
    host = re.sub(r"^(https|wss)://", "", e["AZURE_OPENAI_ENDPOINT"]).split("/")[0]
    return host.split(".")[0], e["AZURE_OPENAI_API_KEY"]


def brain_url(base_url):
    """두뇌(Hermes) 주소. BRAIN_URL 이 있으면 그것, 없으면 설정 base_url 의 컨테이너 이름을 이 컴퓨터로 바꾼다."""
    return (os.environ.get("BRAIN_URL") or base_url.replace("://hermes:", "://127.0.0.1:")).rstrip("/")
