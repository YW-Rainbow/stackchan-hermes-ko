"""키 파일 읽기(tools/_env.py) 시험. 지어낸 .env 를 임시 폴더에 만들어 ENV_FILE 로 가리킨다.
실행(voice-server 폴더에서): python3 tools/test_env.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _env  # noqa: E402

fails = 0


def check(name, ok):
    global fails
    print(("통과 " if ok else "실패 ") + name)
    fails += not ok


with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "a.env")
    open(p, "w", encoding="utf-8").write(
        '# 주석=무시\nAZURE_OPENAI_ENDPOINT="https://myres.openai.azure.com/"\nAZURE_OPENAI_API_KEY=k1\nGEMINI_API_KEY=\'g\'\n')
    os.environ["ENV_FILE"] = p
    os.environ.pop("GEMINI_API_KEY", None)
    check("ENV_FILE 경로", _env.env_path() == p)
    check("앞글자로 고르기", set(_env.read_env(prefix="AZURE_OPENAI_")) >= set(_env.AZURE))
    check("따옴표 떼기", _env.read_env(["GEMINI_API_KEY"]) == {"GEMINI_API_KEY": "g"})
    check("리소스 이름", _env.azure_resource() == ("myres", "k1"))
    os.environ["ENV_FILE"] = os.path.join(d, "없음.env")
    os.environ["GEMINI_API_KEY"] = "from-env"
    check("파일 없으면 환경 변수", _env.read_env(["GEMINI_API_KEY"])["GEMINI_API_KEY"] == "from-env")
    try:
        _env.read_env(["NO_SUCH_KEY_X"])
        check("없는 이름은 KeyError", False)
    except KeyError:
        check("없는 이름은 KeyError", True)
    os.environ.pop("ENV_FILE")
    check("기본 경로 voice-server/.env",
          os.path.normpath(_env.env_path()) == os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".env")))
    os.environ.pop("BRAIN_URL", None)
    check("두뇌 주소", _env.brain_url("http://hermes:8642/v1") == "http://127.0.0.1:8642/v1")
    os.environ["BRAIN_URL"] = "http://box:9/v1/"
    check("두뇌 주소 BRAIN_URL", _env.brain_url("http://hermes:8642/v1") == "http://box:9/v1")

print(f"실패 {fails}")
sys.exit(1 if fails else 0)
