"""DKT 체크포인트 점검: back 폴더에서 실행
    python check_ckpt.py
확인 내용
  1) 체크포인트 안에 무엇이 저장됐는지 (설정, 에폭, 검증 AUC, 가중치 이름·크기)
  2) 지금 dkt.py 구조로 그대로 불러와지는지 (빠진/남는 가중치)
  3) 문항 수가 item2idx.csv, proxy_map.json 과 맞는지
  4) 진단 문항 대리 인덱스로 실제 예측이 0~1 사이로 나오는지
"""
import json
from pathlib import Path

import torch

from dkt import DKT

BASE = Path(__file__).resolve().parent
CKPT = next((p for p in (BASE / "models" / "dkt_model.pth", BASE / "models" / "dkt_model.pt") if p.is_file()), None)
if CKPT is None:
    raise SystemExit("models/dkt_model.pth 가 없습니다")

ck = torch.load(CKPT, map_location="cpu", weights_only=False)  # 직접 학습한 파일만
print("=" * 60)
print("파일:", CKPT.name, "| 저장 형태:", type(ck).__name__)

if isinstance(ck, dict):
    print("최상위 키:", list(ck.keys()))
    for k in ("model_config", "train_config", "epoch", "best_epoch", "best_val_auc", "val_auc", "test_auc"):
        if k in ck:
            print(f"  {k} = {ck[k]}")
    sd = next((ck[k] for k in ("model_state_dict", "state_dict", "model") if k in ck), ck)
else:
    sd = ck
if isinstance(sd, torch.nn.Module):
    sd = sd.state_dict()

print("\n[가중치]")
for k, v in sd.items():
    print(f"  {k:28s} {tuple(v.shape)}")

# ── 지금 dkt.py 로 불러오기 ──
num_items, emb = sd["item_emb.weight"].shape
hidden = sd["gru.weight_hh_l0"].shape[1]
layers = len([k for k in sd if k.startswith("gru.weight_ih_l") and "reverse" not in k])
gru_in = sd["gru.weight_ih_l0"].shape[1]
print(f"\n[구조] items={num_items}, emb={emb}, hidden={hidden}, layers={layers}, GRU 입력={gru_in}"
      f" (emb×{gru_in / emb:g})")
if "concept_emb.weight" in sd:
    print("  ! concept_emb 가 있습니다 → 개념 임베딩을 쓰는 '다른 버전' 모델입니다. 지금 dkt.py(문항+정답만)와 다릅니다.")
if gru_in != emb * 2:
    print("  ! GRU 입력이 emb×2 가 아닙니다 → 지금 dkt.py 와 입력 구성이 다릅니다.")

model = DKT(num_items, emb, hidden, layers)
res = model.load_state_dict(sd, strict=False)
ok = not res.missing_keys and not res.unexpected_keys
print("\n[dkt.py 호환]", "✓ 그대로 불러와짐" if ok else "✗ 맞지 않음")
if res.missing_keys:
    print("  dkt.py 에는 있는데 체크포인트에 없음:", res.missing_keys)
if res.unexpected_keys:
    print("  체크포인트에는 있는데 dkt.py 에 없음:", res.unexpected_keys)

# ── 문항 수 대조 ──
print("\n[문항 매핑 대조]")
m = BASE / "models" / "item2idx.csv"
if m.is_file():
    import pandas as pd
    mp = pd.read_csv(m, dtype={"assessmentItemID": str})
    hi = int(mp["item"].max())
    print(f"  item2idx: {len(mp)}개, 최대 인덱스 {hi} / 모델 문항 수 {num_items}",
          "✓" if hi < num_items else "✗ 모델보다 큰 인덱스가 있음 → 다른 학습의 매핑")
else:
    print("  models/item2idx.csv 없음")

px = BASE / "models" / "proxy_map.json"
if px.is_file() and ok:
    proxy = json.loads(px.read_text(encoding="utf-8"))
    bad = [k for k, v in proxy.items() if not 0 <= v["item"] < num_items]
    print(f"  proxy_map: {len(proxy)}개", "✓ 모두 범위 안" if not bad else f"✗ 범위 밖 {bad}")

    # ── 실제 예측 한 번 ──
    model.eval()
    diag = [k for k in proxy if k.startswith("d")]
    cand = [k for k in proxy if not k.startswith("d")]
    if len(diag) >= 2 and cand:
        hist = [proxy[k]["item"] for k in sorted(diag, key=lambda s: int(s[1:]))]
        ans = [2 if i % 2 == 0 else 1 for i in range(len(hist))]  # 정답·오답 번갈아 (1=오답, 2=정답)
        items = torch.tensor([hist[1:] + [proxy[c]["item"]] for c in cand])
        answers = torch.tensor([ans] * len(cand))
        with torch.no_grad():
            p = torch.sigmoid(model(items, answers)[:, -1]).tolist()
        print("\n[예측 확인] 진단 10문항을 정답/오답 번갈아 풀었다고 가정")
        for c, v in zip(cand, p):
            print(f"  {c:4s} → {v:.3f}")
        spread = max(p) - min(p)
        print(f"  예측 범위 {min(p):.3f} ~ {max(p):.3f} (폭 {spread:.3f})",
              "✓ 문항마다 다르게 나옴" if spread > 0.05 else "! 거의 같은 값 → 모델이 문항을 잘 구분 못함")
print("=" * 60)
