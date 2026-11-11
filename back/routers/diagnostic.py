#취약 개념 진단 분석 리포트 용 

import os
import pandas as pd
from openai import OpenAI

# OpenAI 클라이언트 초기화 (환경 변수에서 자동으로 API 키를 읽어옵니다)
client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

def generate_diagnostic_report(user_name: str, weak_concepts: list) -> str:
    """
    BKT로 추출된 취약 개념 리스트를 받아 GPT-4 기반 진단 리포트를 생성합니다.
    """
    if not weak_concepts:
        return f"{user_name} 학생은 현재 취약한 개념 없이 모든 영역에서 훌륭한 숙달도를 보이고 있습니다! 🎉"

    # 취약 개념 정보를 문자열로 포맷팅
    concepts_desc = "\n".join([
        f"- 개념 ID/이름: {item['skill_name']} (현재 숙달도: {item['state_predictions'] * 100:.1f}%)"
        for item in weak_concepts
    ])

    # GPT-4에 전달할 프롬프트 작성
    prompt = f"""
    당신은 전문 학습 분석가이자 따뜻하고 유능한 AI 튜터입니다.
    아래는 BKT(Bayesian Knowledge Tracing) 알고리즘으로 분석한 학생의 취약 개념 및 숙달도 데이터입니다.

    [학생 정보]
    - 이름: {user_name}
    - 주요 취약 개념 및 숙달도:
    {concepts_desc}

    위 데이터를 바탕으로 학생이 현재 어떤 학습적 어려움을 겪고 있을지 분석하고, 
    앞으로 어떻게 공부해야 할지 방향을 잡아주는 **맞춤형 진단 분석 리포트**를 작성해주세요.

    [리포트 작성 가이드라인]
    1. 친근하고 격려해주는 어조(반말 또는 부드러운 존댓말 중 선택)로 작성할 것.
    2. 각 취약 개념이 왜 중요하며, 어떤 개념적 허들이 있을지 쉽게 풀어서 설명할 것.
    3. 구체적으로 실천할 수 있는 학습 액션 플랜 3가지를 제시할 것.
    4. 마크다운(Markdown) 포맷을 활용해 가독성 좋게 꾸밀 것.
    """

    try:
        response = client.chat.completions.create(
            model="gpt-4",  # 또는 gpt-4o 등 사용 가능한 모델명
            messages=[
                {"role": "system", "content": "당신은 학생의 학습 데이터를 분석하여 전문적이고 따뜻한 피드백을 주는 에듀테크 AI 튜터입니다."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.7,
            max_tokens=1000
        )
        return response.choices[0].message.content
    except Exception as e:
        return f"AI 리포트 생성 중 오류가 발생했습니다: {str(e)}"


# ==========================================
# 실행 테스트 예시
# ==========================================
if __name__ == "__main__":
    # 테스트용 가상 데이터 (앞서 추출한 weak_concepts 결과 형태)
    sample_user_name = "김공냥"
    sample_weak_concepts = [
        {"skill_name": 102, "state_predictions": 0.35},
        {"skill_name": 204, "state_predictions": 0.48}
    ]

    report = generate_diagnostic_report(sample_user_name, sample_weak_concepts)
    print("=== 생성된 진단 리포트 ===")
    print(report)