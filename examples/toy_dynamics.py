"""A tiny reproducible numerical experiment, not a learned real-world model."""
import argparse
import json
import math
import random
import statistics


def pairs(seed, n):
    rng = random.Random(seed)
    rows = []
    for pair in range(n):
        v = rng.uniform(.4, 1.5)
        u = rng.uniform(-.3, .3)
        prev = rng.uniform(.5, 1.6)
        for damping in (.3, .9):
            # Choose a valid noisy previous transition ending at the same current v.
            noise = rng.gauss(0,.025)
            prev_u = v - damping*prev - noise
            target = damping*v + u + rng.gauss(0,.025)
            rows.append({"pair":pair,"v":v,"u":u,"prev_v":prev,"prev_u":prev_u,
                         "target":target,"damping_label_for_diagnostics":damping})
    return rows


def metrics(rows, key):
    return {"mae":statistics.mean(abs(r[key]-r["target"]) for r in rows),
            "rmse":math.sqrt(statistics.mean((r[key]-r["target"])**2 for r in rows))}


def run(seed, n=64):
    train_seed, test_seed = seed*100+1, seed*100+2
    train, test = pairs(train_seed,n), pairs(test_seed,n)
    pooled = sum(r["v"]*(r["target"]-r["u"]) for r in train)/sum(r["v"]**2 for r in train)
    estimates = [(r["v"]-r["prev_u"])/r["prev_v"] for r in train]
    lo, hi = min(estimates), max(estimates)
    def from_history(current, history):
        est = (history["v"]-history["prev_u"])/history["prev_v"]
        return max(lo,min(hi,est))*current["v"]+current["u"]
    result = []
    for i,row in enumerate(test):
        result.append({**row,"current_only":pooled*row["v"]+row["u"],
                       "true_history":from_history(row,row),
                       "swapped_history":from_history(row,test[i^1])})
    return {"synthetic":True,"seed":seed,"train_seed":train_seed,"test_seed":test_seed,
            "pairs":n,"pooled_factor":pooled,"train_estimate_bounds":[lo,hi],
            "metrics":{key:metrics(result,key) for key in ("current_only","true_history","swapped_history")},
            "rows":result}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed",type=int,required=True)
    p.add_argument("--pairs",type=int,default=64)
    a=p.parse_args()
    if a.pairs < 1:
        p.error("positive pair count required")
    print(json.dumps(run(a.seed,a.pairs),indent=2,allow_nan=False))


if __name__=="__main__":
    main()
