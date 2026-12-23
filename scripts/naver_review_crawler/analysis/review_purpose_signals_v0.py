"""리뷰 본문에서 방문 목적·동행·인원 신호를 뽑아 점포 단위 비율로 만든다 (12-11, v0).

본문 정규식 신호(리뷰 한 건에 여러 개 가능)
  회식      회식·송년회·뒤풀이·회사 동료·팀원·부서·단체 방문
  데이트    데이트·남친/여친·애인·연인·와이프/남편·기념일·생일
  친구모임  친구들·동창·모임·수다
  가족      부모님·엄마/아빠·가족·아이·아기
  혼밥      혼밥·혼자·1인
  인원      'N명' 언급에서 숫자(한글 수사 포함)를 뽑아 6명 이상 여부
비교용으로 네이버 방문 정보 칩(visit_categories)의 회식·연인·친구·가족·혼자 비율도 같이 낸다.
평가: 감사 v6 150곳 라벨(평가용, 학습 안 함)로 태그별 AUC. 칸당 n≈30이라 방향만 본다.
출력: 데이터/가공/store_level/review_purpose_signals_v0.csv
실행: ~/.venvs/maximus/bin/python 분석/review_purpose_signals_v0.py
"""

import re
import sqlite3
from naver_visit_rows import VISIT_ROWS
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "수집/naver-review-crawler/crawler.db"
AUDIT = ROOT / "데이터/검토/store_level/tag_audit_v6/audit_answers_all150_20261210.csv"
OUT = ROOT / "데이터/가공/store_level/review_purpose_signals_v0.csv"

TEXT = {
    "회식": r"회식|송년회|망년회|신년회|뒤풀이|워크숍|팀원|팀\s*(?:모임|사람)|부서|회사\s*(?:사람|동료|분들|에서|끼리)|직장\s*동료|동료(?:들|분들)?(?:과|와|이랑|랑|끼리)|단체\s*(?:로|손님|모임|방문|예약|석)|대인원",
    "데이트": r"데이트|남친|여친|남자\s*친구|여자\s*친구|애인|연인|와이프|아내|남편|신랑|여보|기념일|생일|프로포즈|커플",
    "친구모임": r"친구들|친구(?:랑|와|이랑|끼리)|동창|모임|수다",
    "가족": r"부모님|엄마|아빠|어머니|아버지|가족|아이들?(?:과|와|이랑|랑|이)|아기|애기|딸|아들",
    "혼밥": r"혼밥|혼술|혼자(?:서)?|1\s*인\s*(?:메뉴|식사|석|주문)|일인",
}
KOR_NUM = {"두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10}
PARTY = re.compile(r"(?<![\d가-힣])(\d{1,2}|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*명\s*(?:이서|이|에서|과|와|정도|모임|방문|예약|식사|앉|왔|갔|단체|이상)")
CHIPS = {"칩_회식": "회식", "칩_연인": "연인・배우자", "칩_데이트": "데이트", "칩_친구": "친구", "칩_가족": "가족모임", "칩_혼자": "혼자", "칩_지인동료": "지인・동료"}


def party_size(text):
    sizes = [int(m) if m.isdigit() else KOR_NUM[m] for m in PARTY.findall(text)]
    return max(sizes) if sizes else np.nan


def build():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    r = pd.read_sql("select store_id, review_text from reviews", con)
    v = pd.read_sql(f"select store_id, visit_categories from ({VISIT_ROWS})", con)
    con.close()
    text = r.review_text.fillna("")
    f = pd.DataFrame({"store_id": r.store_id})
    for name, pattern in TEXT.items():
        f[name] = text.str.contains(pattern, regex=True)
    size = text.map(party_size)
    f["인원언급"] = size.notna()
    f["6명이상"] = size.ge(6)
    v = v[v.visit_categories.fillna("") != ""]
    c = pd.DataFrame({"store_id": v.store_id})
    for name, label in CHIPS.items():
        c[name] = v.visit_categories.str.contains(label, regex=False)
    g = f.groupby("store_id")
    out = g.mean().join(c.groupby("store_id").mean()).add_suffix("_비율")
    out["리뷰수"] = g.size()
    out["회식_건수"] = g["회식"].sum()
    out["데이트_건수"] = g["데이트"].sum()
    out["6명이상_건수"] = g["6명이상"].sum()
    return out


def evaluate(signals):
    a = pd.read_csv(AUDIT, encoding="utf-8-sig").dropna(subset=["y"]).join(signals, on="store_id")
    cols = [c for c in signals.columns if c.endswith("_비율")]
    rows = []
    for tag, g in a.groupby("tag"):
        for c in cols:
            x = g[c].fillna(0)
            rows.append({"tag": tag, "signal": c, "n": len(g), "yes": int(g.y.sum()),
                         "auc": roc_auc_score(g.y, x) if g.y.nunique() == 2 else np.nan,
                         "yes_mean": x[g.y == 1].mean(), "no_mean": x[g.y == 0].mean()})
    return pd.DataFrame(rows)


def main():
    signals = build()
    signals.round(4).to_csv(OUT, encoding="utf-8-sig")
    cover = signals[[c for c in signals.columns if c.endswith("_비율")]].gt(0).mean().round(3)
    print(f"점포 {len(signals):,}곳 · {OUT}\n신호가 1건이라도 있는 점포 비율\n{cover.to_string()}")
    ev = evaluate(signals)
    ev.to_csv(OUT.with_name("review_purpose_signals_v0_audit_eval.csv"), index=False, encoding="utf-8-sig")
    keep = {"단체 회식": ["회식", "6명이상", "인원언급", "칩_회식", "칩_지인동료", "가족", "혼밥"],
            "데이트·기념일": ["데이트", "칩_연인", "칩_데이트", "혼밥", "가족"],
            "감성 모임": ["친구모임", "칩_친구", "데이트", "회식", "혼밥"],
            "느좋": ["데이트", "친구모임", "칩_데이트", "혼밥"],
            "가성비 혼밥": ["혼밥", "칩_혼자", "회식", "데이트"]}
    for tag, names in keep.items():
        sub = ev[(ev.tag == tag) & ev.signal.isin([f"{n}_비율" for n in names])]
        print(f"\n== {tag} (n={sub.n.iloc[0]}, yes={sub.yes.iloc[0]})")
        print(sub[["signal", "auc", "yes_mean", "no_mean"]].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
