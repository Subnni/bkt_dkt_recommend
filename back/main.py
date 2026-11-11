"""ZPD 내비 서버

실행 (back 폴더에서):
    pip install fastapi uvicorn
    uvicorn main:app --reload --port 8000

API
    GET  /api/diagnosis   진단 문항 10개 (정답은 안 보냄)
    POST /api/analyze     내 답 → 개념별 숙달도 + 추천 문항 5개

※ analyze() 안의 run_bkt / run_dkt / predict 가 지금은 가벼운 계산식이에요.
   학습시킨 pyBKT·PyTorch DKT 로 바꾸려면 그 세 함수만 교체하면 돼요.
   (반환 모양만 지키면 프론트는 손대지 않아도 돼요)
"""
import math
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

app = FastAPI(title="ZPD 내비")

# Live Server(5500) 등 localhost 어느 포트에서 열어도 호출 가능
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_methods=["*"],
    allow_headers=["*"],
)

# ───────── 데이터: 중학교 2학년 수학 예시 문항 ─────────
ZPD, WEAK = 0.7, 0.6
BKT = {"L0": .30, "T": .15, "G": .22, "S": .10}  # 초기 지식, 학습, 추측, 실수

CONCEPTS = [
    {"id": "expr", "name": "식의 계산", "note": "지수법칙과 분배법칙을 먼저 복습해 보세요."},
    {"id": "eq", "name": "일차방정식", "note": "이항과 분모 없애기(양변에 최소공배수 곱하기)를 점검해 보세요."},
    {"id": "sys", "name": "연립방정식", "note": "가감법과 대입법으로 한 문자를 없애는 과정을 점검해 보세요."},
    {"id": "func", "name": "일차함수", "note": "기울기와 절편의 뜻, 두 점을 지나는 직선의 식을 점검해 보세요."},
    {"id": "tri", "name": "삼각형의 성질", "note": "이등변삼각형의 성질과 외심·내심의 각도 관계를 점검해 보세요."},
]
NAME = {c["id"]: c["name"] for c in CONCEPTS}

# 진단 문항 (c: 개념, o: 보기, a: 정답 번호 0부터)
DIAG = [
    {"id": "d1", "c": "expr", "q": "(2x²y) × (3xy²)을 간단히 하면?", "o": ["5x³y³", "6x³y³", "6x²y²", "6x³y²"], "a": 1},
    {"id": "d2", "c": "eq", "q": "일차방정식 3x − 5 = 7의 해는?", "o": ["2", "3", "4", "5"], "a": 2},
    {"id": "d3", "c": "sys", "q": "x + y = 5, x − y = 1일 때, x의 값은?", "o": ["1", "2", "3", "4"], "a": 2},
    {"id": "d4", "c": "func", "q": "일차함수 y = 2x − 3의 그래프의 y절편은?", "o": ["−3", "−2", "2", "3"], "a": 0},
    {"id": "d5", "c": "tri", "q": "이등변삼각형 ABC에서 AB = AC이고 ∠A = 40°일 때, ∠B의 크기는?", "o": ["60°", "65°", "70°", "80°"], "a": 2},
    {"id": "d6", "c": "expr", "q": "3(x − 2) − 2(x − 5)를 간단히 하면?", "o": ["x + 4", "x − 4", "5x + 4", "x + 16"], "a": 0},
    {"id": "d7", "c": "eq", "q": "일차방정식 (x + 1)/2 − (x − 1)/3 = 2의 해는?", "o": ["5", "6", "7", "8"], "a": 2},
    {"id": "d8", "c": "sys", "q": "연립방정식 2x + y = 7, x + 3y = 11의 해를 x = a, y = b라 할 때, ab의 값은?", "o": ["5", "6", "8", "10"], "a": 1},
    {"id": "d9", "c": "func", "q": "두 점 (1, 2), (3, 8)을 지나는 직선의 기울기는?", "o": ["2", "3", "4", "6"], "a": 1},
    {"id": "d10", "c": "tri", "q": "직각삼각형의 빗변의 길이가 10일 때, 이 삼각형의 외접원의 반지름의 길이는?", "o": ["4", "5", "10", "20"], "a": 1},
]

# 추천 후보 문항 (p0: 평균적인 학생이 맞힐 확률 = 문항 난이도 사전값, ex: 해설)
POOL = [
    {"id": "e1", "c": "expr", "p0": .85, "q": "3a² × 2a를 간단히 하면?", "o": ["5a³", "6a³", "6a²", "5a²"], "a": 1, "ex": "3a² × 2a = (3 × 2) · a²⁺¹ = 6a³"},
    {"id": "e2", "c": "expr", "p0": .60, "q": "(−2a)³을 간단히 하면?", "o": ["−8a³", "−6a³", "6a³", "8a³"], "a": 0, "ex": "(−2a)³ = (−2)³ · a³ = −8a³"},
    {"id": "e3", "c": "expr", "p0": .35, "q": "(6x²y − 3xy²) ÷ 3xy를 계산하면?", "o": ["2x + y", "3x − y", "2x − y", "2xy − y"], "a": 2, "ex": "각 항을 3xy로 나누면 6x²y ÷ 3xy = 2x, −3xy² ÷ 3xy = −y 이므로 2x − y"},
    {"id": "q1", "c": "eq", "p0": .85, "q": "일차방정식 2x − 3 = 9의 해는?", "o": ["3", "4", "6", "12"], "a": 2, "ex": "2x = 12 이므로 x = 6"},
    {"id": "q2", "c": "eq", "p0": .60, "q": "일차방정식 2(x − 1) = 3x + 1의 해는?", "o": ["−3", "−1", "1", "3"], "a": 0, "ex": "2x − 2 = 3x + 1 → −x = 3 → x = −3"},
    {"id": "q3", "c": "eq", "p0": .35, "q": "집에서 학교까지 시속 4km로 가면 시속 6km로 갈 때보다 1시간이 더 걸린다. 집에서 학교까지의 거리는?", "o": ["8km", "12km", "16km", "24km"], "a": 1, "ex": "거리를 x라 하면 x/4 − x/6 = 1. 양변에 12를 곱하면 3x − 2x = 12 이므로 x = 12"},
    {"id": "s1", "c": "sys", "p0": .80, "q": "x + y = 8, x − y = 2일 때, x의 값은?", "o": ["3", "4", "5", "6"], "a": 2, "ex": "두 식을 더하면 2x = 10 이므로 x = 5"},
    {"id": "s2", "c": "sys", "p0": .60, "q": "닭과 토끼가 모두 10마리 있고 다리의 수의 합이 28개일 때, 토끼는 몇 마리인가?", "o": ["3마리", "4마리", "5마리", "6마리"], "a": 1, "ex": "닭 x마리, 토끼 y마리라 하면 x + y = 10, 2x + 4y = 28. 첫 식에 2를 곱해 빼면 2y = 8 이므로 y = 4"},
    {"id": "s3", "c": "sys", "p0": .35, "q": "십의 자리 숫자와 일의 자리 숫자의 합이 9인 두 자리 자연수가 있다. 십의 자리와 일의 자리를 바꾼 수는 원래 수보다 27이 크다. 원래의 수는?", "o": ["27", "36", "45", "54"], "a": 1, "ex": "십의 자리 x, 일의 자리 y라 하면 x + y = 9, (10y + x) − (10x + y) = 27 → y − x = 3. 따라서 x = 3, y = 6 이고 원래 수는 36"},
    {"id": "f1", "c": "func", "p0": .85, "q": "일차함수 y = 3x + 2의 그래프의 기울기는?", "o": ["2", "3", "5", "6"], "a": 1, "ex": "y = ax + b 에서 기울기는 x의 계수 a 이므로 3"},
    {"id": "f2", "c": "func", "p0": .60, "q": "일차함수 y = 2x − 6의 그래프의 x절편은?", "o": ["−6", "−3", "3", "6"], "a": 2, "ex": "y = 0 을 대입하면 2x − 6 = 0 이므로 x = 3"},
    {"id": "f3", "c": "func", "p0": .30, "q": "일차함수 y = ax + b의 그래프가 점 (0, 4)를 지나고 x절편이 2일 때, a + b의 값은?", "o": ["−2", "0", "2", "6"], "a": 2, "ex": "(0, 4)를 지나므로 b = 4. (2, 0)을 대입하면 2a + 4 = 0 이므로 a = −2. 따라서 a + b = 2"},
    {"id": "t1", "c": "tri", "p0": .85, "q": "이등변삼각형 ABC에서 꼭지각 ∠A의 크기가 100°일 때, 한 밑각의 크기는?", "o": ["30°", "40°", "50°", "80°"], "a": 1, "ex": "밑각의 크기는 (180° − 100°) ÷ 2 = 40°"},
    {"id": "t2", "c": "tri", "p0": .55, "q": "삼각형 ABC의 외심을 O라 할 때, ∠A = 50°이면 ∠BOC의 크기는?", "o": ["50°", "80°", "100°", "130°"], "a": 2, "ex": "외심에서 중심각의 크기는 원주각의 2배이므로 ∠BOC = 2 × 50° = 100°"},
    {"id": "t3", "c": "tri", "p0": .30, "q": "삼각형 ABC의 내심을 I라 할 때, ∠A = 60°이면 ∠BIC의 크기는?", "o": ["120°", "90°", "110°", "150°"], "a": 0, "ex": "∠BIC = 90° + ∠A/2 = 90° + 30° = 120°"},
]

# ───────── 1단계 BKT ─────────
def sig(x):
    return 1 / (1 + math.exp(-x))


def lgt(p):
    p = min(.98, max(.02, p))
    return math.log(p / (1 - p))


def p_bkt(m):  # 숙달 확률 → 정답 확률
    return m * (1 - BKT["S"]) + (1 - m) * BKT["G"]


def run_bkt(resp):
    """resp: [(개념id, 정답여부 0/1), ...] 푼 순서대로.
    반환: (개념별 숙달도 dict, 풀이 기록 trace)"""
    G, S, T = BKT["G"], BKT["S"], BKT["T"]
    m = {c["id"]: BKT["L0"] for c in CONCEPTS}
    trace = []
    for c, r in resp:
        prior = m[c]
        if r:
            post = prior * (1 - S) / (prior * (1 - S) + (1 - prior) * G)
        else:
            post = prior * S / (prior * S + (1 - prior) * (1 - G))
        m[c] = post + (1 - post) * T
        trace.append((c, r, prior, m[c]))
    return m, trace


# ───────── 2단계 DKT (BKT 출력 시퀀스를 입력으로 받는 경량 순환 모델) ─────────
LINK = {  # 앞 개념의 상태 변화가 다른 개념에 전이되는 비율(선수 관계)
    "expr": {"eq": .30, "func": .10},
    "eq": {"sys": .30, "func": .20, "expr": .10},
    "sys": {"func": .25, "eq": .10},
    "func": {"sys": .10, "eq": .08},
    "tri": {},
}


def run_dkt(trace, mastery):
    """반환: 개념별 정답 확률 pc"""
    hid = {c["id"]: 0.0 for c in CONCEPTS}
    for c, r, prior, mast in trace:
        p_prev = sig(1.2 * hid[c] + .8 * lgt(p_bkt(prior)))
        z = .30 + .40 * abs(r - p_prev)                      # 예측이 빗나갈수록 많이 갱신
        cand = math.tanh(.8 * (2 * r - 1) + .25 * lgt(mast))  # 정오답 + BKT 숙달 확률
        old = hid[c]
        hid[c] = (1 - z) * old + z * cand
        d = hid[c] - old
        for j, w in LINK[c].items():
            hid[j] += w * d
    return {cid: sig(1.2 * hid[cid] + .8 * lgt(p_bkt(mastery[cid]))) for cid in hid}


def predict(q, pc):  # 문항별 예상 정답률
    return sig(lgt(pc[q["c"]]) + .9 * (lgt(q["p0"]) - lgt(.6)))


# ───────── 3단계 ZPD 정렬 ─────────
def analyze(resp):
    mastery, trace = run_bkt(resp)
    pc = run_dkt(trace, mastery)

    concepts = []
    for c in CONCEPTS:
        rs = [r for cc, r in resp if cc == c["id"]]
        concepts.append({
            "id": c["id"], "name": c["name"], "note": c["note"],
            "mastery": mastery[c["id"]], "weak": mastery[c["id"]] < WEAK,
            "right": sum(rs), "total": len(rs),
        })

    ranked = []
    for q in POOL:
        p = predict(q, pc)
        ranked.append((abs(p - ZPD), mastery[q["c"]], p, q))
    ranked.sort(key=lambda t: (t[0], t[1]))  # ZPD에 가까운 순, 같으면 숙달도 낮은 개념 먼저

    recommended = [{
        "id": q["id"], "concept": q["c"], "concept_name": NAME[q["c"]],
        "question": q["q"], "options": q["o"], "answer": q["a"], "explanation": q["ex"],
        "p": p, "delta": delta,
    } for delta, _, p, q in ranked[:5]]

    return {
        "total": len(resp),
        "correct": sum(r for _, r in resp),
        "concepts": concepts,
        "candidate_count": len(POOL),
        "recommended": recommended,
        "meta": {"zpd": ZPD, "weak": WEAK, "bkt": BKT},
    }


# ───────── API ─────────
class Answer(BaseModel):
    id: str      # 진단 문항 id
    choice: int  # 고른 보기 번호 (0부터)


class AnalyzeIn(BaseModel):
    answers: list[Answer]


@app.get("/api/diagnosis")
def get_diagnosis():
    return {"questions": [
        {"id": q["id"], "concept": q["c"], "concept_name": NAME[q["c"]], "question": q["q"], "options": q["o"]}
        for q in DIAG
    ]}


@app.post("/api/analyze")
def post_analyze(body: AnalyzeIn):
    got = {a.id: a.choice for a in body.answers}
    resp = []
    for q in DIAG:
        if q["id"] not in got:
            raise HTTPException(422, "모든 문항에 답해야 해요.")
        if got[q["id"]] not in range(len(q["o"])):
            raise HTTPException(422, "보기 번호가 올바르지 않아요.")
        resp.append((q["c"], int(got[q["id"]] == q["a"])))
    return analyze(resp)


# 프론트도 서버 주소(http://127.0.0.1:8000)에서 바로 열고 싶을 때 (Live Server 안 써도 됨)
FRONT = Path(__file__).resolve().parent.parent / "front"
if FRONT.is_dir():
    app.mount("/", StaticFiles(directory=FRONT, html=True), name="front")
