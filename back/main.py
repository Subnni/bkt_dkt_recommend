import pandas as pd
import torch
#import pymysql
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
#python interpreter 버전 3.1.1

import math
from pydantic import BaseModel

import json
from pathlib import Path

from dkt import DKT

BASE = Path(__file__).parent
CKPT_PATH = BASE /"models"/ "dkt_model.pth"         # 학습된 가중치 파일
ITEM_MAP_PATH = BASE /"models"/"item2idx.json"     # ← {"문항id": 인덱스} 형태
START_TOKEN = 2                            # answer_emb(3개)의 마지막 값: '이전 답 없음' (학습 때 쓴 값과 같아야 함)

#app = FastAPI(title="Temporary CSV Question Server")
def find(name):
    for d in (BASE / "models", BASE / "model", BASE):
        if (d / name).exists():
            return d / name
    return BASE / "models" / name
 
 
CKPT_PATH = find("dkt_model.pth")
ITEM_MAP_PATH = find("item2idx.json")
 
app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
 
 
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
 
 
# ───────── 1) 모델 로드 (서버 시작 시 1회) ─────────
MODEL, LOAD_ERROR, ckpt = None, "", {}
try:
    # 직접 학습·저장한 파일만 weights_only=False로 불러올 것 (출처를 모르는 파일에는 쓰지 말 것)
    ckpt = torch.load(CKPT_PATH, map_location="cpu", weights_only=False)
    if isinstance(ckpt, dict):
        print("[DKT] 체크포인트 키:", list(ckpt.keys())[:15])
        for k in ("model_config", "train_config", "best_val_auc", "epoch"):
            if k in ckpt:
                print(f"[DKT] {k} =", str(ckpt[k])[:600])
        sd = next((ckpt[k] for k in ("model_state_dict", "state_dict", "model") if k in ckpt), ckpt)
    else:
        sd = ckpt
    if isinstance(sd, torch.nn.Module):          # 모델 전체를 저장한 경우
        sd = sd.state_dict()
 
    # 하이퍼파라미터는 가중치 모양에서 자동 추론 (직접 맞출 필요 없음)
    num_items, emb_dim = sd["item_emb.weight"].shape
    hidden_dim = sd["gru.weight_hh_l0"].shape[1]
    num_layer = len([k for k in sd if k.startswith("gru.weight_ih_l") and "reverse" not in k])
 
    MODEL = DKT(num_items, emb_dim, hidden_dim, num_layer)
    MODEL.load_state_dict(sd)
    MODEL.eval()
    print(f"[DKT] 모델 로드 완료: items={num_items}, emb={emb_dim}, hidden={hidden_dim}, layers={num_layer}")
except Exception as e:
    LOAD_ERROR = f"{type(e).__name__}: {e}"
    print("[DKT] 모델 로드 실패:", LOAD_ERROR)
 
# ───────── 2) 문항 id → 인덱스 매핑 (모델과 별도로 로드) ─────────
ITEM2IDX, MAP_ERROR = {}, ""
try:
    if ITEM_MAP_PATH.exists():
        raw = json.loads(ITEM_MAP_PATH.read_text(encoding="utf-8"))
        src = str(ITEM_MAP_PATH)
    else:
        raw = find_map_in(ckpt)                  # json이 없으면 체크포인트 안에서 찾아본다
        src = "체크포인트 내부"
        if not raw:
            raise FileNotFoundError(f"{ITEM_MAP_PATH} 가 없고, 체크포인트 안에서도 문항 매핑을 찾지 못했어요")
    ITEM2IDX = {str(k): int(v) for k, v in raw.items()}
    print(f"[DKT] 문항 매핑 {len(ITEM2IDX)}개 로드 ({src})")
except Exception as e:
    MAP_ERROR = f"{type(e).__name__}: {e}"
    print("[DKT] 문항 매핑 로드 실패:", MAP_ERROR)
 
 
# ───────── 3) BKT 로드 (bkt_model.pkl) ─────────
# 어떤 형태로 저장했든 개념(skill)별 파라미터 {L0, T, G, S, F}로 정리해서 쓴다.
#   L0=초기 지식, T=학습, G=추측, S=실수, F=망각(없으면 0)
BKT_PATH = find("bkt_model.pkl")
DEFAULT_BKT = {"L0": .30, "T": .15, "G": .22, "S": .10, "F": 0.0}
BKT_PARAMS, BKT_ERROR = {}, ""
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
 
 
_bkt_obj = None
try:
    import pickle
    with open(BKT_PATH, "rb") as f:
        _bkt_obj = pickle.load(f)                 # 직접 만든 파일만 불러올 것 (pyBKT 설치 필요)
    print(f"[BKT] 불러온 객체 타입: {type(_bkt_obj).__module__}.{type(_bkt_obj).__name__}")
    if isinstance(_bkt_obj, dict):
        print("[BKT] 최상위 키(앞 10개):", list(_bkt_obj.keys())[:10])
    try:                                          # 파라미터 추출은 '검산용'이라 실패해도 서버는 계속 동작
        BKT_PARAMS = extract_bkt_params(_bkt_obj)
    except Exception as ex:
        print("[BKT] 파라미터 추출 건너뜀:", ex)
    if not BKT_PARAMS and not hasattr(_bkt_obj, "predict"):
        raise ValueError("pyBKT Model(predict 메서드)도, 파라미터 사전도 아니에요. 위에 찍힌 타입·키를 알려 주세요.")
    n_fit = len(getattr(_bkt_obj, "fit_model", {}) or {})
    print(f"[BKT] 학습된 개념 수(fit_model)={n_fit}, 추출한 파라미터={len(BKT_PARAMS)}개")
except Exception as e:
    BKT_ERROR = f"{type(e).__name__}: {e}"
    print("[BKT] 로드 실패:", BKT_ERROR)
 
 
def run_bkt(seq, p):
    """한 개념의 정오답(0/1) 시퀀스 → 최종 숙달 확률"""
    L = p["L0"]
    for c in seq:
        if c:
            post = L * (1 - p["S"]) / (L * (1 - p["S"]) + (1 - L) * p["G"])
        else:
            post = L * p["S"] / (L * p["S"] + (1 - L) * (1 - p["G"]))
        L = post * (1 - p["F"]) + (1 - post) * p["T"]
    return L
 
 
# ───────── 요청 형식 ─────────
class Resp(BaseModel):
    question_id: str
    concept: str = ""
    correct: int                           # 1 정답, 0 오답
 
class Cand(BaseModel):
    question_id: str
    concept: str = ""
    difficulty: float = 0.6
 
class Req(BaseModel):
    responses: list[Resp]                  # 진단 응답(푼 순서대로)
    bkt_mastery: dict[str, float] = {}     # 이 모델은 사용하지 않음
    candidates: list[Cand]                 # 정답 확률을 예측할 후보 문항
 
 
@app.get("/api/dkt/health")
def health():
    return {"model_loaded": MODEL is not None, "model_error": LOAD_ERROR,
            "mapped_items": len(ITEM2IDX), "map_error": MAP_ERROR,
            "bkt_skills": len(BKT_PARAMS), "bkt_error": BKT_ERROR}
 
 
class BktReq(BaseModel):
    responses: list[Resp]                  # 진단 응답(푼 순서대로)
 
 
@app.post("/api/bkt/diagnose")
def bkt_diagnose(req: BktReq):
    """extract_mastery()와 같은 방식: pyBKT predict → 개념별 마지막 state_predictions"""
    if _bkt_obj is None:
        raise HTTPException(503, f"BKT 모델을 불러오지 못했어요: {BKT_ERROR}")
    import pandas as pd
 
    seqs = {}
    for r in req.responses:                           # 개념별로 푼 순서 유지
        seqs.setdefault(str(r.concept), []).append(1 if r.correct else 0)
 
    fit_skills = {str(k) for k in (getattr(_bkt_obj, "fit_model", None) or {}).keys()}
    known = [c for c in seqs if c in fit_skills]      # 학습 때 본 개념만 pyBKT에 넣을 수 있음
 
    mastery, trained = {}, {}
    if known:
        rows = [{"user_id": "demo", "skill_name": c, "correct": a, "order_id": i}
                for c in known for i, a in enumerate(seqs[c])]
        pred = _bkt_obj.predict(data=pd.DataFrame(rows))
        last = pred.groupby("skill_name")["state_predictions"].last()
        for c in known:
            mastery[c] = round(float(last[c]), 4)
            trained[c] = True
    for c, seq in seqs.items():                       # 학습에 없던 개념은 기본 파라미터로 계산
        if c not in mastery:
            mastery[c] = round(run_bkt(seq, DEFAULT_BKT), 4)
            trained[c] = False
 
    # 검산용: 추출한 파라미터로 직접 계산한 값 (pyBKT 값과 비교해 보세요)
    check = {c: round(run_bkt(seq, BKT_PARAMS[c]), 4) for c, seq in seqs.items() if c in BKT_PARAMS}
    return {"mastery": mastery, "trained": trained, "check": check}
 
 
@app.post("/api/dkt/predict")
def predict(req: Req):
    if MODEL is None:
        raise HTTPException(503, f"DKT 모델을 불러오지 못했어요: {LOAD_ERROR}")
    if not ITEM2IDX:
        raise HTTPException(503, f"문항 id 매핑이 없어요: {MAP_ERROR}")
 
    # 문항id → 모델 인덱스. 매핑에 없는 문항은 건너뜀 (프론트가 빠진 문항은 로컬 값으로 채움)
    hist = [(ITEM2IDX[r.question_id], r.correct) for r in req.responses if r.question_id in ITEM2IDX]
    cands = [c for c in req.candidates if c.question_id in ITEM2IDX]
    if not hist or not cands:
        return {"predictions": [], "note": "매핑에 없는 문항이라 예측하지 못했어요 (진단 문항 또는 후보 문항의 id가 item2idx에 없음)"}
 
    items_h = [i for i, _ in hist]
    ans_h = [a for _, a in hist]
    n = len(cands)
 
    # 후보 문항마다 [진단 문항들..., 후보 문항] 시퀀스를 만들어 한 번에(배치) 추론
    # 입력 답안은 한 칸 밀어서 [START, a1, ..., aN] → 마지막 출력 = 후보 문항을 맞힐 확률
    items = torch.tensor([items_h + [ITEM2IDX[c.question_id]] for c in cands], dtype=torch.long)
    answers = torch.tensor([[START_TOKEN] + ans_h] * n, dtype=torch.long)
 
    with torch.no_grad():
        logits = MODEL(items, answers)     # (n, 시퀀스 길이)
        probs = torch.sigmoid(logits[:, -1]).tolist()
 
    return {"predictions": [
        {"question_id": c.question_id, "probability": round(p, 4)} for c, p in zip(cands, probs)
    ]}
 