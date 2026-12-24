"""재학습 후보 비교 실험: v1 vs LightGBM 재학습 vs LightGBM+최근가중치 vs PyTorch MLP(Gold) vs 경호 ③ 구성(원천 6피처).
학습 1~145일 / 조기·임계값 146~161일 / 테스트 162~182일(final). 백테스트: 161일까지 라벨 확정 가정."""
import json, pickle, sys, time, os
from pathlib import Path
import numpy as np, pandas as pd

REPO = Path(sys.argv[1]); RAW = Path(sys.argv[2]); V1 = Path(sys.argv[3]); OUT = Path(sys.argv[4])
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(REPO / "ml"))
from preprocessing.silver import build
from preprocessing.features import FeatureBuilder
from training.evaluate import policy_metrics, approve, metrics, pick_threshold
from training.torch_model import TorchMLPClassifier
import lightgbm as lgb
from sklearn.metrics import average_precision_score, roc_auc_score, precision_recall_curve

TR, ES, TE = (1, 145), (146, 161), (162, 182)
SEEDS = [42, 11, 101]
log = {"splits": {"train": TR, "es_threshold": ES, "test": TE}, "assumption": "백테스트: 161일까지 라벨 확정 가정"}
t0 = time.time()
tx = pd.read_csv(RAW / "train_transaction.csv.gz", low_memory=False)
ident = pd.read_csv(RAW / "train_identity.csv", low_memory=False)
s = build(tx, ident); del tx
print("silver", s.shape, round(time.time() - t0), flush=True)
inr = lambda r: s.day.between(*r)
tr, es, te = s[inr(TR)], s[inr(ES)], s[inr(TE)]
va = s[s.day.between(102, 130)]
log["counts"] = {k: {"rows": int(len(d)), "fraud": int(d.isFraud.sum()), "fraud_rate": float(d.isFraud.mean())}
                 for k, d in [("train", tr), ("es_threshold", es), ("test", te), ("v1_train_1_101", s[s.day.between(1, 101)])]}
log["counts"]["total"] = int(len(s))

def evaluate(name, y, p, amt, extra=None):
    pm = policy_metrics(y, p)
    pts = np.floor(p * 100)
    bands = {}
    for k, m in [("below71", pts < 71), ("pass71_81", (pts >= 71) & (pts < 81)), ("block81", pts >= 81)]:
        bands[k] = {"normal": int((m & (y == 0)).sum()), "fraud": int((m & (y == 1)).sum()),
                    "fraud_amt": float(amt[m & (y == 1)].sum())}
    r = {"model": name, "ap": float(average_precision_score(y, p)), "roc_auc": float(roc_auc_score(y, p)),
         "policy": pm, "bands": bands, **(extra or {})}
    print(name, f"AP={r['ap']:.4f}", bands, flush=True)
    return r

y_te = te.isFraud.values.astype(int); amt_te = te.TransactionAmt.values
results, scores = {}, pd.DataFrame({"TransactionID": te.TransactionID.values, "isFraud": y_te})

# ① v1 그대로 (v1 feature_builder + v1 모델)
import mlflow.lightgbm
fb1 = pickle.load(open(V1 / "artifacts/models/1/feature_builder.pkl", "rb"))
m1 = mlflow.lightgbm.load_model(str(next((V1 / "mlflow/artifacts/models").glob("m-*/artifacts"))))
p_va = m1.predict_proba(fb1.transform(va))[:, 1]
log["v1_sanity_valid_ap"] = float(average_precision_score(va.isFraud, p_va))
print("v1 valid AP (기대 0.6663):", log["v1_sanity_valid_ap"], flush=True)
p = m1.predict_proba(fb1.transform(te))[:, 1]; scores["v1"] = p
results["v1"] = evaluate("v1", y_te, p, amt_te)
# v1 기간별 (sim, final) 추이
log["v1_by_period"] = {}
for nm, r in [("valid_102_130", (102, 130)), ("sim_131_161", (131, 161)), ("test_162_182", TE)]:
    d = s[inr(r)]; pp = m1.predict_proba(fb1.transform(d))[:, 1]
    log["v1_by_period"][nm] = policy_metrics(d.isFraud.values, pp)

# 새 FeatureBuilder (1~145일 fit) → Gold
fb = FeatureBuilder().fit(tr)
Xtr, Xes, Xte = fb.transform(tr), fb.transform(es), fb.transform(te)
ytr, yes = tr.isFraud.values.astype(int), es.isFraud.values.astype(int)
log["n_features_new_builder"] = len(fb.feature_names)
log["same_feature_names_as_v1"] = fb.feature_names == fb1.feature_names
pw = float((ytr == 0).sum() / (ytr == 1).sum())
lgb_params = dict(n_estimators=800, learning_rate=0.05, num_leaves=127, max_depth=-1, subsample=0.8, subsample_freq=1,
                  colsample_bytree=0.5, min_child_samples=50, scale_pos_weight=pw, n_jobs=-1, verbose=-1)
half_life = 60
w = 0.5 ** ((TR[1] - tr.day.values) / half_life)
log["recency_weight"] = {"half_life_days": half_life, "min_weight": float(w.min()), "rule": "w = 0.5 ** ((145 - day) / 60)"}

for name, kind in [("lgbm_retrain", "lgbm"), ("lgbm_recent_weight", "lgbmw"), ("mlp_gold", "mlp")]:
    runs = []
    for seed in SEEDS:
        t1 = time.time()
        if kind == "mlp":
            m = TorchMLPClassifier(hidden=(256, 128), dropout=0.2, lr=1e-3, epochs=8, batch_size=2048, pos_weight=pw, seed=seed)
            m.fit(Xtr, ytr)
        else:
            m = lgb.LGBMClassifier(random_state=seed, **lgb_params)
            m.fit(Xtr, ytr, sample_weight=(w if kind == "lgbmw" else None))
        p = m.predict_proba(Xte)[:, 1]; pes = m.predict_proba(Xes)[:, 1]
        r = evaluate(f"{name}_s{seed}", y_te, p, amt_te, {"seed": seed, "fit_seconds": round(time.time() - t1, 1),
                     "es_ap": float(average_precision_score(yes, pes))})
        ok, why = approve(r["policy"], results["v1"]["policy"]); r["approve"] = ok; r["approve_reason"] = why
        runs.append(r); scores[f"{name}_s{seed}"] = p
    results[name] = runs

# mlcamp 방식 모델 (ml/training/train.py 와 같은 설정, 같은 Gold·같은 기간)
from sklearn.ensemble import RandomForestClassifier
from sklearn.tree import DecisionTreeClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
mlcamp = {
 "logistic_regression": make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(class_weight="balanced", max_iter=300, random_state=42)),
 "decision_tree": make_pipeline(SimpleImputer(strategy="median"), DecisionTreeClassifier(max_depth=10, min_samples_leaf=100, class_weight="balanced", random_state=42)),
 "random_forest": RandomForestClassifier(n_estimators=200, max_depth=16, min_samples_leaf=20, max_samples=0.5, class_weight="balanced_subsample", n_jobs=-1, random_state=42),
}
for name, m in mlcamp.items():
    t1 = time.time(); m.fit(Xtr, ytr); p = m.predict_proba(Xte)[:, 1]
    r = evaluate(name, y_te, p, amt_te, {"fit_seconds": round(time.time() - t1, 1), "es_ap": float(average_precision_score(yes, m.predict_proba(Xes)[:, 1]))})
    ok, why = approve(r["policy"], results["v1"]["policy"]); r["approve"] = ok; r["approve_reason"] = why
    results[name] = r; scores[name] = p

# ⑤ 경호 ③ 구성 그대로 (airflow 코드 fit_candidate, 원천 숫자 6피처, 10 epoch)
sys.path.insert(0, str(REPO / "airflow" / "dags"))
from fraudops_pipeline.modeling.pytorch_baseline import fit_candidate, predict_candidate
import tempfile
names6 = ["TransactionAmt", "C1", "C2", "C5", "C6", "dist1"]
def frame(d): return d[["TransactionID", *names6, "isFraud"]].reset_index(drop=True)
with tempfile.TemporaryDirectory() as b:
    t1 = time.time()
    met = fit_candidate((frame(tr), frame(te), names6, frame(es)), Path(b))
    p = predict_candidate(Path(b), frame(te)[names6])
r = evaluate("kyungho_cfg3_raw6", y_te, p, amt_te, {"fit_seconds": round(time.time() - t1, 1), "binary_metrics": {k: met[k] for k in ["threshold", "precision", "recall"]}})
ok, why = approve(r["policy"], results["v1"]["policy"]); r["approve"] = ok; r["approve_reason"] = why
results["kyungho_cfg3_raw6"] = r; scores["kyungho_cfg3_raw6"] = p
ok, why = approve(results["v1"]["policy"], results["v1"]["policy"])
log["results"] = results; log["elapsed_sec"] = round(time.time() - t0)
json.dump(log, open(OUT / "results.json", "w"), ensure_ascii=False, indent=1, default=float)
scores.to_parquet(OUT / "test_scores.parquet", index=False)
print("done", log["elapsed_sec"])
