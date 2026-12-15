from collections import defaultdict


def get_value_cut(n: int) -> int:
    return (n + 50) % 100


def get_palti(n: int) -> int:
    return (n % 10) * 10 + (n // 10)


def generate_prediction_from_history(history: list[dict]) -> dict:
    """
    Streamlined EWMA + Empirical Transformations engine.
    Expects `history` ordered OLDEST -> NEWEST:
    [{"result_date": "YYYY-MM-DD", "fr": int, "sr": int}, ...]
    """
    if len(history) < 10:
        raise ValueError("Need at least 10 days of history for statistical analysis.")

    # ---------------------------------------------------------
    # 1. EWMA MOMENTUM (Last 60 Days, Normalized)
    # ---------------------------------------------------------
    recent_window = history[-60:]
    ewma_raw = {n: 0.01 for n in range(100)}
    decay_rate = 0.92

    for idx, row in enumerate(reversed(recent_window)):
        w = decay_rate ** idx
        ewma_raw[row["fr"]] += 1.0 * w
        ewma_raw[row["sr"]] += 0.8 * w

    ewma_total = sum(ewma_raw.values())
    p_ewma = {n: ewma_raw[n] / ewma_total for n in range(100)}

    # ---------------------------------------------------------
    # 2. EMPIRICAL TRANSFORMATION RATES (Repeats, Cut, Palti)
    # ---------------------------------------------------------
    transform_hits = defaultdict(int)
    total_transitions = len(history) - 1

    for i in range(total_transitions):
        prev_fr, prev_sr = history[i]["fr"], history[i]["sr"]
        targets = {history[i + 1]["fr"], history[i + 1]["sr"]}

        if prev_fr in targets:
            transform_hits["repeat_fr"] += 1
        if prev_sr in targets:
            transform_hits["repeat_sr"] += 1
        if get_value_cut(prev_fr) in targets:
            transform_hits["cut_fr"] += 1
        if get_value_cut(prev_sr) in targets:
            transform_hits["cut_sr"] += 1
        if get_palti(prev_fr) in targets:
            transform_hits["palti_fr"] += 1
        if get_palti(prev_sr) in targets:
            transform_hits["palti_sr"] += 1

    latest = history[-1]
    last_fr, last_sr = latest["fr"], latest["sr"]

    p_transform = {n: 0.0 for n in range(100)}
    candidates = {
        "repeat_fr": last_fr,
        "repeat_sr": last_sr,
        "cut_fr": get_value_cut(last_fr),
        "cut_sr": get_value_cut(last_sr),
        "palti_fr": get_palti(last_fr),
        "palti_sr": get_palti(last_sr),
    }
    for key, num in candidates.items():
        p_transform[num] += transform_hits[key] / max(total_transitions, 1)

    t_total = sum(p_transform.values())
    if t_total > 0:
        p_transform = {n: p_transform[n] / t_total for n in range(100)}

    # ---------------------------------------------------------
    # 3. FINAL COMBINED SCORE (60% EWMA + 40% Transforms)
    # ---------------------------------------------------------
    final_scores = {
        n: (0.60 * p_ewma[n]) + (0.40 * p_transform[n])
        for n in range(100)
    }

    sorted_targets = sorted(final_scores.items(), key=lambda x: x[1], reverse=True)
    raw_bait = [x[0] for x in sorted_targets[:20]]

    shields = []
    for bait in raw_bait[:5]:
        evasion = [
            get_value_cut(bait),
            (bait + 1) % 100,
            (bait - 1) % 100,
            get_palti(bait),
        ]
        shields.append(
            {
                "bait": f"{bait:02d}",
                "evasion_hits": [f"{h:02d}" for h in dict.fromkeys(evasion)],
            }
        )

    # Derive Top 3 Houses & Endings from EWMA momentum
    house_scores = [sum(p_ewma[h * 10 + e] for e in range(10)) for h in range(10)]
    ending_scores = [sum(p_ewma[h * 10 + e] for h in range(10)) for e in range(10)]
    top_houses = sorted(range(10), key=lambda h: house_scores[h], reverse=True)[:3]
    top_endings = sorted(range(10), key=lambda e: ending_scores[e], reverse=True)[:3]

    return {
        "raw_bait_targets": [f"{b:02d}" for b in raw_bait],
        "evasion_shields": shields,
        "top_houses": top_houses,
        "top_endings": top_endings,
        "analyzed_days": len(history),
    }


def run_backtest(history: list[dict], test_days: int = 30) -> dict:
    """
    Strict walk-forward backtest: predicts day `i` using ONLY `history[:i]`.
    """
    if len(history) <= test_days + 20:
        raise ValueError("Not enough history to run backtest.")

    start_idx = len(history) - test_days
    bait_hits = 0
    house_hits = 0

    for i in range(start_idx, len(history)):
        train_data = history[:i]
        actual = history[i]
        pred = generate_prediction_from_history(train_data)

        bait_set = set(pred["raw_bait_targets"])
        if f"{actual['fr']:02d}" in bait_set or f"{actual['sr']:02d}" in bait_set:
            bait_hits += 1

        if (actual["fr"] // 10) in pred["top_houses"] or (actual["sr"] // 10) in pred["top_houses"]:
            house_hits += 1

    return {
        "test_days": test_days,
        "top20_hit_days": bait_hits,
        "top20_hit_rate_pct": round((bait_hits / test_days) * 100, 1),
        "random_baseline_top20_pct": 36.0,
        "top3_house_hit_days": house_hits,
        "top3_house_hit_rate_pct": round((house_hits / test_days) * 100, 1),
    }


if __name__ == "__main__":
    import pandas as pd

    with open("shillong.csv", "r") as f:
        lines = f.readlines()

    data = [line.strip().replace('"', "").split(",") for line in lines if line.strip()]
    df = pd.DataFrame(data[1:], columns=["result_date", "fr", "sr"])
    df["fr"] = pd.to_numeric(df["fr"], errors="coerce")
    df["sr"] = pd.to_numeric(df["sr"], errors="coerce")
    df["result_date"] = pd.to_datetime(df["result_date"], format="%d-%m-%Y", errors="coerce")
    df = df.dropna().sort_values("result_date")

    history = [
        {"result_date": r.result_date.strftime("%Y-%m-%d"), "fr": int(r.fr), "sr": int(r.sr)}
        for r in df.itertuples()
    ]

    print(f"Loaded {len(history)} valid historical days.\n")
    for days in (30, 100, 300):
        bt = run_backtest(history, test_days=days)
        print(
            f"[{days:3d}-Day Test] "
            f"Top 20: {bt['top20_hit_days']:3d}/{days} ({bt['top20_hit_rate_pct']:4.1f}% vs 36.0%) | "
            f"Top 3 House: {bt['top3_house_hit_days']:3d}/{days} ({bt['top3_house_hit_rate_pct']:4.1f}% vs 51.0%)"
        )