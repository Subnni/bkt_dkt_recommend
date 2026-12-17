"""대리 문항(proxy) 매핑 생성 스크립트

화면에 보여줄 문항(원문 있음) → 같은 knowledgeTag 안에서 정답률이 가장 가까운
학습 데이터 문항(assessmentItemID / DKT item 인덱스)을 하나씩 짝지어 준다.

실행 예:
  python build_proxy_map.py \
      --train ../data/sample/bkt_dkt_train.csv \
      --mapping models/assessmentItemID_item_mapping.csv \
      --display data/display_items.csv \
      --out models

입력
  --train    학습 응답 로그. 필요한 열: item(또는 assessmentItemID), knowledgeTag, answerCode
  --mapping  assessmentItemID,item  (DKT 학습에 쓴 item2idx)
  --stats    (--train 대신) 이미 만든 item_stats.csv
  --display  화면용 문항 목록. 필요한 열: id, p0(예상 정답률 0~1), 그리고
             knowledgeTag 또는 concept(서비스 개념 id) 중 하나
             (--display 를 빼면 1단계 통계 파일만 만든다)
  --concepts concept_tags.json  {"개념id": {"name": ..., "tags": [태그, ...]}}

출력 (--out 폴더)
  item_stats.csv   문항별 태그·학년·응답 수·정답률(축소 추정)
  tag_summary.csv  학년별 태그 목록(문항 수, 평균 정답률) → 5개 서비스 개념에 태그를 고를 때 사용
  proxy_map.json   {화면 문항 id: {"assessmentItemID", "item", "knowledgeTag", "p_train", "p0"}}
"""
import argparse
import json
from pathlib import Path

import pandas as pd

SHRINK_K = 20      # 응답 수가 적은 문항의 정답률을 태그 평균 쪽으로 당기는 강도
MIN_RESP = 30      # 대리 문항 후보가 되려면 필요한 최소 응답 수


def load_mapping(path: Path) -> pd.DataFrame:
    m = pd.read_csv(path, dtype={"assessmentItemID": str})
    if not {"assessmentItemID", "item"} <= set(m.columns):
        raise ValueError(f"{path.name}: assessmentItemID,item 열이 필요합니다")
    if m["item"].duplicated().any() or m["assessmentItemID"].duplicated().any():
        raise ValueError(f"{path.name}: 중복된 ID 또는 인덱스가 있습니다")
    # ID 형식: A + 학년구간 2자리(01=초1 … 08=중2, 09=중3) + 나머지
    m["grade"] = m["assessmentItemID"].str[1:3]
    return m


def item_stats(train: Path, mapping: pd.DataFrame) -> pd.DataFrame:
    df = pd.read_csv(train)
    if "item" not in df.columns:
        if "assessmentItemID" not in df.columns:
            raise ValueError("학습 로그에 item 또는 assessmentItemID 열이 필요합니다")
        df = df.merge(mapping[["assessmentItemID", "item"]], on="assessmentItemID", how="left")
    missing = df["item"].isna().sum()
    if missing:
        print(f"[경고] 매핑에 없는 응답 {missing}건은 제외합니다")
        df = df.dropna(subset=["item"])
    df["item"] = df["item"].astype(int)

    # 문항마다 태그가 하나인지 확인 (여러 개면 가장 많이 나온 태그 사용)
    tag_per_item = df.groupby("item")["knowledgeTag"].nunique()
    if (tag_per_item > 1).any():
        print(f"[경고] 태그가 여러 개인 문항 {int((tag_per_item > 1).sum())}개 → 최빈 태그로 통일")
    st = (df.groupby("item")
            .agg(knowledgeTag=("knowledgeTag", lambda s: s.mode().iat[0]),
                 n=("answerCode", "size"), correct=("answerCode", "sum"))
            .reset_index())
    st["raw_rate"] = st["correct"] / st["n"]

    # 태그 평균으로 축소 추정: (정답 + k·태그평균) / (n + k)
    tag_mean = st.groupby("knowledgeTag").apply(lambda g: g["correct"].sum() / g["n"].sum())
    st["tag_mean"] = st["knowledgeTag"].map(tag_mean)
    st["p_train"] = (st["correct"] + SHRINK_K * st["tag_mean"]) / (st["n"] + SHRINK_K)

    st = st.merge(mapping, on="item", how="left")
    return st[["assessmentItemID", "item", "grade", "knowledgeTag", "n", "raw_rate", "p_train"]]


def build_proxy(stats: pd.DataFrame, display: Path, concept_tags: dict | None) -> dict:
    """화면 문항마다 대리 문항 1개. 같은 대리 문항이 두 번 쓰이지 않게 한다.

    display 에 knowledgeTag 열이 있으면 그 태그 안에서,
    concept 열이 있으면 concept_tags.json 에 적힌 그 개념의 태그 전체에서 고른다.
    """
    disp = pd.read_csv(display)
    if not {"id", "p0"} <= set(disp.columns) or not ({"knowledgeTag", "concept"} & set(disp.columns)):
        raise ValueError(f"{display.name}: id, p0 와 knowledgeTag 또는 concept 열이 필요합니다")
    if "concept" in disp.columns and not concept_tags:
        raise ValueError("concept 열을 쓰려면 --concepts concept_tags.json 이 필요합니다")
    out, problems, used = {}, [], set()
    for _, r in disp.iterrows():
        if "concept" in disp.columns and not pd.isna(r.get("concept")):
            tags = [int(t) for t in concept_tags.get(str(r["concept"]), [])]
            where = f"개념 {r['concept']}"
        else:
            tags = [int(r["knowledgeTag"])]
            where = f"태그 {r['knowledgeTag']}"
        pool = stats[stats["knowledgeTag"].isin(tags) & ~stats["item"].isin(used)]
        cand = pool[pool["n"] >= MIN_RESP]
        if cand.empty and not pool.empty:
            print(f"[알림] {r['id']}: {where} 에 응답 {MIN_RESP}건 이상 문항이 없어 전체 문항에서 선택")
            cand = pool
        if cand.empty:
            problems.append(f"{r['id']}: {where} 에 쓸 수 있는 학습 문항이 없음")
            continue
        best = cand.iloc[(cand["p_train"] - float(r["p0"])).abs().argsort().iloc[0]]
        used.add(int(best["item"]))
        out[str(r["id"])] = {
            "assessmentItemID": best["assessmentItemID"],
            "item": int(best["item"]),
            "knowledgeTag": int(best["knowledgeTag"]),
            "p_train": round(float(best["p_train"]), 4),
            "p0": float(r["p0"]),
        }
    for p in problems:
        print("[누락]", p)
    return out


def main():
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--train", type=Path, help="학습 응답 로그 CSV")
    src.add_argument("--stats", type=Path, help="이미 만든 item_stats.csv (로그 대신 사용)")
    ap.add_argument("--mapping", type=Path, help="--train 을 쓸 때 필요")
    ap.add_argument("--display", type=Path)
    ap.add_argument("--concepts", type=Path, help="concept_tags.json (display 에 concept 열을 쓸 때)")
    ap.add_argument("--out", default=Path("models"), type=Path)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)

    if a.train:
        if not a.mapping:
            ap.error("--train 을 쓸 때는 --mapping 이 필요합니다")
        stats = item_stats(a.train, load_mapping(a.mapping))
        stats.to_csv(a.out / "item_stats.csv", index=False, encoding="utf-8-sig")
    else:
        stats = pd.read_csv(a.stats, dtype={"grade": str, "assessmentItemID": str})

    summary = (stats.groupby(["grade", "knowledgeTag"])
                    .agg(items=("item", "size"), responses=("n", "sum"),
                         mean_rate=("p_train", "mean"))
                    .reset_index().sort_values(["grade", "knowledgeTag"]))
    summary.to_csv(a.out / "tag_summary.csv", index=False, encoding="utf-8-sig")
    g08 = summary[summary["grade"] == "08"]
    print(f"[통계] 문항 {len(stats)}개, 중2(08) 태그 {len(g08)}개 / 문항 {int(g08['items'].sum())}개")

    if a.display:
        concept_tags = None
        if a.concepts:
            raw = json.loads(a.concepts.read_text(encoding="utf-8"))
            concept_tags = {k: v["tags"] if isinstance(v, dict) else v for k, v in raw.items()}
        proxy = build_proxy(stats, a.display, concept_tags)
        (a.out / "proxy_map.json").write_text(json.dumps(proxy, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[완료] 대리 문항 {len(proxy)}개 → {a.out / 'proxy_map.json'}")


if __name__ == "__main__":
    main()
