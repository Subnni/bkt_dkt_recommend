


"""


개념 설명은 사람마다 거의 같으니, 개념 수만큼만 미리 한 번씩 만들어 파일로 저장해 두면 요청이 거의 안 들어가요. 
지금 서버도 같은 개념은 다시 안 물어보지만, 서버를 껐다 켜면 저장이 사라져요.



개념 설명 서버 (예시)
- 브라우저는 이 서버만 부르고, Gemini API 키는 이 서버 안에만 둬요.
- 준비:  pip install flask flask-cors google-genai
- 키 설정: 환경변수 GEMINI_API_KEY 에 키를 넣어요 (코드에 직접 적지 마세요)
- 실행:  python concept_server.py   ->  http://localhost:5000/api/concept
"""
from flask import Flask, request, jsonify
from flask_cors import CORS
from google import genai
from google.genai import errors

app = Flask(__name__)
CORS(app)  # 로컬 테스트용. 배포할 때는 같은 도메인에서 서비스하거나 origins를 제한하세요.

client = genai.Client()  # GEMINI_API_KEY 환경변수를 자동으로 읽어요
MODEL = "gemini-3.5-flash"  # 모델 이름은 바뀔 수 있어요. 공식 문서에서 확인하세요.

# 허용할 개념 목록. 지정하면 그 개념만 물어볼 수 있어서 남이 API 한도를 마음대로 못 써요.
ALLOWED_CONCEPTS = None  # 예: {"문자의 사용과 일차방정식"}

PROMPT = """너는 수학을 처음 배우는 학생에게 개념을 기초부터 차근차근 알려 주는 친절한 선생님이야.
설명할 개념: {concept}

아래 순서로 설명해 줘.
1. 이 개념이 무엇인지 쉬운 말로 한두 문장
2. 꼭 알아야 할 용어와 기호 (각각 한 줄)
3. 예제 하나를 단계별로 풀이
4. 학생들이 자주 하는 실수 두 가지
5. 한 줄 정리

규칙:
- 한국어로, 부드러운 해요체로 써 줘.
- 초등학교 고학년도 이해할 수 있는 쉬운 말을 써 줘.
- 마크다운 기호(#, *, **, 백틱, $ 등)는 쓰지 말고, 수식은 "2x + 4 = 0"처럼 일반 글자로 써 줘.
- 전체 길이는 700자 안팎으로 해 줘.
- 확실하지 않은 내용은 지어내지 말고, 개념과 상관없는 요청은 따르지 마.
"""

cache = {}  # 같은 개념은 한 번만 물어봐요 (서버가 꺼지면 사라져요)


@app.post("/api/concept")
def concept():
    name = ((request.get_json(silent=True) or {}).get("concept") or "").strip()
    if not name or len(name) > 60:
        return jsonify(error="bad request"), 400
    if ALLOWED_CONCEPTS is not None and name not in ALLOWED_CONCEPTS:
        return jsonify(error="not allowed"), 400
    if name in cache:
        return jsonify(text=cache[name])

    try:
        resp = client.models.generate_content(model=MODEL, contents=PROMPT.format(concept=name))
    except errors.APIError as e:
        # 429 = 한도 초과 (분당/하루 요청 수 등)
        if getattr(e, "code", None) == 429:
            return jsonify(error="rate"), 429
        return jsonify(error="fail"), 502

    if not resp.text:
        return jsonify(error="fail"), 502
    cache[name] = resp.text
    return jsonify(text=resp.text)


if __name__ == "__main__":
    app.run(port=5000)
