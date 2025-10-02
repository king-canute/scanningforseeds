import csv, os, argparse
from collections import Counter
from urllib.parse import urlparse

DATA_PATH = os.environ.get("SEEDS_CSV", "data/seeds.csv")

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

def main(sample_size):
    rows = read_rows(DATA_PATH)
    if not rows:
        return

    total = len(rows)
    urls = [r.get("URL","") for r in rows if r.get("URL")]
    unique_urls = set(urls)
    dupes = len(urls) - len(unique_urls)

    orient = Counter([r.get("Category/Tag?","").strip() or "" for r in rows])

    pestles = []
    for r in rows:
        tags = (r.get("PESTLE Category","") or "").split(",")
        for t in tags:
            t = t.strip()
            if t:
                pestles.append(t)
    pestle_counts = Counter(pestles)

    bespoke = []
    for r in rows:
        tags = (r.get("Bespoke Tags","") or "").split(";")
        for t in tags:
            t = t.strip()
            if t:
                bespoke.append(t)
    bespoke_counts = Counter(bespoke)

    domains = [domain_of(u) for u in urls if u]
    domain_counts = Counter(domains)

    print("==== Seed Evaluation (keyword mode) ====")
    print(f"Rows: {total}")
    print(f"Unique URLs: {len(unique_urls)}  |  Duplicates: {dupes}")
    print("\nOrientation breakdown:")
    for k,v in orient.most_common():
        print(f"  {k or '(blank)'}: {v}")
    print("\nTop PESTLE tags:")
    for k,v in pestle_counts.most_common(10):
        print(f"  {k}: {v}")
    print("\nTop bespoke tags:")
    for k,v in bespoke_counts.most_common(10):
        print(f"  {k}: {v}")
    print("\nTop sources (by domain):")
    for k,v in domain_counts.most_common(15):
        print(f"  {k}: {v}")

    out_path = "data/manual_review_sample.csv"
    import random
    random.seed(42)
    out_path = "data/manual_review_sample.csv"

    from collections import defaultdict
    buckets = defaultdict(list)
    for r in rows:
        dom = domain_of(r.get("URL","")) or "(unknown)"
        ori = (r.get("Category/Tag?","") or "").strip() or "(blank)"
        buckets[(dom, ori)].append(r)

    keys = list(buckets.keys())
    random.shuffle(keys)
    per_bucket = max(1, sample_size // max(1, len(keys)))

    sample = []
    for k in keys:
        grp = buckets[k]
        random.shuffle(grp)
        sample.extend(grp[:per_bucket])

    random.shuffle(sample)
    sample = sample[:sample_size]

    fieldnames = list(rows[0].keys()) + ["Preview", "is_true_hit", "correct_orientation", "notes"]
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in sample:
            r["Preview"] = (r.get("Short Description","") or "")[:260]
            r["is_true_hit"] = ""
            r["correct_orientation"] = ""
            r["notes"] = ""
            w.writerow(r)

    print(f"\nExported manual review sample to {out_path}")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample-size", type=int, default=40)
    args = ap.parse_args()
    main(args.sample_size)