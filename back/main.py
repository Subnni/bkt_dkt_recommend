"""ZPD 서버: 학습 BKT/DKT 우선 분석, 단계별 명시적 개발용 폴백. 실행: uvicorn main:app --reload --port 8000"""
import ast
import html
import json
import math
import pickle
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd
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

# ───────── 데이터: 중학교 2학년 수학 예시 문항(폴백용) ─────────
ZPD, WEAK = 0.7, 0.6
BKT = {"L0": .30, "T": .15, "G": .22, "S": .10}  # 초기 지식, 학습, 추측, 실수

CONCEPTS = [  # 중학교 2학년 1학기 단원 순서
    {"id": "rat", "name": "유리수와 순환소수", "note": "유한소수가 되는 조건(기약분수의 분모의 소인수가 2나 5뿐)과 순환소수를 분수로 바꾸는 방법을 점검해 보세요."},
    {"id": "expr", "name": "식의 계산", "note": "지수법칙과 분배법칙을 먼저 복습해 보세요."},
    {"id": "ineq", "name": "일차부등식", "note": "양변에 음수를 곱하거나 나누면 부등호 방향이 바뀌는 성질을 점검해 보세요."},
    {"id": "sys", "name": "연립방정식", "note": "가감법과 대입법으로 한 문자를 없애는 과정을 점검해 보세요."},
    {"id": "func", "name": "일차함수", "note": "기울기와 절편의 뜻, 두 점을 지나는 직선의 식을 점검해 보세요."},
]
NAME = {c["id"]: c["name"] for c in CONCEPTS}
LABEL_TO_CID = {c["name"]: c["id"] for c in CONCEPTS} | {c["id"]: c["id"] for c in CONCEPTS}

# 진단 문항 (c: 개념, o: 보기, a: 정답 번호 0부터)
# 결과 테스트용 진단평가 문항 정답 : 3, 2, 2, 1, 2, 3, 1, 2, 2, 2
FALLBACK_DIAG = [
    {"id": "d1", "c": "rat", "q": "다음 분수 중 유한소수로 나타낼 수 있는 것은?", "o": ["1/3", "3/14", "7/20", "5/12"], "a": 2},
    {"id": "d2", "c": "expr", "q": "(2x²y) × (3xy²)을 간단히 하면?", "o": ["5x³y³", "6x³y³", "6x²y²", "6x³y²"], "a": 1},
    {"id": "d3", "c": "ineq", "q": "일차부등식 2x − 3 > 5의 해는?", "o": ["x > 1", "x > 4", "x < 4", "x > 8"], "a": 1},
    {"id": "d4", "c": "sys", "q": "x + y = 5, x − y = 1일 때, x의 값은?", "o": ["3", "1", "2", "4"], "a": 0},
    {"id": "d5", "c": "func", "q": "두 점 (1, 2), (3, 8)을 지나는 직선의 기울기는?", "o": ["2", "3", "4", "6"], "a": 1},
    {"id": "d6", "c": "rat", "q": "순환소수 0.454545…를 기약분수로 나타내면?", "o": ["9/20", "45/100", "5/11", "4/9"], "a": 2},
    {"id": "d7", "c": "expr", "q": "3(x − 2) − 2(x − 5)를 간단히 하면?", "o": ["x + 4", "x − 4", "5x + 4", "x + 16"], "a": 0},
    {"id": "d8", "c": "ineq", "q": "일차부등식 −3x + 2 ≤ 11의 해는?", "o": ["x ≤ −3", "x ≥ −3", "x ≥ 3", "x ≤ 3"], "a": 1},
    {"id": "d9", "c": "sys", "q": "연립방정식 2x + y = 7, x + 3y = 11의 해를 x = a, y = b라 할 때, ab의 값은?", "o": ["5", "6", "8", "10"], "a": 1},
    {"id": "d10", "c": "func", "q": "일차함수 y = −2x + 6의 그래프의 x절편은?", "o": ["−3", "3", "6", "−6"], "a": 1},
]

# 추천 후보 문항 (p0: 평균적인 학생이 맞힐 확률 = 문항 난이도 사전값, ex: 해설)
FALLBACK_POOL = [
    {"id": "e1", "c": "expr", "p0": .85, "q": "3a² × 2a를 간단히 하면?", "o": ["5a³", "6a³", "6a²", "5a²"], "a": 1, "ex": "3a² × 2a = (3 × 2) · a²⁺¹ = 6a³"},
    {"id": "e2", "c": "expr", "p0": .60, "q": "(−2a)³을 간단히 하면?", "o": ["−8a³", "−6a³", "6a³", "8a³"], "a": 0, "ex": "(−2a)³ = (−2)³ · a³ = −8a³"},
    {"id": "e3", "c": "expr", "p0": .35, "q": "(6x²y − 3xy²) ÷ 3xy를 계산하면?", "o": ["2x + y", "3x − y", "2x − y", "2xy − y"], "a": 2, "ex": "각 항을 3xy로 나누면 6x²y ÷ 3xy = 2x, −3xy² ÷ 3xy = −y 이므로 2x − y"},
    {"id": "n1", "c": "ineq", "p0": .85, "q": "일차부등식 x + 5 < 9의 해는?", "o": ["x < 4", "x > 4", "x < 14", "x > 14"], "a": 0, "ex": "양변에서 5를 빼면 x < 4"},
    {"id": "n2", "c": "ineq", "p0": .60, "q": "일차부등식 3(x − 1) ≥ 5x + 1의 해는?", "o": ["x ≥ −2", "x ≤ −2", "x ≤ 2", "x ≥ 2"], "a": 1, "ex": "3x − 3 ≥ 5x + 1 → −2x ≥ 4. 양변을 −2로 나누면 부등호 방향이 바뀌어 x ≤ −2"},
    {"id": "n3", "c": "ineq", "p0": .35, "q": "한 개에 800원인 사과와 한 개에 500원인 귤을 합하여 10개 사려고 한다. 전체 금액이 6500원 이하가 되게 하려면 사과는 최대 몇 개까지 살 수 있는가?", "o": ["3개", "4개", "5개", "6개"], "a": 2, "ex": "사과를 x개라 하면 800x + 500(10 − x) ≤ 6500 → 300x ≤ 1500 → x ≤ 5. 따라서 최대 5개"},
    {"id": "s1", "c": "sys", "p0": .80, "q": "x + y = 8, x − y = 2일 때, x의 값은?", "o": ["3", "4", "5", "6"], "a": 2, "ex": "두 식을 더하면 2x = 10 이므로 x = 5"},
    {"id": "s2", "c": "sys", "p0": .60, "q": "닭과 토끼가 모두 10마리 있고 다리의 수의 합이 28개일 때, 토끼는 몇 마리인가?", "o": ["3마리", "4마리", "5마리", "6마리"], "a": 1, "ex": "닭 x마리, 토끼 y마리라 하면 x + y = 10, 2x + 4y = 28. 첫 식에 2를 곱해 빼면 2y = 8 이므로 y = 4"},
    {"id": "s3", "c": "sys", "p0": .35, "q": "십의 자리 숫자와 일의 자리 숫자의 합이 9인 두 자리 자연수가 있다. 십의 자리와 일의 자리를 바꾼 수는 원래 수보다 27이 크다. 원래의 수는?", "o": ["27", "36", "45", "54"], "a": 1, "ex": "십의 자리 x, 일의 자리 y라 하면 x + y = 9, (10y + x) − (10x + y) = 27 → y − x = 3. 따라서 x = 3, y = 6 이고 원래 수는 36"},
    {"id": "f1", "c": "func", "p0": .85, "q": "일차함수 y = 3x + 2의 그래프의 기울기는?", "o": ["2", "3", "5", "6"], "a": 1, "ex": "y = ax + b 에서 기울기는 x의 계수 a 이므로 3"},
    {"id": "f2", "c": "func", "p0": .60, "q": "일차함수 y = 2x − 6의 그래프의 x절편은?", "o": ["−6", "−3", "3", "6"], "a": 2, "ex": "y = 0 을 대입하면 2x − 6 = 0 이므로 x = 3"},
    {"id": "f3", "c": "func", "p0": .30, "q": "일차함수 y = ax + b의 그래프가 점 (0, 4)를 지나고 x절편이 2일 때, a + b의 값은?", "o": ["−2", "0", "2", "6"], "a": 2, "ex": "(0, 4)를 지나므로 b = 4. (2, 0)을 대입하면 2a + 4 = 0 이므로 a = −2. 따라서 a + b = 2"},
    {"id": "r1", "c": "rat", "p0": .85, "q": "분수 3/8을 소수로 나타내면?", "o": ["0.375", "0.38", "0.35", "0.325"], "a": 0, "ex": "3/8 = (3 × 125)/(8 × 125) = 375/1000 = 0.375"},
    {"id": "r2", "c": "rat", "p0": .60, "q": "순환소수 0.777…을 분수로 나타내면?", "o": ["7/10", "7/9", "7/99", "70/9"], "a": 1, "ex": "x = 0.777…이라 하면 10x = 7.777… 이므로 10x − x = 7, 9x = 7 → x = 7/9"},
    {"id": "r3", "c": "rat", "p0": .35, "q": "분수 a/84를 소수로 나타내면 유한소수가 된다. a가 될 수 있는 가장 작은 두 자리 자연수는?", "o": ["12", "14", "21", "42"], "a": 2, "ex": "84 = 2² × 3 × 7 이므로 분모의 3과 7이 약분되어야 한다. 따라서 a는 21의 배수이고, 가장 작은 두 자리 자연수는 21"},
]

DIAG = [dict(x) for x in FALLBACK_DIAG]
POOL = [dict(x) for x in FALLBACK_POOL]
BANK_SOURCE = "builtin"  # 'builtin'(내장 중2 문항), 'csv', 'fallback'(CSV 로드 실패 시 내장 문항으로 대체)


# ───────── 문제은행 CSV 로더 ─────────
# 실제 CSV 형식 (problembank_kr)
#   · 보기  : "A || B || C || D" 처럼 한 칸에 '문자열'로 들어 있음 (리스트·JSON 아님)
#   · 정답  : 번호가 아니라 정답 '문장' (예: "Both are correct") → 보기와 대조해서 번호를 구함
#   · 한글  : MCO_KR / MCA_KR 은 일부 행만 채워져 있음 → 비면 영문 컬럼으로 대체
#   · 본문  : HTML · MathML · Wiris 수식 이미지가 섞여 있음 → 일반 텍스트로 변환
#   · 개념  : skill / skill_name / problem_id 컬럼이 전부 비어 있음 → 값이 있으면 쓰고,
#             없으면 키워드로 5개 개념 중 하나로 '추정'(임시). 추정 불가 문항은 제외.
OPT_SEP = re.compile(r"\s*\|\|\s*")
ALLOW_ENGLISH_OPTIONS = False  # True 면 한글로 못 바꾼 영문 보기도 그대로 사용

CONCEPT_KEYWORDS = [  # 위에서부터 먼저 걸리는 개념으로 분류 (임시 추정용)
    ("sys", r"연립|가감법|대입법"),
    ("func", r"일차함수|기울기|절편"),
    ("ineq", r"부등식"),
    ("rat", r"순환소수|유한소수|무한소수|유리수"),
    ("expr", r"지수법칙|단항식|다항식|식을 간단|식을 전개|거듭제곱"),
]
USE_CSV_BANK = False  # True 면 problembank_kr*.csv 사용. 대리 문항 매핑(proxy_map.json)은 내장 25문항 기준이라 기본은 False
MIN_PER_CONCEPT = 2  # 진단은 개념당 2문항이므로, CSV에서 문항이 이보다 적은 개념이 있으면 폴백 사용

EN_TO_KR = {  # MCO_KR 이 비어 있을 때, 번역이 확실한 짧은 보기만 한글로 치환
    "true": "참", "false": "거짓", "yes": "예", "no": "아니요",
    "agree": "동의", "disagree": "비동의", "positive": "양수", "negative": "음수",
    "impossible": "불가능하다", "unlikely": "가능성이 낮다", "likely": "가능성이 높다",
    "certain": "반드시 일어난다",
    "equallylikelyasnot": "일어날 가능성과 일어나지 않을 가능성이 같다",
}


def _pick_col(df: pd.DataFrame, candidates: list[str]) -> str | None:
    norm_map = {
        "".join(ch.lower() for ch in str(col) if ch.isalnum()): col
        for col in df.columns
    }
    for cand in candidates:
        key = "".join(ch.lower() for ch in str(cand) if ch.isalnum())
        if key in norm_map:
            return norm_map[key]
    return None


def _blank(v) -> bool:
    return v is None or (not isinstance(v, (list, str)) and pd.isna(v)) or (isinstance(v, str) and not v.strip())


# ── 수식(MathML) → 일반 텍스트 ──
def _mml(el) -> str:
    tag = el.tag.split("}")[-1]
    if tag in ("mn", "mi", "mtext", "ms"):
        return (el.text or "").strip()
    if tag == "mo":
        t = (el.text or "").strip()
        return f" {t} " if t in ("=", "<", ">", "≤", "≥", "≠") else t
    k = [_mml(c) for c in el]

    def wrap(t):
        return t if re.fullmatch(r"[\w.̅]+", t) else f"({t})"

    if tag == "mfrac" and len(k) == 2:
        return f"{wrap(k[0])}/{wrap(k[1])}"
    if tag == "msup" and len(k) == 2:
        return f"{wrap(k[0])}^{wrap(k[1])}"
    if tag == "msub" and len(k) == 2:
        return f"{k[0]}_{wrap(k[1])}"
    if tag == "msubsup" and len(k) == 3:
        return f"{k[0]}_{wrap(k[1])}^{wrap(k[2])}"
    if tag == "msqrt":
        return "√(" + "".join(k) + ")"
    if tag == "mroot" and len(k) == 2:
        return f"{wrap(k[1])}√({k[0]})"
    if tag == "menclose":
        txt = "".join(k)
        return "".join(ch + "̅" for ch in txt) if "top" in el.get("notation", "") else txt  # 순환마디 윗줄
    if tag == "mfenced":
        return "(" + ",".join(k) + ")"
    if tag == "mtr":
        return " ".join(k)
    if tag == "mtable":
        return "; ".join(k)
    return "".join(k)


def _math_to_text(ml: str) -> str:
    try:
        s = re.sub(r'\sxmlns(:\w+)?="[^"]*"', "", ml)
        s = s.replace("&lt;", "\x01").replace("&gt;", "\x02").replace("&amp;", "\x03")
        s = html.unescape(s).replace("&", "\x03")
        out = _mml(ET.fromstring(s))
        return out.replace("\x01", "<").replace("\x02", ">").replace("\x03", "&")
    except Exception:
        return re.sub(r"<[^>]+>", "", html.unescape(ml))  # 변환 실패 시 태그만 제거


def _clean(raw) -> str:
    """HTML/MathML/Wiris 가 섞인 셀 → 일반 텍스트"""
    if _blank(raw):
        return ""
    s = str(raw)

    def wiris(m):  # Wiris 이미지는 data-mathml 속성에 «math»…«/math» 형태로 수식이 들어 있음
        ml = (m.group(1).replace("&laquo;", "<").replace("&raquo;", ">")
              .replace("&uml;", '"').replace("&sect;#160;", " "))
        return " " + _math_to_text(ml) + " "

    s = re.sub(r'<img[^>]*data-mathml="([^"]*)"[^>]*>', wiris, s)

    def pic(m):  # 수식이 아닌 그림: 설명(alt)이 있으면 글로 넣고, 없으면 [그림] 표시
        alt = re.search(r'alt="([^"]*)"', m.group(0))
        alt = html.unescape(alt.group(1)).strip() if alt else ""
        return f" [그림 설명: {alt}] " if len(alt) >= 15 else " [그림] "

    s = re.sub(r"<img[^>]*>", pic, s)
    s = re.sub(r"<math.*?</math>", lambda m: " " + _math_to_text(m.group(0)) + " ", s, flags=re.S)
    s = re.sub(r"<br\s*/?>|</p>|</div>|</li>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s).replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\s*\n\s*", "\n", s)
    return s.strip()


# ── 보기 / 정답 ──
def _split_options(raw) -> list[str]:
    """보기 한 칸 → 리스트. 'A || B || C' 가 기본, JSON·파이썬 리스트·'|' 구분도 허용"""
    if isinstance(raw, list):
        return [str(x) for x in raw]
    if _blank(raw):
        return []
    text = str(raw).strip()
    if OPT_SEP.search(text):
        return [p for p in OPT_SEP.split(text) if p.strip()]
    if text.startswith("["):
        for parser in (json.loads, ast.literal_eval):
            try:
                parsed = parser(text)
                if isinstance(parsed, list):
                    return [str(x) for x in parsed]
            except Exception:
                pass
    if "|" in text:
        return [p.strip() for p in text.split("|") if p.strip()]
    return []


def _norm(s: str) -> str:
    """보기와 정답 문장을 비교하기 위한 정규화 (공백·대소문자·'4.30%' vs '4.3%')"""
    t = re.sub(r"\s+", "", str(s)).lower().rstrip(".")
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)(%?)", t)
    return f"{float(m.group(1)):g}{m.group(2)}" if m else t


def _find_index(options: list[str], answer: str) -> int | None:
    if not options or not answer:
        return None
    normed = [_norm(o) for o in options]
    a = _norm(answer)
    return normed.index(a) if normed.count(a) == 1 else None  # 없거나 모호하면 None


def _build_choices(en_o, en_a, kr_o, kr_a):
    """(보기 리스트, 정답 번호) 또는 None. 한글 우선, 없으면 영문(+간단 번역)"""
    en_opts = [_clean(x) for x in _split_options(en_o)]
    kr_opts = [_clean(x) for x in _split_options(kr_o)]
    if any(not o for o in en_opts):
        en_opts = []
    if any(not o for o in kr_opts):
        kr_opts = []
    idx = _find_index(en_opts, _clean(en_a))

    if idx is not None and kr_opts and len(kr_opts) == len(en_opts):
        return kr_opts, idx                      # 영문으로 정답 위치를 찾고, 같은 위치의 한글 보기를 사용
    kr_idx = _find_index(kr_opts, _clean(kr_a))
    if kr_idx is not None:
        return kr_opts, kr_idx                   # 한글 보기·한글 정답만으로 해결
    if idx is not None:
        return [EN_TO_KR.get(_norm(o), o) for o in en_opts], idx  # 영문 보기(가능하면 한글로 치환)
    return None


def _resolve_concept(skill_val, skill_name_val, text: str) -> str | None:
    for v in (skill_val, skill_name_val):
        if not _blank(v):
            s = str(v).strip()
            if s in LABEL_TO_CID:
                return LABEL_TO_CID[s]
            for c in CONCEPTS:
                if c["name"] in s or s in c["name"]:
                    return c["id"]
    for cid, pat in CONCEPT_KEYWORDS:  # skill 컬럼이 비어 있으면 키워드로 추정
        if re.search(pat, text, flags=re.S):
            return cid
    return None


def _find_csv() -> Path | None:
    here = Path(__file__).resolve().parent
    for folder in (here.parent / "data" / "sample", here / "data" / "sample", here):
        exact = folder / "problembank_kr.csv"
        if exact.is_file():
            return exact
        found = sorted(folder.glob("problembank_kr*.csv"))  # 'problembank_kr - 시트1 2.csv' 같은 이름도 허용
        if found:
            return found[0]
    return None


def _pick_diag(items: list[dict]) -> list[dict]:
    """개념당 2문항씩, 보기가 많은 문항(찍기 확률이 낮은 문항)을 우선해서 진단 10문항 구성"""
    diag, used = [], set()

    def add(it):
        diag.append({k: it[k] for k in ("id", "c", "q", "o", "a")})
        used.add(it["id"])

    for min_opts in (4, 3, 2):
        for c in CONCEPTS:
            n = sum(1 for d in diag if d["c"] == c["id"])
            for it in items:
                if n >= 2 or len(diag) >= 10:
                    break
                if it["c"] == c["id"] and it["id"] not in used and len(it["o"]) >= min_opts:
                    add(it)
                    n += 1
    for min_opts in (4, 3, 2):
        for it in items:
            if len(diag) >= 10:
                break
            if it["id"] not in used and len(it["o"]) >= min_opts:
                add(it)
    return diag


def load_problem_bank():
    """problembank_kr*.csv 로드 시도; 실패하면 폴백 문항 유지"""
    global DIAG, POOL, BANK_SOURCE

    def use_fallback():
        global DIAG, POOL, BANK_SOURCE
        BANK_SOURCE = "fallback"
        DIAG = [dict(x) for x in FALLBACK_DIAG]
        POOL = [dict(x) for x in FALLBACK_POOL]

    if not USE_CSV_BANK:
        use_fallback()
        BANK_SOURCE = "builtin"
        print("[INFO] 내장 중2 문항(진단 10 + 추천 후보 15)을 사용합니다. (USE_CSV_BANK = False)")
        return

    csv_path = _find_csv()
    if csv_path is None:
        use_fallback()
        print("[INFO] 문제은행 CSV 파일이 없어 기본 예시 문항을 사용합니다.")
        return

    try:
        df = None
        for enc in ("utf-8-sig", "utf-8", "cp949"):
            try:
                df = pd.read_csv(csv_path, encoding=enc)
                break
            except UnicodeDecodeError:
                continue
        if df is None or df.empty:
            raise ValueError("CSV 파일이 비어 있거나 인코딩을 읽을 수 없습니다.")

        type_col = _pick_col(df, ["Answer Types", "Answer Type", "문항유형"])
        q_col = _pick_col(df, ["Problem Body KR", "Problem Body", "question", "stem", "문제", "문항"])
        o_en = _pick_col(df, ["Multiple Choice Options", "options", "choices", "보기"])
        o_kr = _pick_col(df, ["MCO_KR"])
        a_en = _pick_col(df, ["Multiple Choice Answers", "answer", "correct", "정답"])
        a_kr = _pick_col(df, ["MCA_KR"])
        skill_col = _pick_col(df, ["skill", "concept", "concept_id", "개념"])
        skill_name_col = _pick_col(df, ["skill_name", "concept_name"])
        id_col = _pick_col(df, ["problem_id", "id", "question_id", "qid", "번호"])
        ex_col = _pick_col(df, ["ex", "explanation", "solution", "해설"])
        p0_col = _pick_col(df, ["p0", "difficulty", "p_init", "난이도"])

        if not q_col or not (o_en or o_kr) or not (a_en or a_kr):
            raise ValueError(f"필수 컬럼 누락: 현재 컬럼={list(df.columns)}")

        def cell(row, col):
            return row[col] if col else None

        loaded, used_ids, skipped = [], set(), {}

        def skip(reason):
            skipped[reason] = skipped.get(reason, 0) + 1

        for idx, row in df.iterrows():
            if type_col and not _blank(row[type_col]):
                t_norm = "".join(ch.lower() for ch in str(row[type_col]) if ch.isalnum())
                if "multiplechoice" not in t_norm and "객관식" not in t_norm:
                    skip("객관식 아님")
                    continue

            question = _clean(row[q_col])
            if not question:
                skip("문제 본문 없음")
                continue
            if "[그림]" in question:
                skip("그림이 있는데 설명이 없음")
                continue

            choices = _build_choices(cell(row, o_en), cell(row, a_en), cell(row, o_kr), cell(row, a_kr))
            if choices is None:
                skip("보기/정답 해석 불가(정답이 보기와 안 맞거나 비어 있음)")
                continue
            options, ans_idx = choices
            if len(options) < 2:
                skip("보기 2개 미만")
                continue
            if not ALLOW_ENGLISH_OPTIONS and any(re.search(r"[A-Za-z]{3,}", o) for o in options):
                skip("한글 보기가 없어 영문 그대로 남음")
                continue

            cid = _resolve_concept(cell(row, skill_col), cell(row, skill_name_col), question)
            if cid is None:
                skip("5개 개념에 해당 안 됨")
                continue

            qid = str(row[id_col]).strip() if id_col and not _blank(row[id_col]) else f"q_{idx + 1}"
            if qid in used_ids:
                qid = f"{qid}_{idx + 1}"
            used_ids.add(qid)

            p0 = 0.60
            if p0_col and not _blank(row[p0_col]):
                try:
                    p0 = min(0.95, max(0.05, float(row[p0_col])))
                except ValueError:
                    pass

            ex = _clean(row[ex_col]) if ex_col else ""
            loaded.append({
                "id": qid, "c": cid, "p0": p0, "q": question,
                "o": options, "a": ans_idx, "ex": ex or "제공된 해설이 없습니다.",
            })

        by_concept = {c["id"]: sum(1 for it in loaded if it["c"] == c["id"]) for c in CONCEPTS}
        report = ", ".join(f"{k} {v}건" for k, v in sorted(skipped.items(), key=lambda kv: -kv[1]))
        print(f"[INFO] CSV {len(df)}행 중 사용 가능 {len(loaded)}문항 / 개념별 {by_concept}")
        if skipped:
            print(f"[INFO] 제외: {report}")

        if len(loaded) < 10:
            raise ValueError(f"유효 객관식 문항이 10개 미만입니다 ({len(loaded)}개).")
        short = [NAME[k] for k, n in by_concept.items() if n < MIN_PER_CONCEPT]
        if short:
            raise ValueError(f"개념별 문항이 {MIN_PER_CONCEPT}개 미만인 개념이 있습니다: {', '.join(short)} "
                             f"(skill 컬럼이 비어 있어 키워드로 추정 중입니다)")

        DIAG = _pick_diag(loaded)
        POOL = loaded
        BANK_SOURCE = "csv"
        print(f"[INFO] {csv_path.name} 로드 완료 (추천 풀 {len(POOL)}문항, 진단 {len(DIAG)}문항)")

    except Exception as e:
        use_fallback()
        print(f"[WARN] 문제은행 CSV 로드 실패({e}). 폴백 문항으로 실행합니다.")


# ───────── 학습 모델 로드 (DKT / BKT)_1115추가(서진)>삭제 금지!! ─────────
# 폴더 구조 (back 폴더 기준. models/ → model/ → back/ 순서로 먼저 발견되는 파일을 사용)
#   back/dkt.py                  DKT 클래스
#   back/models/dkt_model.pth    DKT 가중치
#   back/models/item2idx.json    {"문항id": 인덱스}  (item2idx.csv 도 가능)
#   back/models/bkt_model.pkl    pyBKT 모델 (또는 스킬별 파라미터 사전)
# 모델이 없거나 로드에 실패해도 서버는 멈추지 않고, 위쪽의 가벼운 계산식으로 동작하게 했습니다
BASE = Path(__file__).resolve().parent
# 2_dkt_learning.py 기준: padding=0, 오답=1, 정답=2.
# 시작 토큰은 사용하지 않으며 첫 문항은 입력에서 제외한다.

torch = None  # load_dkt() 에서 import 성공하면 채워짐 (torch 가 없어도 서버는 켜지도록 지연 import)
DKT = None
MODEL, LOAD_ERROR, DKT_INFO = None, "", {}
ITEM2IDX, MAP_ERROR, MAP_SRC = {}, "", ""
_bkt_obj, BKT_PARAMS, BKT_ERROR, BKT_INFO = None, {}, "", {}


def find_file(*names):
    for d in (BASE / "models", BASE / "model", BASE):
        for name in names:
            if (d / name).is_file():
                return d / name
    return None


def find_map_in(obj):
    """체크포인트 안에 문항 id 매핑이 들어 있으면 꺼낸다."""
    if not isinstance(obj, dict):
        return None
    for k, v in obj.items():
        if isinstance(k, str) and isinstance(v, dict) and v and any(
                t in k.lower() for t in ("item2idx", "item_map", "item_to_idx", "problem2idx", "id2idx", "item_dict")):
            return v
    for v in obj.values():
        r = find_map_in(v)
        if r:
            return r
    return None


# ── DKT ──
def _load_item_map(ckpt):
    """문항 id → 인덱스 매핑 (모델과 별도로 로드)"""
    global ITEM2IDX, MAP_ERROR, MAP_SRC
    ITEM2IDX, MAP_ERROR, MAP_SRC = {}, "", ""
    try:
        path = find_file("item2idx.json", "item2idx.csv")
        if path is not None and path.suffix == ".json":
            raw = json.loads(path.read_text(encoding="utf-8"))
            MAP_SRC = path.name
        elif path is not None:  # csv: 앞 두 열 = (문항 id, 인덱스). 헤더가 있어도 숫자가 아닌 행은 건너뜀
            df = pd.read_csv(path, header=None, dtype=str)
            if df.shape[1] < 2:
                raise ValueError(f"{path.name} 에 열이 2개 이상 있어야 해요 (문항 id, 인덱스)")
            raw = {str(k).strip(): v for k, v in zip(df.iloc[:, 0], df.iloc[:, 1])
                   if str(v).strip().lstrip("-").isdigit()}
            MAP_SRC = path.name
        else:
            raw = find_map_in(ckpt)  # 파일이 없으면 체크포인트 안에서 찾아본다
            MAP_SRC = "체크포인트 내부"
            if not raw:
                raise FileNotFoundError("models/item2idx.json(.csv) 이 없고, 체크포인트 안에서도 문항 매핑을 찾지 못했어요")
        ITEM2IDX = {str(k): int(v) for k, v in raw.items()}
        sample = ", ".join(f"{k}→{v}" for k, v in list(ITEM2IDX.items())[:3])
        print(f"[DKT] ✓ 문항 매핑 {len(ITEM2IDX)}개 로드 ({MAP_SRC}) 예: {sample}")
        if MODEL is not None and ITEM2IDX and max(ITEM2IDX.values()) >= DKT_INFO["items"]:
            print(f"[DKT] ! 매핑의 최대 인덱스({max(ITEM2IDX.values())})가 모델 문항 수({DKT_INFO['items']})를 넘어요. "
                  "item2idx 가 이 모델과 같은 학습에서 나온 파일인지 확인하세요.")
    except Exception as e:
        MAP_ERROR = f"{type(e).__name__}: {e}"
        print(f"[DKT] ✗ 문항 매핑 로드 실패: {MAP_ERROR}")


def load_dkt():
    global torch, DKT, MODEL, LOAD_ERROR, DKT_INFO
    MODEL, LOAD_ERROR, DKT_INFO = None, "", {}
    ckpt = {}
    try:
        import torch as _torch
        from dkt import DKT as _DKT
        torch, DKT = _torch, _DKT

        ckpt_path = find_file("dkt_model.pth", "dkt_model.pt")
        if ckpt_path is None:
            raise FileNotFoundError("models/dkt_model.pth 파일이 없어요")

        # 직접 학습·저장한 파일만 weights_only=False 로 불러올 것 (출처를 모르는 파일에는 쓰지 말 것)
        ckpt = torch.load(ckpt_path, map_location="cpu", weights_only=False)
        if isinstance(ckpt, dict):
            print("[DKT] 체크포인트 키:", list(ckpt.keys())[:15])
            for k in ("model_config", "train_config", "best_val_auc", "epoch"):
                if k in ckpt:
                    print(f"[DKT] {k} =", str(ckpt[k])[:600])
            sd = next((ckpt[k] for k in ("model_state_dict", "state_dict", "model") if k in ckpt), ckpt)
        else:
            sd = ckpt
        if isinstance(sd, torch.nn.Module):  # 모델 전체를 저장한 경우
            sd = sd.state_dict()

        # 하이퍼파라미터는 가중치 모양에서 자동 추론 (직접 맞출 필요 없음)
        num_items, emb_dim = sd["item_emb.weight"].shape
        hidden_dim = sd["gru.weight_hh_l0"].shape[1]
        num_layer = len([k for k in sd if k.startswith("gru.weight_ih_l") and "reverse" not in k])
        n_ans = sd["answer_emb.weight"].shape[0]

        model = DKT(num_items, emb_dim, hidden_dim, num_layer)
        model.load_state_dict(sd)
        model.eval()
        MODEL = model
        DKT_INFO = {"file": ckpt_path.name, "items": int(num_items), "emb": int(emb_dim),
                    "hidden": int(hidden_dim), "layers": int(num_layer), "answer_tokens": int(n_ans)}
        print(f"[DKT] ✓ 모델 로드 완료 ({ckpt_path.name}): items={num_items}, emb={emb_dim}, "
              f"hidden={hidden_dim}, layers={num_layer}")

    except Exception as e:
        LOAD_ERROR = f"{type(e).__name__}: {e}"
        print(f"[DKT] ✗ 모델 로드 실패 → 가벼운 계산식으로 대체: {LOAD_ERROR}")
    _load_item_map(ckpt)


# ── BKT ──
# 어떤 형태로 저장했든 개념(skill)별 파라미터 {L0, T, G, S, F} 로 정리해서 쓴다.
#   L0=초기 지식, T=학습, G=추측, S=실수, F=망각(없으면 0)
DEFAULT_BKT = {"L0": .30, "T": .15, "G": .22, "S": .10, "F": 0.0}
_ALIAS = {"L0": ("l0", "prior", "p_init", "pl0", "init", "p_l0"),
          "T": ("t", "learn", "learns", "p_transit", "transit", "pt", "p_t"),
          "G": ("g", "guess", "guesses", "p_guess", "pg"),
          "S": ("s", "slip", "slips", "p_slip", "ps"),
          "F": ("f", "forget", "forgets", "p_forget")}


def _norm_params(d):
    """{'prior':..,'learns':..} 같은 사전 → {'L0','T','G','S','F'}. 필수값(L0,T,G,S)이 없으면 None."""
    low = {str(k).lower(): v for k, v in d.items()}
    out = dict(DEFAULT_BKT)
    found = 0
    for key, names in _ALIAS.items():
        for n in names:
            if n in low and isinstance(low[n], (int, float)):
                out[key] = float(low[n])
                found += key != "F"
                break
    return out if found == 4 else None


def extract_bkt_params(obj):
    # (a) pyBKT Model 객체: params() → (skill, param, class, value)
    if hasattr(obj, "params") and callable(obj.params):
        df = obj.params().reset_index()
        cols = {str(c).lower(): c for c in df.columns}
        key_of = {"prior": "L0", "learns": "T", "guesses": "G", "slips": "S", "forgets": "F"}
        out = {}
        for _, r in df.iterrows():
            k = key_of.get(str(r[cols["param"]]).lower())
            if k:
                out.setdefault(str(r[cols["skill"]]), dict(DEFAULT_BKT))[k] = float(r[cols["value"]])
        if out:
            return out
    # (b) 사전: {skill: {prior:..,...}} 또는 한 겹 감싼 형태 {'params': {skill: {...}}}
    if isinstance(obj, dict):
        out = {}
        for sk, v in obj.items():
            if isinstance(v, dict):
                p = _norm_params(v)
                if p:
                    out[str(sk)] = p
        if out:
            return out
        for v in obj.values():
            if isinstance(v, dict):
                r = extract_bkt_params(v)
                if r:
                    return r
    # (c) 표(DataFrame): skill 열 + 파라미터 열
    if hasattr(obj, "columns") and hasattr(obj, "iterrows"):
        cols = {str(c).lower(): c for c in obj.columns}
        sk_col = next((cols[c] for c in ("skill", "skill_id", "skill_name", "concept") if c in cols), None)
        if sk_col is not None:
            out = {}
            for _, r in obj.iterrows():
                p = _norm_params({str(c): r[c] for c in obj.columns})
                if p:
                    out[str(r[sk_col])] = p
            if out:
                return out
    return {}


def bkt_final_mastery(seq, p):
    """한 개념의 정오답(0/1) 시퀀스 → 최종 숙달 확률"""
    L = p["L0"]
    for c in seq:
        if c:
            post = L * (1 - p["S"]) / (L * (1 - p["S"]) + (1 - L) * p["G"])
        else:
            post = L * p["S"] / (L * p["S"] + (1 - L) * (1 - p["G"]))
        L = post * (1 - p["F"]) + (1 - post) * p["T"]
    return L


def load_bkt():
    global _bkt_obj, BKT_PARAMS, BKT_ERROR, BKT_INFO
    _bkt_obj, BKT_PARAMS, BKT_ERROR, BKT_INFO = None, {}, "", {}
    try:
        path = find_file("bkt_model.pkl")
        if path is None:
            raise FileNotFoundError("models/bkt_model.pkl 파일이 없어요")
        with open(path, "rb") as f:
            obj = pickle.load(f)  # 직접 만든 파일만 불러올 것 (pyBKT 모델이면 pyBKT 설치 필요)
        print(f"[BKT] 불러온 객체 타입: {type(obj).__module__}.{type(obj).__name__}")
        if isinstance(obj, dict):
            print("[BKT] 최상위 키(앞 10개):", list(obj.keys())[:10])
        params = {}
        try:  # 파라미터 추출은 '검산용'이라 실패해도 서버는 계속 동작
            params = extract_bkt_params(obj)
        except Exception as ex:
            print("[BKT] 파라미터 추출 건너뜀:", ex)
        if not params and not hasattr(obj, "predict"):
            raise ValueError("pyBKT Model(predict 메서드)도, 파라미터 사전도 아니에요. 위에 찍힌 타입·키를 확인하세요.")
        _bkt_obj, BKT_PARAMS = obj, params
        n_fit = len(getattr(obj, "fit_model", {}) or {})
        BKT_INFO = {"file": path.name, "fit_skills": n_fit, "param_skills": len(params),
                    "pybkt": hasattr(obj, "predict")}
        print(f"[BKT] ✓ 모델 로드 완료 ({path.name}): 학습된 개념 수(fit_model)={n_fit}, 추출한 파라미터={len(params)}개")
    except Exception as e:
        BKT_ERROR = f"{type(e).__name__}: {e}"
        print(f"[BKT] ✗ 모델 로드 실패 → 가벼운 계산식으로 대체: {BKT_ERROR}")


# ── 대리 문항(proxy) 매핑 ──
# 화면 문항 id → 같은 개념·비슷한 정답률의 학습 문항 (build_proxy_map.py 로 생성)
PROXY, PROXY_ERROR = {}, ""
#CALIB_BETA = 1.0  # Eq.3 난이도 보정 강도: 화면 문항 p0 와 대리 문항 정답률 차이를 로짓으로 반영 (0 이면 보정 안 함)


def load_proxy():
    global PROXY, PROXY_ERROR
    PROXY, PROXY_ERROR = {}, ""
    try:
        path = find_file("proxy_map.json")
        if path is None:
            raise FileNotFoundError("models/proxy_map.json 파일이 없어요")
        raw = json.loads(path.read_text(encoding="utf-8"))
        for k, v in raw.items():
            if not {"assessmentItemID", "item", "knowledgeTag", "p_train", "p0"} <= set(v):
                raise ValueError(f"{k}: 필요한 값이 빠져 있어요")
        items = [v["item"] for v in raw.values()]
        if len(items) != len(set(items)):
            raise ValueError("서로 다른 화면 문항이 같은 대리 문항을 쓰고 있어요")
        PROXY = {str(k): v for k, v in raw.items()}
        print(f"[PROXY] ✓ 대리 문항 {len(PROXY)}개 로드 ({path.name})")
    except Exception as e:
        PROXY_ERROR = f"{type(e).__name__}: {e}"
        print(f"[PROXY] ✗ 대리 문항 매핑 로드 실패: {PROXY_ERROR}")


def print_status():
    """서버 시작 때 한 번, 무엇이 실제로 로드됐는지 요약"""
    def mark(ok):
        return "✓" if ok else "✗"

    bank = {"csv": "CSV 문제은행", "builtin": "내장 중2 문항"}.get(BANK_SOURCE, "내장 문항으로 대체 (CSV 로드 실패)")
    print("=" * 56)
    print(" ZPD 내비 시작 상태")
    print(f"  {mark(BANK_SOURCE in ('csv', 'builtin'))} 문제은행 : {bank} (진단 {len(DIAG)}문항 / 추천 풀 {len(POOL)}문항)")
    print(f"  {mark(MODEL is not None)} DKT 모델 : "
          + (f"로드됨 ({DKT_INFO.get('file')})" if MODEL is not None else f"사용 안 함 ({LOAD_ERROR})"))
    print(f"  {mark(bool(PROXY))} 대리 문항 : "
          + (f"{len(PROXY)}개 (화면 문항 → 학습 문항)" if PROXY else f"없음 ({PROXY_ERROR})"))
    print(f"  {mark(bool(ITEM2IDX))} 문항 매핑 : "
          + (f"{len(ITEM2IDX)}개 ({MAP_SRC})" if ITEM2IDX else f"없음 ({MAP_ERROR})"))
    print(f"  {mark(_bkt_obj is not None)} BKT 모델 : "
          + (f"로드됨 ({BKT_INFO.get('file')}, 개념 {max(BKT_INFO.get('fit_skills', 0), BKT_INFO.get('param_skills', 0))}개)"
             if _bkt_obj is not None
             else f"사용 안 함 ({BKT_ERROR})"))
    print("  ※ /api/analyze: 학습 파라미터/모델 우선, 실패 시 대체. 실제 사용 여부는 응답 meta.analysis_status 확인")
    print("=" * 56)


@app.on_event("startup")
def on_startup():
    load_problem_bank()
    load_dkt()
    load_bkt()
    load_proxy()
    print_status()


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
    "rat": {"expr": .15},
    "expr": {"ineq": .25, "sys": .20, "func": .10},
    "ineq": {"sys": .15, "func": .10},
    "sys": {"func": .25, "ineq": .10},
    "func": {"sys": .10},
}


def run_dkt(trace, mastery):
    """반환: 개념별 정답 확률 pc"""
    hid = {c["id"]: 0.0 for c in CONCEPTS}
    for c, r, prior, mast in trace:
        p_prev = sig(1.2 * hid[c] + .8 * lgt(p_bkt(prior)))
        z = .30 + .40 * abs(r - p_prev)  # 예측이 빗나갈수록 많이 갱신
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
def analyze(resp, responses=None):
    """실제 학습 파라미터/모델 우선. 실패 및 개념 미매칭은 명시적으로 대체."""
    responses = responses or []
    mastery, trace = run_bkt(resp)
    status = {"bkt": "fallback", "dkt": "fallback", "bank": BANK_SOURCE,
              "errors": [], "bkt_concepts": {}}
    for c in CONCEPTS:
        cid = c["id"]
        try:
            # 이 개념의 진단 응답을 대리 문항의 knowledgeTag 별로 묶어, 태그마다 학습된 BKT 로 계산
            by_tag = {}
            for r in responses:
                if r.concept != cid:
                    continue
                px = PROXY.get(str(r.question_id))
                if px is None:
                    raise ValueError(PROXY_ERROR or f"{r.question_id} 의 대리 문항이 없습니다")
                by_tag.setdefault(str(px["knowledgeTag"]), []).append(int(r.correct))
            if not by_tag:
                raise ValueError("이 개념의 진단 응답이 없습니다")
            values = []
            for tag, seq in by_tag.items():
                if tag not in BKT_PARAMS:
                    raise ValueError(BKT_ERROR or f"태그 {tag} 가 학습된 BKT 에 없습니다")
                p = BKT_PARAMS[tag]
                if not all(math.isfinite(float(p[k])) and 0 <= float(p[k]) <= 1
                           for k in ("L0", "T", "G", "S", "F")):
                    raise ValueError(f"태그 {tag} BKT 파라미터 범위 오류")
                values.append(bkt_final_mastery(seq, p))
            value = sum(values) / len(values)  # 개념 숙달도 = 태그별 숙달도 평균
            if not math.isfinite(value):
                raise ValueError("BKT 결과가 유한한 수가 아닙니다")
            mastery[cid] = value
            status["bkt_concepts"][cid] = {"source": "trained", "tags": list(by_tag)}
        except Exception as e:
            status["bkt_concepts"][cid] = {"source": "fallback", "reason": str(e)}
            status["errors"].append(f"BKT {c['name']}: {e}")
    count = sum(v["source"] == "trained" for v in status["bkt_concepts"].values())
    status["bkt"] = "trained" if count == len(CONCEPTS) else ("partial" if count else "fallback")
    concepts = []
    for c in CONCEPTS:
        rs = [r for cc, r in resp if cc == c["id"]]
        source = status["bkt_concepts"][c["id"]]["source"]
        concepts.append({**c, "mastery": mastery[c["id"]],
                         "weak": mastery[c["id"]] < WEAK,
                         "right": sum(rs), "total": len(rs), "source": source})
    target = min(CONCEPTS, key=lambda c: mastery[c["id"]])["id"]
    # 현재 제출된 문항 제외. 이전 세션 이력 제외는 DB 연동 필요.
    seen = {str(r.question_id) for r in responses}
    candidates = [q for q in POOL if q["c"] == target and str(q["id"]) not in seen]
    if not candidates:
        status["errors"].append("최저 숙달 개념에 미풀이 후보가 없습니다.")
    predictions, raw_dkt = {}, {}
    if candidates:
        try:
            load_dkt_input_config()
            if not PROXY:
                raise ValueError(f"대리 문항 매핑이 없습니다: {PROXY_ERROR}")
            # 일부 이력이나 후보를 조용히 누락하지 않는다.
            ids = [str(r.question_id) for r in responses] + [str(q["id"]) for q in candidates]
            missing = [qid for qid in ids if qid not in PROXY]
            if missing:
                raise ValueError(f"대리 문항이 없는 화면 문항 {len(missing)}개 (예: {missing[:5]})")
            pid = {qid: PROXY[qid]["assessmentItemID"] for qid in ids}
            back = {v: k for k, v in pid.items()}
            result = dkt_predict(DktReq(
                responses=[Resp(question_id=pid[str(r.question_id)], concept=r.concept, correct=r.correct)
                           for r in responses],
                candidates=[Cand(question_id=pid[str(q["id"])], concept=q["c"], difficulty=q["p0"])
                            for q in candidates]))
            raw_dkt = {back[str(x["question_id"])]: float(x["probability"]) for x in result["predictions"]}
            if len(raw_dkt) != len(candidates) or any(
                    not math.isfinite(p) or not 0 <= p <= 1 for p in raw_dkt.values()):
                raise ValueError("DKT 예측 개수 또는 확률이 올바르지 않습니다.")
            # Eq.3 난이도 보정: 화면 문항 정답률(p0)과 대리 문항 정답률(p_train)의 로짓 차이만큼 이동
            # for q in candidates:
            #     qid = str(q["id"])
            #     shift = CALIB_BETA * (lgt(q["p0"]) - lgt(PROXY[qid]["p_train"]))
            #     predictions[qid] = sig(lgt(raw_dkt[qid]) + shift)
            # status["dkt"] = "trained"
        except Exception as e:
            predictions, raw_dkt = {}, {}
            detail = e.detail if isinstance(e, HTTPException) else str(e)
            status["errors"].append(f"DKT: {detail}")
    # 대체값은 학습 DKT가 아닌 기존 개발용 수식.
    pc = run_dkt(trace, mastery)
    ranked = []
    for q in candidates:
        p = predictions[str(q["id"])] if predictions else predict(q, pc)
        ranked.append((abs(p - ZPD), str(q["id"]), p, q))
    ranked.sort(key=lambda t: (t[0], t[1]))
    recommended = [{"id": q["id"], "concept": q["c"], "concept_name": NAME[q["c"]],
                    "question": q["q"], "options": q["o"], "answer": q["a"],
                    "explanation": q["ex"], "p": p, "delta": delta,
                    "p_dkt": raw_dkt.get(str(q["id"])), "source": status["dkt"]} for delta, _, p, q in ranked[:5]]
    return {"total": len(resp), "correct": sum(r for _, r in resp),
            "concepts": concepts, "candidate_count": len(candidates), "recommended": recommended,
            "meta": {"zpd": ZPD, "weak": WEAK, "bkt": BKT, "calib_beta": CALIB_BETA,
                     "target_concept": target, "analysis_status": status}}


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
    ids = [a.id for a in body.answers]
    if len(ids) != len(set(ids)) or set(ids) != {str(q["id"]) for q in DIAG}:
        raise HTTPException(422, "진단 문항 ID가 다르거나 중복되었습니다. 진단을 다시 시작해 주세요.")
    got = {a.id: a.choice for a in body.answers}
    resp = []
    for q in DIAG:
        if q["id"] not in got:
            raise HTTPException(422, "모든 문항에 답해야 해요.")
        if got[q["id"]] not in range(len(q["o"])):
            raise HTTPException(422, "보기 번호가 올바르지 않아요.")
        resp.append((q["c"], int(got[q["id"]] == q["a"])))
    responses = [Resp(question_id=str(q["id"]), concept=q["c"],
                      correct=int(got[q["id"]] == q["a"])) for q in DIAG]
    return analyze(resp, responses)


# ───────── 학습 모델 직접 호출 API (로드 확인·검증용) ─────────
class Resp(BaseModel):
    question_id: str
    concept: str = ""
    correct: int  # 1 정답, 0 오답


class Cand(BaseModel):
    question_id: str
    concept: str = ""
    difficulty: float = 0.6


class DktReq(BaseModel):
    responses: list[Resp]  # 진단 응답(푼 순서대로)
    candidates: list[Cand]  # 정답 확률을 예측할 후보 문항


class BktReq(BaseModel):
    responses: list[Resp]  # 진단 응답(푼 순서대로)


@app.get("/api/health")
@app.get("/api/dkt/health")
def health():
    return {
        "question_bank": BANK_SOURCE, "diagnosis_count": len(DIAG), "pool_count": len(POOL),
        "model_loaded": MODEL is not None, "model_error": LOAD_ERROR, "dkt": DKT_INFO,
        "mapped_items": len(ITEM2IDX), "map_error": MAP_ERROR,
        "proxy_items": len(PROXY), "proxy_error": PROXY_ERROR,
        "bkt_loaded": _bkt_obj is not None, "bkt_skills": len(BKT_PARAMS), "bkt_error": BKT_ERROR,
    }


@app.post("/api/bkt/diagnose")
def bkt_diagnose(req: BktReq):
    """개념별 응답 시퀀스 → 숙달도. pyBKT 모델이면 predict, 아니면 추출한 파라미터로 직접 계산"""
    if _bkt_obj is None:
        raise HTTPException(503, f"BKT 모델을 불러오지 못했어요: {BKT_ERROR}")

    seqs = {}
    for r in req.responses:  # 개념별로 푼 순서 유지
        seqs.setdefault(str(r.concept), []).append(1 if r.correct else 0)

    use_pybkt = hasattr(_bkt_obj, "predict")
    fit_skills = {str(k) for k in (getattr(_bkt_obj, "fit_model", None) or {}).keys()} if use_pybkt else set()
    known = [c for c in seqs if c in fit_skills]  # 학습 때 본 개념만 pyBKT 에 넣을 수 있음

    mastery, trained = {}, {}
    if known:
        rows = [{"user_id": "demo", "skill_name": c, "correct": a, "order_id": i}
                for c in known for i, a in enumerate(seqs[c])]
        pred = _bkt_obj.predict(data=pd.DataFrame(rows))
        last = pred.groupby("skill_name")["state_predictions"].last()
        for c in known:
            mastery[c] = round(float(last[c]), 4)
            trained[c] = True
    for c, seq in seqs.items():  # pyBKT 에 없는 개념은 추출한 파라미터(없으면 기본값)로 계산
        if c not in mastery:
            p = BKT_PARAMS.get(c)
            mastery[c] = round(bkt_final_mastery(seq, p or DEFAULT_BKT), 4)
            trained[c] = p is not None

    # 검산용: 추출한 파라미터로 직접 계산한 값 (pyBKT 값과 비교해 보세요)
    check = {c: round(bkt_final_mastery(seq, BKT_PARAMS[c]), 4) for c, seq in seqs.items() if c in BKT_PARAMS}
    return {"mastery": mastery, "trained": trained, "check": check}


def load_dkt_input_config():
    """제공된 2_dkt_learning.py와 dkt.py의 입력/출력 규약.
    가중치도 반드시 동일 전처리 및 모델 구조로 학습된 것이어야 함.
    """
    if MODEL is None:
        raise ValueError(f"DKT 모델 로드 실패: {LOAD_ERROR}")
    if DKT_INFO.get("answer_tokens") != 3:
        raise ValueError("제공된 학습 코드와 정오답 임베딩 크기가 다릅니다 (기대: 3)")
    return {"incorrect_token": 1, "correct_token": 2, "output": "logits",
            "layout": "current_item_previous_answer_skip_first"}


@app.post("/api/dkt/predict")
def dkt_predict(req: DktReq):
    if MODEL is None:
        raise HTTPException(503, f"DKT 모델을 불러오지 못했어요: {LOAD_ERROR}")
    if not ITEM2IDX:
        raise HTTPException(503, f"문항 id 매핑이 없어요: {MAP_ERROR}")

    try:
        config = load_dkt_input_config()
    except Exception as e:
        raise HTTPException(503, str(e))
    for r in req.responses:
        if r.correct not in (0, 1):
            raise HTTPException(422, "correct는 0 또는 1이어야 합니다")
    all_ids = [r.question_id for r in req.responses] + [c.question_id for c in req.candidates]
    invalid = [qid for qid in all_ids if qid not in ITEM2IDX or
               not 0 <= ITEM2IDX[qid] < DKT_INFO["items"]]
    if invalid:
        raise HTTPException(422, f"DKT 매핑 누락 또는 인덱스 범위 오류: {invalid[:5]}")
    # 문항 ID를 검증한 뒤 추론
    hist = [(ITEM2IDX[r.question_id], r.correct) for r in req.responses if r.question_id in ITEM2IDX]
    cands = [c for c in req.candidates if c.question_id in ITEM2IDX]
    if not hist or not cands:
        return {"predictions": [], "note": "매핑에 없는 문항이라 예측하지 못했어요 (진단 문항 또는 후보 문항의 id가 item2idx에 없음)"}

    items_h = [i for i, _ in hist]
    ans_h = [config["correct_token"] if a else config["incorrect_token"] for _, a in hist]
    n = len(cands)

    # 학습 make_dkt_io: (item[i], answer[i-1]+1), i=1부터 시작.
    # 이력 q1...qN과 후보 q* -> 문항 q2...qN,q* / 답 a1+1...aN+1.
    # q1은 모델 문항 입력에서 제외되지만 a1은 첫 입력의 이전 정오답으로 사용됨.
    items = torch.tensor([items_h[1:] + [ITEM2IDX[c.question_id]] for c in cands], dtype=torch.long)
    answers = torch.tensor([ans_h] * n, dtype=torch.long)

    with torch.no_grad():
        logits = MODEL(items, answers)  # (n, 시퀀스 길이)
        if logits.ndim != 2 or logits.shape != items.shape:
            raise HTTPException(503, "DKT 출력 모양이 기대한 (batch, sequence)와 다릅니다")
        last = logits[:, -1]
        probs = (torch.sigmoid(last) if config["output"] == "logits" else last).tolist()
        if any(not math.isfinite(p) or not 0 <= p <= 1 for p in probs):
            raise HTTPException(503, "DKT 출력 확률이 올바르지 않습니다")

    return {"predictions": [
        {"question_id": c.question_id, "probability": round(p, 4)} for c, p in zip(cands, probs)
    ]}


# 프론트도 서버 주소(http://127.0.0.1:8000)에서 바로 열고 싶을 때 (Live Server 안 써도 됨)
FRONT = Path(__file__).resolve().parent.parent / "front"
if FRONT.is_dir():
    app.mount("/", StaticFiles(directory=FRONT, html=True), name="front")