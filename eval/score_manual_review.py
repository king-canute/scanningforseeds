import csv, os
from urllib.parse import urlparse

REVIEW_PATH = "data/manual_review_sample.csv"

def read_rows(path):
    rows = []
    if not os.path.exists(path):
        print(f"[ERR] {path} not found.")
        return rows
    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for r in reader:
            rows.append(r)
    return rows

def domain_of(url):
    try:
        return urlparse(url).netloc or ""
    except Exception:
        return ""

def main():
    rows = read_rows(REVIEW_PATH)
    if not rows:
        return

    labeled = [r for r in rows if (r.get("is_true_hit","").strip().lower() in ("yes","no"))]
    if not labeled:
        print("[ERR] No labeled rows found. Fill 'is_true_hit' with yes/no and try again.")
        return

    tp = sum(1 for r in labeled if r["is_true_hit"].strip().lower() == "yes")
    precision = tp / len(labeled)

# 95% Wilson interval for precision
import math
n = len(labeled); z = 1.96; ph = precision
denom = 1 + z*z/n
center = (ph + z*z/(2*n)) / denom
margin = z*math.sqrt((ph*(1-ph)/n) + (z*z/(4*n*n))) / denom
ci_lo, ci_hi = max(0.0, center - margin), min(1.0, center + margin)

    pos = [r for r in labeled if r["is_true_hit"].strip().lower() == "yes"]
    correct = 0
    denom = 0
    for r in pos:
        model_orient = (r.get("Category/Tag?","") or "").strip().lower()
        true_orient = (r.get("correct_orientation","") or "").strip().lower()
        if true_orient in ("collapse","renewal","renewal/proximity to collapse"):
            denom += 1
            if model_orient == true_orient:
                correct += 1
    orient_acc = (correct / denom) if denom else 0.0

    print("==== Manual Review Scores ====")
    print(f"Labeled rows: {len(labeled)}  |  Positives (yes): {tp}")
    print(f"Precision@hit: {precision:.2f} (95% CI: {ci_lo:.2f}–{ci_hi:.2f})")
    print(f"Orientation accuracy on positives: {orient_acc:.2f} (n={denom})")

    by_domain = {}
    for r in labeled:
        dom = domain_of(r.get("URL",""))
        by_domain.setdefault(dom, []).append(r)

    print("\nPer-source precision (≥3 labels shown):")
    for dom, arr in sorted(by_domain.items(), key=lambda kv: -len(kv[1])):
        if len(arr) < 3:
            continue
        tp_d = sum(1 for r in arr if r["is_true_hit"].strip().lower() == "yes")
        prec_d = tp_d / len(arr)
        print(f"  {dom:30s}  n={len(arr):3d}  P@hit={prec_d:.2f}")

if __name__ == "__main__":
    main()
