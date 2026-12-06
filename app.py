from datetime import date
from io import BytesIO, StringIO
from pathlib import Path
import re
import numpy as np
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="ボートレース 3連単予想アプリ",
    page_icon="🚤",
    layout="wide",
)

# --- iPhone向け：ボタン・セレクトボックス・直接入力欄・行間を大きくするCSS ---
st.markdown(
    """
    <style>
    div.stButton > button,
    div[data-testid="stFormSubmitButton"] > button {
        min-height: 3.1rem;
        font-size: 1.02rem;
        font-weight: 600;
        margin-bottom: 0.35rem;
    }

    div[data-baseweb="select"] > div {
        min-height: 2.9rem;
        font-size: 1.05rem;
        font-weight: 600;
        padding-top: 0.25rem;
        padding-bottom: 0.25rem;
    }

    div[data-baseweb="select"] span {
        font-size: 1.05rem;
    }

    div[data-testid="stTextInput"] input {
        min-height: 2.9rem;
        font-size: 1.05rem;
        font-weight: 600;
    }

    div[data-testid="stHorizontalBlock"] {
        margin-bottom: 0.35rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

VENUES_DIR = Path("venues")
RESULTS_DIR = Path("results")
RIDERS_CSV_PATH = Path("riders_past.csv")
VENUES_DIR.mkdir(parents=True, exist_ok=True)
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

VENUES = [
    "びわこ",
    "蒲郡",
    "丸亀",
    "若松",
    "住之江",
    "常滑",
    "大村",
    "津",
    "唐津",
    "浜名湖",
    "平和島",
    "鳴門",
]

BOATS = [f"{i}号艇" for i in range(1, 7)]
PAST_COLS = ["艇番", "1着回数", "2着回数", "3着回数", "出走回数"]
RACE_COLS = ["レース", "1着", "2着", "3着"]
RIDER_COLS = ["選手名", "出走回数", "1着回数", "2着回数", "3着回数"]
LINEUP_WIDE_COLS = ["レース"] + [f"{b}号艇" for b in range(1, 7)]


def default_past_df() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"艇番": boat, "1着回数": 0, "2着回数": 0, "3着回数": 0, "出走回数": 0}
            for boat in BOATS
        ]
    )


def default_race_df() -> pd.DataFrame:
    return pd.DataFrame(
        [{"レース": f"{r}R", "1着": 0, "2着": 0, "3着": 0} for r in range(1, 13)]
    )


def default_riders_df() -> pd.DataFrame:
    return pd.DataFrame(columns=RIDER_COLS)


def create_lineup_template_df() -> pd.DataFrame:
    rows = []
    for r in range(1, 13):
        row = {"レース": f"{r}R"}
        for b in range(1, 7):
            row[f"{b}号艇"] = ""
        rows.append(row)
    return pd.DataFrame(rows, columns=LINEUP_WIDE_COLS)


def normalize_past_df(df: pd.DataFrame) -> pd.DataFrame:
    base = default_past_df()
    if df is None or df.empty:
        return base

    df = df.copy()
    for col in PAST_COLS:
        if col not in df.columns:
            df[col] = 0 if col != "艇番" else ""

    for idx in range(1, 7):
        boat_label = f"{idx}号艇"
        matched = df[df["艇番"].astype(str).str.strip() == boat_label]
        if matched.empty and len(df) >= 6:
            row = df.iloc[idx - 1]
        elif not matched.empty:
            row = matched.iloc[0]
        else:
            row = None

        if row is not None:
            w1 = max(0, int(pd.to_numeric(row["1着回数"], errors="coerce") or 0))
            w2 = max(0, int(pd.to_numeric(row["2着回数"], errors="coerce") or 0))
            w3 = max(0, int(pd.to_numeric(row["3着回数"], errors="coerce") or 0))
            runs = max(0, int(pd.to_numeric(row["出走回数"], errors="coerce") or 0))
            base.loc[idx - 1, ["1着回数", "2着回数", "3着回数", "出走回数"]] = [
                w1,
                w2,
                w3,
                runs,
            ]
    return base


def normalize_race_df(df: pd.DataFrame) -> pd.DataFrame:
    base = default_race_df()
    if df is None or df.empty:
        return base

    df = df.copy()
    for col in RACE_COLS:
        if col not in df.columns:
            df[col] = 0 if col != "レース" else ""

    for r in range(1, 13):
        race_label = f"{r}R"
        matched = df[
            df["レース"]
            .astype(str)
            .str.strip()
            .str.upper()
            .isin([race_label, str(r)])
        ]
        if matched.empty and len(df) >= 12:
            row = df.iloc[r - 1]
        elif not matched.empty:
            row = matched.iloc[0]
        else:
            row = None

        if row is not None:
            vals = []
            for col in ["1着", "2着", "3着"]:
                v = pd.to_numeric(row[col], errors="coerce")
                iv = int(v) if pd.notna(v) else 0
                iv = min(6, max(0, iv))
                vals.append(iv)
            base.loc[r - 1, ["1着", "2着", "3着"]] = vals
    return base


def normalize_riders_df(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return default_riders_df()

    out = df.copy()
    for col in RIDER_COLS:
        if col not in out.columns:
            out[col] = "" if col == "選手名" else 0

    out["選手名"] = out["選手名"].astype(str).str.strip()
    out = out[out["選手名"] != ""]
    for col in ["出走回数", "1着回数", "2着回数", "3着回数"]:
        out[col] = (
            pd.to_numeric(out[col], errors="coerce").fillna(0).clip(lower=0).astype(int)
        )
    out = out.drop_duplicates(subset=["選手名"], keep="last").reset_index(drop=True)
    return out[RIDER_COLS]

def normalize_lineup_df(df: pd.DataFrame) -> pd.DataFrame:
    grid: dict[str, dict[str, str]] = {
        f"{r}R": {f"{b}号艇": "" for b in range(1, 7)} for r in range(1, 13)
    }
    if df is None or df.empty:
        return create_lineup_template_df()

    work = df.copy()
    work.columns = [str(c).strip() for c in work.columns]

    def norm_race_label(raw_r) -> str:
        s = str(raw_r).strip().upper()
        if s.isdigit() and 1 <= int(s) <= 12:
            return f"{int(s)}R"
        if s.endswith("R") and s[:-1].isdigit() and 1 <= int(s[:-1]) <= 12:
            return f"{int(s[:-1])}R"
        return ""

    if {"艇番", "選手名"}.issubset(set(work.columns)):
        for _, row in work.iterrows():
            r_label = norm_race_label(row.get("レース", ""))
            b_raw = str(row.get("艇番", "")).replace("号艇", "").strip()
            name = str(row.get("選手名", "")).strip()
            if name in ("nan", "None", "0"):
                name = ""
            if r_label in grid and b_raw in {"1", "2", "3", "4", "5", "6"}:
                grid[r_label][f"{b_raw}号艇"] = name
    else:
        for idx, row in work.iterrows():
            r_label = norm_race_label(row.get("レース", ""))
            if not r_label and idx < 12:
                r_label = f"{idx + 1}R"
            if r_label not in grid:
                continue
            for b in range(1, 7):
                col = f"{b}号艇"
                if col in work.columns:
                    val = str(row.get(col, "")).strip()
                    if val in ("nan", "None", "0"):
                        val = ""
                    grid[r_label][col] = val

    return pd.DataFrame(
        [{"レース": f"{r}R", **grid[f"{r}R"]} for r in range(1, 13)],
        columns=LINEUP_WIDE_COLS,
    )


def match_rider_name(typed_text: str, rider_names: list[str]) -> str:
    q = str(typed_text).strip()
    if not q:
        return "（未選択 / 平均）"
    if q in rider_names:
        return q
    for name in rider_names:
        if q in name:
            return name
    return "（未選択 / 平均）"


def read_csv_auto_encoding(source) -> pd.DataFrame:
    raw = source.read_bytes() if isinstance(source, Path) else source.getvalue()
    for enc in ("utf-8-sig", "utf-8", "cp932", "shift_jis"):
        try:
            text = raw.decode(enc)
            return pd.read_csv(StringIO(text))
        except Exception:
            continue
    return pd.read_csv(StringIO(raw.decode("utf-8", errors="replace")))


def load_or_create_venue_past_df(venue: str) -> tuple[pd.DataFrame, Path]:
    csv_path = VENUES_DIR / f"{venue}.csv"
    if csv_path.exists():
        loaded = normalize_past_df(read_csv_auto_encoding(csv_path))
    else:
        loaded = default_past_df()
        loaded.to_csv(csv_path, index=False, encoding="utf-8-sig")
    return loaded, csv_path


def load_or_create_riders_df() -> tuple[pd.DataFrame, Path]:
    if RIDERS_CSV_PATH.exists():
        loaded = normalize_riders_df(read_csv_auto_encoding(RIDERS_CSV_PATH))
    else:
        loaded = default_riders_df()
        loaded.to_csv(RIDERS_CSV_PATH, index=False, encoding="utf-8-sig")
    return loaded, RIDERS_CSV_PATH


def save_past_df(df: pd.DataFrame, csv_path: Path) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    normalize_past_df(df).to_csv(csv_path, index=False, encoding="utf-8-sig")


def save_race_df(df: pd.DataFrame, venue: str, target_date: date) -> Path:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RESULTS_DIR / f"{venue}_{target_date.isoformat()}.csv"
    normalize_race_df(df).to_csv(out_path, index=False, encoding="utf-8-sig")
    return out_path


def save_riders_df(df: pd.DataFrame, csv_path: Path = RIDERS_CSV_PATH) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    normalize_riders_df(df).to_csv(csv_path, index=False, encoding="utf-8-sig")


def df_to_csv_bytes(df: pd.DataFrame) -> bytes:
    buf = BytesIO()
    df.to_csv(buf, index=False, encoding="utf-8-sig")
    return buf.getvalue()


def summarize_venue_feature(past_df: pd.DataFrame) -> dict[str, str]:
    norm = normalize_past_df(past_df)
    total_runs = int(norm["出走回数"].sum())
    if total_runs <= 0:
        return {
            "傾向ラベル": "初期状態（基準分布ベース）",
            "1号艇1着率": "基準",
            "4〜6号艇1着比率": "基準",
        }

    w1_total = int(norm["1着回数"].sum())
    boat1_w1 = int(norm.loc[0, "1着回数"])
    boat1_runs = int(norm.loc[0, "出走回数"])
    out_w1 = int(norm.loc[3:5, "1着回数"].sum())

    b1_rate = (boat1_w1 / boat1_runs * 100.0) if boat1_runs > 0 else 0.0
    out_share = (out_w1 / w1_total * 100.0) if w1_total > 0 else 0.0

    if b1_rate >= 52.0:
        label = "イン逃げ強め"
    elif out_share >= 24.0:
        label = "ダッシュ・穴絡み注意"
    else:
        label = "バランス型"

    return {
        "傾向ラベル": label,
        "1号艇1着率": f"{b1_rate:.1f}%",
        "4〜6号艇1着比率": f"{out_share:.1f}%",
    }


def build_venue_chart_df(past_df: pd.DataFrame) -> pd.DataFrame:
    norm = normalize_past_df(past_df)
    rows = []
    for _, r in norm.iterrows():
        runs = int(r["出走回数"])
        if runs > 0:
            r1 = round(int(r["1着回数"]) / runs * 100.0, 1)
            r2 = round(int(r["2着回数"]) / runs * 100.0, 1)
            r3 = round(int(r["3着回数"]) / runs * 100.0, 1)
        else:
            r1, r2, r3 = 0.0, 0.0, 0.0
        rows.append(
            {
                "艇番": str(r["艇番"]),
                "1着率(%)": r1,
                "2着率(%)": r2,
                "3着率(%)": r3,
            }
        )
    return pd.DataFrame(rows).set_index("艇番")


def build_all_venues_compare_df() -> pd.DataFrame:
    rows = []
    for v in VENUES:
        v_df, _ = load_or_create_venue_past_df(v)
        b1_runs = int(v_df.loc[0, "出走回数"])
        b1_w1 = int(v_df.loc[0, "1着回数"])
        b1_rate = round(b1_w1 / b1_runs * 100.0, 1) if b1_runs > 0 else 0.0
        rows.append({"開催場": v, "1号艇1着率(%)": b1_rate})
    return pd.DataFrame(rows).set_index("開催場")


def parse_direct_top3(raw_text: str) -> tuple[int, int, int] | None:
    s = str(raw_text).strip()
    if s == "" or s == "0":
        return (0, 0, 0)

    trans = str.maketrans("０１２３４５６－−ー、，／/", "0123456   ,,//")
    s = s.translate(trans)

    tokens = re.findall(r"[0-6]", s)
    if not re.search(r"[\s,\-/]", s) and re.fullmatch(r"[0-6]+", s):
        if len(s) > 3:
            return None
        digits = [int(ch) for ch in s]
        while len(digits) < 3:
            digits.append(0)
        return (digits[0], digits[1], digits[2])

    if len(tokens) == 0 or len(tokens) > 3:
        return None

    digits = [int(t) for t in tokens]
    while len(digits) < 3:
        digits.append(0)
    return (digits[0], digits[1], digits[2])


def find_duplicate_races(race_df: pd.DataFrame) -> list[str]:
    dups = []
    for _, row in race_df.iterrows():
        boats = [int(row["1着"]), int(row["2着"]), int(row["3着"])]
        valid = [b for b in boats if 1 <= b <= 6]
        if len(valid) != len(set(valid)):
            dups.append(str(row["レース"]))
    return dups


def tally_race_df(race_df: pd.DataFrame) -> pd.DataFrame:
    counts = {
        i: {"1着回数": 0, "2着回数": 0, "3着回数": 0, "出走回数": 0}
        for i in range(1, 7)
    }
    for _, row in race_df.iterrows():
        b1 = int(row["1着"])
        b2 = int(row["2着"])
        b3 = int(row["3着"])
        boats_in_race = [b for b in (b1, b2, b3) if 1 <= b <= 6]
        if len(boats_in_race) > 0:
            for b in range(1, 7):
                counts[b]["出走回数"] += 1
            if 1 <= b1 <= 6:
                counts[b1]["1着回数"] += 1
            if 1 <= b2 <= 6:
                counts[b2]["2着回数"] += 1
            if 1 <= b3 <= 6:
                counts[b3]["3着回数"] += 1

    return pd.DataFrame(
        [
            {
                "艇番": f"{i}号艇",
                "1着回数": counts[i]["1着回数"],
                "2着回数": counts[i]["2着回数"],
                "3着回数": counts[i]["3着回数"],
                "出走回数": counts[i]["出走回数"],
            }
            for i in range(1, 7)
        ]
    )


def tally_unapplied_races(
    race_df: pd.DataFrame, already_applied: set[int]
) -> tuple[pd.DataFrame, list[int]]:
    target_rows = []
    newly_applied: list[int] = []
    for idx, row in race_df.iterrows():
        race_no = idx + 1
        b1, b2, b3 = int(row["1着"]), int(row["2着"]), int(row["3着"])
        if any(1 <= b <= 6 for b in (b1, b2, b3)) and race_no not in already_applied:
            target_rows.append(row)
            newly_applied.append(race_no)

    if not target_rows:
        return tally_race_df(pd.DataFrame(columns=RACE_COLS)), []
    return tally_race_df(pd.DataFrame(target_rows)), newly_applied


def compute_rider_multipliers(
    riders_df: pd.DataFrame,
    selected_riders: dict[int, str],
    rider_weight: float = 1.0,
    smooth_runs: float = 10.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    mult_1st = np.ones(6, dtype=float)
    mult_2nd = np.ones(6, dtype=float)
    mult_3rd = np.ones(6, dtype=float)

    norm_r = normalize_riders_df(riders_df)
    if norm_r.empty or rider_weight <= 0.0:
        return mult_1st, mult_2nd, mult_3rd

    tot_runs = float(norm_r["出走回数"].sum())
    if tot_runs <= 0.0:
        return mult_1st, mult_2nd, mult_3rd

    avg_r1 = max(0.01, float(norm_r["1着回数"].sum()) / tot_runs)
    avg_r2 = max(0.01, float(norm_r["2着回数"].sum()) / tot_runs)
    avg_r3 = max(0.01, float(norm_r["3着回数"].sum()) / tot_runs)

    lookup = {
        row["選手名"]: (
            float(row["出走回数"]),
            float(row["1着回数"]),
            float(row["2着回数"]),
            float(row["3着回数"]),
        )
        for _, row in norm_r.iterrows()
    }

    for boat_no in range(1, 7):
        idx = boat_no - 1
        rider_name = str(selected_riders.get(boat_no, "")).strip()
        if not rider_name or rider_name == "（未選択 / 平均）" or rider_name not in lookup:
            continue

        runs, w1, w2, w3 = lookup[rider_name]
        denom = runs + smooth_runs
        if denom <= 0.0:
            continue

        est_r1 = (w1 + smooth_runs * avg_r1) / denom
        est_r2 = (w2 + smooth_runs * avg_r2) / denom
        est_r3 = (w3 + smooth_runs * avg_r3) / denom

        eff = float(rider_weight)
        mult_1st[idx] = np.clip(1.0 + (est_r1 / avg_r1 - 1.0) * eff, 0.5, 1.8)
        mult_2nd[idx] = np.clip(1.0 + (est_r2 / avg_r2 - 1.0) * eff, 0.5, 1.8)
        mult_3rd[idx] = np.clip(1.0 + (est_r3 / avg_r3 - 1.0) * eff, 0.5, 1.8)

    return mult_1st, mult_2nd, mult_3rd


def compute_probabilities(
    past_df: pd.DataFrame,
    recent_tally_df: pd.DataFrame | None = None,
    riders_df: pd.DataFrame | None = None,
    selected_riders: dict[int, str] | None = None,
    prior_weight: float = 5.0,
    recent_weight: float = 1.5,
    rider_weight: float = 1.0,
) -> pd.DataFrame:
    norm = normalize_past_df(past_df).astype({"艇番": str})
    for c in ["1着回数", "2着回数", "3着回数", "出走回数"]:
        norm[c] = pd.to_numeric(norm[c], errors="coerce").fillna(0.0)

    if recent_tally_df is not None and recent_weight > 0.0:
        rec = normalize_past_df(recent_tally_df)
        for c in ["1着回数", "2着回数", "3着回数", "出走回数"]:
            norm[c] = (
                norm[c]
                + pd.to_numeric(rec[c], errors="coerce").fillna(0.0) * float(recent_weight)
            )

    base_1st = np.array([0.45, 0.18, 0.14, 0.10, 0.08, 0.05])
    base_2nd = np.array([0.22, 0.22, 0.18, 0.15, 0.13, 0.10])
    base_3rd = np.array([0.14, 0.18, 0.20, 0.18, 0.16, 0.14])

    m1, m2, m3 = compute_rider_multipliers(
        riders_df=riders_df if riders_df is not None else default_riders_df(),
        selected_riders=selected_riders if selected_riders is not None else {},
        rider_weight=rider_weight,
    )

    p1_raw = np.zeros(6, dtype=float)
    p2_raw = np.zeros(6, dtype=float)
    p3_raw = np.zeros(6, dtype=float)
    runs_list: list[int] = []

    for idx in range(6):
        w1 = float(norm.loc[idx, "1着回数"])
        w2 = float(norm.loc[idx, "2着回数"])
        w3 = float(norm.loc[idx, "3着回数"])
        runs = float(norm.loc[idx, "出走回数"])
        runs_list.append(int(round(runs)))

        denom = runs + prior_weight
        p1_raw[idx] = max(
            0.0,
            ((w1 + prior_weight * base_1st[idx]) / denom if denom > 0 else base_1st[idx])
            * m1[idx],
        )
        p2_raw[idx] = max(
            0.0,
            ((w2 + prior_weight * base_2nd[idx]) / denom if denom > 0 else base_2nd[idx])
            * m2[idx],
        )
        p3_raw[idx] = max(
            0.0,
            ((w3 + prior_weight * base_3rd[idx]) / denom if denom > 0 else base_3rd[idx])
            * m3[idx],
        )

    p1_norm = p1_raw / p1_raw.sum() if p1_raw.sum() > 0 else base_1st
    p2_norm = p2_raw / p2_raw.sum() if p2_raw.sum() > 0 else base_2nd
    p3_norm = p3_raw / p3_raw.sum() if p3_raw.sum() > 0 else base_3rd

    rows = []
    for idx in range(6):
        p_top3 = min(1.0, max(0.0, float(p1_norm[idx] + p2_norm[idx] + p3_norm[idx])))
        rows.append(
            {
                "艇番": f"{idx + 1}号艇",
                "出走回数": runs_list[idx],
                "1着確率(%)": round(float(p1_norm[idx]) * 100, 1),
                "2着確率(%)": round(float(p2_norm[idx]) * 100, 1),
                "3着確率(%)": round(float(p3_norm[idx]) * 100, 1),
                "3連対目安(%)": round(p_top3 * 100, 1),
            }
        )
    return pd.DataFrame(rows)

def compute_trifecta_main_and_upset(
    prob_df: pd.DataFrame,
    top_n: int = 5,
    upset_max_prob: float = 2.0,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    boats = [f"{i}号艇" for i in range(1, 7)]
    p1_map, p2_map, p3_map = {}, {}, {}

    for _, row in prob_df.iterrows():
        b = str(row["艇番"]).strip()
        p1_map[b] = max(0.0, float(row["1着確率(%)"]) / 100.0)
        p2_map[b] = max(0.0, float(row["2着確率(%)"]) / 100.0)
        p3_map[b] = max(0.0, float(row["3着確率(%)"]) / 100.0)

    all_rows = []
    raw_scores = []

    for i in range(6):
        rem2 = sum(p2_map[boats[k]] for k in range(6) if k != i)
        for j in range(6):
            if i == j:
                continue
            p2_cond = (p2_map[boats[j]] / rem2) if rem2 > 0 else (1.0 / 5.0)
            rem3 = sum(p3_map[boats[k]] for k in range(6) if k not in (i, j))
            for m in range(6):
                if m in (i, j):
                    continue
                p3_cond = (p3_map[boats[m]] / rem3) if rem3 > 0 else (1.0 / 4.0)
                raw = p1_map[boats[i]] * p2_cond * p3_cond
                raw_scores.append(raw)

                out_bonus = 1.0
                if (i + 1) >= 4:
                    out_bonus *= 1.35
                if (j + 1) >= 4 or (m + 1) >= 4:
                    out_bonus *= 1.15

                all_rows.append(
                    {
                        "買い目": f"{i + 1}-{j + 1}-{m + 1}",
                        "_raw": raw,
                        "_out_bonus": out_bonus,
                    }
                )

    total_raw = sum(raw_scores)
    for r in all_rows:
        pct = (r["_raw"] / total_raw * 100.0) if total_raw > 0 else 0.0
        r["推定確率(%)"] = round(pct, 1)
        r["大穴スコア"] = round(pct * r["_out_bonus"], 2)

    all_df = pd.DataFrame(all_rows)

    main_df = (
        all_df.sort_values(by="_raw", ascending=False)
        .head(top_n)
        .drop(columns=["_raw", "_out_bonus", "大穴スコア"])
        .reset_index(drop=True)
    )
    main_df.insert(0, "順位", range(1, len(main_df) + 1))

    upset_pool = all_df[all_df["推定確率(%)"] <= float(upset_max_prob)]
    if upset_pool.empty:
        upset_pool = all_df.sort_values(by="_raw", ascending=True).head(top_n * 2)

    upset_df = (
        upset_pool.sort_values(by="大穴スコア", ascending=False)
        .head(top_n)
        .drop(columns=["_raw", "_out_bonus"])
        .reset_index(drop=True)
    )
    upset_df.insert(0, "順位", range(1, len(upset_df) + 1))

    return main_df, upset_df


def render_mobile_prob_table(df: pd.DataFrame) -> None:
    html_rows = []
    for _, r in df.iterrows():
        boat_short = str(r["艇番"]).replace("号艇", "号")
        html_rows.append(
            f"<tr>"
            f"<td style='padding:6px 2px; font-weight:600;'>{boat_short}</td>"
            f"<td style='padding:6px 2px; text-align:right;'>{int(r['出走回数'])}</td>"
            f"<td style='padding:6px 2px; text-align:right;'>{r['1着確率(%)']:.1f}%</td>"
            f"<td style='padding:6px 2px; text-align:right;'>{r['2着確率(%)']:.1f}%</td>"
            f"<td style='padding:6px 2px; text-align:right;'>{r['3着確率(%)']:.1f}%</td>"
            f"<td style='padding:6px 2px; text-align:right; font-weight:600;'>{r['3連対目安(%)']:.1f}%</td>"
            f"</tr>"
        )
    st.markdown(
        f"""
        <div style="width:100%; margin-bottom:0.75rem;">
          <table style="width:100%; border-collapse:collapse; font-size:13px; table-layout:fixed;">
            <thead>
              <tr style="border-bottom:2px solid #ccc; text-align:left;">
                <th style="width:14%; padding:6px 2px;">艇</th>
                <th style="width:12%; padding:6px 2px; text-align:right;">走</th>
                <th style="width:18%; padding:6px 2px; text-align:right;">1着</th>
                <th style="width:18%; padding:6px 2px; text-align:right;">2着</th>
                <th style="width:18%; padding:6px 2px; text-align:right;">3着</th>
                <th style="width:20%; padding:6px 2px; text-align:right;">3連対</th>
              </tr>
            </thead>
            <tbody>{"".join(html_rows)}</tbody>
          </table>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_trifecta_table(df: pd.DataFrame, score_col: str = "推定確率(%)") -> None:
    html_rows = []
    for _, r in df.iterrows():
        val_txt = (
            f"{r[score_col]:.1f}%"
            if score_col == "推定確率(%)"
            else f"{r[score_col]:.2f}（{r['推定確率(%)']:.1f}%）"
        )
        html_rows.append(
            f"<tr>"
            f"<td style='padding:6px 4px; text-align:center;'>{int(r['順位'])}</td>"
            f"<td style='padding:6px 4px; font-weight:700;'>{r['買い目']}</td>"
            f"<td style='padding:6px 4px; text-align:right; font-weight:600;'>{val_txt}</td>"
            f"</tr>"
        )
    st.markdown(
        f"""
        <div style="width:100%; margin-bottom:0.6rem;">
          <table style="width:100%; border-collapse:collapse; font-size:14px; table-layout:fixed;">
            <thead>
              <tr style="border-bottom:2px solid #ccc; text-align:left;">
                <th style="width:16%; padding:6px 4px; text-align:center;">順</th>
                <th style="width:36%; padding:6px 4px;">3連単</th>
                <th style="width:48%; padding:6px 4px; text-align:right;">{score_col}</th>
              </tr>
            </thead>
            <tbody>{"".join(html_rows)}</tbody>
          </table>
        </div>
        """,
        unsafe_allow_html=True,
    )


# --- サイドバー（重み・条件調整） ---
with st.sidebar:
    st.header("⚙️ 予想パラメータ調整")
    prior_weight = st.slider("過去データの事前重み", min_value=0.0, max_value=30.0, value=5.0, step=1.0)
    recent_weight = st.slider("本日結果の重み", min_value=0.0, max_value=5.0, value=1.5, step=0.5)
    rider_weight = st.slider("出走選手戦績の反映度", min_value=0.0, max_value=2.0, value=1.0, step=0.2)
    upset_max_prob = st.slider("大穴候補の確率上限(%)", min_value=0.5, max_value=5.0, value=2.0, step=0.5)


st.title("🚤 ボートレース 3連単予想アプリ")


# =====================================================================
# 1. レース場と日付を選ぶ（過去データ反映済み状態にする）
# =====================================================================
st.header("1️⃣ レース場と日付を選ぶ（過去データ反映）")

selected_venue = st.selectbox("開催場を選択", options=VENUES, index=0, key="top_venue_selectbox")
selected_date = st.date_input("対象日", value=date.today(), key="top_date_input")

past_state_key = f"past_df_{selected_venue}"
race_state_key = f"race_df_{selected_venue}_{selected_date.isoformat()}"
applied_races_key = f"applied_races_{selected_venue}_{selected_date.isoformat()}"
lineup_state_key = f"lineup_df_{selected_venue}_{selected_date.isoformat()}"

if past_state_key not in st.session_state:
    loaded_past, past_path = load_or_create_venue_past_df(selected_venue)
    st.session_state[past_state_key] = loaded_past
else:
    _, past_path = load_or_create_venue_past_df(selected_venue)
    st.session_state[past_state_key] = normalize_past_df(st.session_state[past_state_key])

if race_state_key not in st.session_state:
    saved_race_path = RESULTS_DIR / f"{selected_venue}_{selected_date.isoformat()}.csv"
    if saved_race_path.exists():
        st.session_state[race_state_key] = normalize_race_df(read_csv_auto_encoding(saved_race_path))
    else:
        st.session_state[race_state_key] = default_race_df()

if applied_races_key not in st.session_state:
    st.session_state[applied_races_key] = set()

if lineup_state_key not in st.session_state:
    st.session_state[lineup_state_key] = create_lineup_template_df()

if "riders_df" not in st.session_state:
    loaded_riders, riders_path = load_or_create_riders_df()
    st.session_state["riders_df"] = loaded_riders
else:
    _, riders_path = load_or_create_riders_df()
    st.session_state["riders_df"] = normalize_riders_df(st.session_state["riders_df"])

past_df = st.session_state[past_state_key]
applied_races: set[int] = st.session_state[applied_races_key]
lineup_df = normalize_lineup_df(st.session_state[lineup_state_key])
riders_df = st.session_state["riders_df"]

venue_feat = summarize_venue_feature(past_df)
st.info(
    f"**{selected_venue}（{selected_date.isoformat()}）** 過去データ反映中 ／ "
    f"傾向: **{venue_feat['傾向ラベル']}** ／ "
    f"1号艇1着率: **{venue_feat['1号艇1着率']}** ／ "
    f"4〜6号艇1着比率: **{venue_feat['4〜6号艇1着比率']}**"
)

with st.expander(f"📈 {selected_venue} の艇番別入賞率グラフ・12場比較", expanded=True):
    total_past_runs = int(past_df["出走回数"].sum())
    if total_past_runs <= 0:
        st.caption("※ まだ過去データの出走回数が0のため、0%で表示されています。第3章から結果を足し算するとグラフに反映されます。")
    st.markdown(f"**{selected_venue} 艇番別 1〜3着率（%）**")
    chart_df = build_venue_chart_df(past_df)
    st.bar_chart(chart_df, use_container_width=True)

    st.markdown("**全12場 1号艇1着率（%）比較**")
    all_venues_df = build_all_venues_compare_df()
    st.bar_chart(all_venues_df, use_container_width=True)

with st.expander("過去データCSVの確認・差し替え", expanded=False):
    st.dataframe(past_df, use_container_width=True, hide_index=True)
    uploaded_past_csv = st.file_uploader(
        f"{selected_venue} 過去データCSVをアップロード（艇番,1着回数,2着回数,3着回数,出走回数）",
        type=["csv"],
        key=f"upload_past_{selected_venue}",
    )
    if uploaded_past_csv is not None:
        parsed_past = normalize_past_df(read_csv_auto_encoding(uploaded_past_csv))
        st.session_state[past_state_key] = parsed_past
        save_past_df(parsed_past, past_path)
        past_df = parsed_past
        st.success(f"{selected_venue} の過去データCSVを更新しました。")
    st.download_button(
        label=f"⬇️ {selected_venue} 過去データCSVをダウンロード",
        data=df_to_csv_bytes(past_df),
        file_name=f"{selected_venue}_past.csv",
        mime="text/csv",
        use_container_width=True,
    )


st.divider()


# =====================================================================
# 2. 出走選手を割り当てる（1R〜12R一括対応・エラー回避版）
# =====================================================================
st.header("2️⃣ 出走選手を割り当てる（1R〜12R一括対応）")

selected_riders: dict[int, str] = {}
rider_names_sorted = sorted(riders_df["選手名"].unique().tolist())
rider_options = ["（未選択 / 平均）"] + rider_names_sorted

target_race_no = st.selectbox(
    "予想・表示するレース（1R〜12R）",
    options=list(range(1, 13)),
    format_func=lambda r: f"{r}R",
    index=0,
    key=f"target_lineup_race_{selected_venue}_{selected_date.isoformat()}",
)
target_race_label = f"{target_race_no}R"
race_row = lineup_df[lineup_df["レース"] == target_race_label].iloc[0]

for r_num in range(1, 13):
    r_lbl = f"{r_num}R"
    r_row = lineup_df[lineup_df["レース"] == r_lbl].iloc[0]
    for b_num in range(1, 7):
        assigned_key = f"rider_assigned_{selected_venue}_{selected_date.isoformat()}_{r_num}_{b_num}"
        if assigned_key not in st.session_state:
            csv_name = str(r_row.get(f"{b_num}号艇", "")).strip()
            st.session_state[assigned_key] = (
                csv_name if (csv_name and csv_name in rider_options) else "（未選択 / 平均）"
            )

st.subheader(f"🚤 {target_race_label} の出走選手（1〜6号艇）")

rider_assign_mode = st.radio(
    "選手割り当て方法",
    options=["セレクト選択", "直接入力（確定ボタン式・IME安定）"],
    horizontal=False,
    key="rider_assign_mode_v2",
)

if rider_assign_mode == "セレクト選択":
    for boat_no in range(1, 7):
        assigned_key = f"rider_assigned_{selected_venue}_{selected_date.isoformat()}_{target_race_no}_{boat_no}"
        cur_val = st.session_state.get(assigned_key, "（未選択 / 平均）")
        if cur_val not in rider_options:
            cur_val = "（未選択 / 平均）"
        idx = rider_options.index(cur_val)
        picked = st.selectbox(
            f"{target_race_label} {boat_no}号艇 出走選手",
            options=rider_options,
            index=idx,
            key=f"rider_sel_{selected_venue}_{selected_date.isoformat()}_{target_race_no}_{boat_no}_{idx}",
        )
        st.session_state[assigned_key] = picked
        selected_riders[boat_no] = picked
else:
    with st.form(key=f"rider_direct_form_{selected_venue}_{selected_date.isoformat()}_{target_race_no}"):
        st.caption(
            f"{target_race_label} の6艇分を入力してから「✅ {target_race_label} の選手を反映」を押してください。"
        )
        direct_inputs: dict[int, str] = {}
        for boat_no in range(1, 7):
            assigned_key = f"rider_assigned_{selected_venue}_{selected_date.isoformat()}_{target_race_no}_{boat_no}"
            current_val = st.session_state.get(assigned_key, "（未選択 / 平均）")
            init_text = "" if current_val == "（未選択 / 平均）" else current_val
            direct_inputs[boat_no] = st.text_input(
                f"{target_race_label} {boat_no}号艇 選手名（直接入力）",
                value=init_text,
                placeholder="例: 山田",
                key=f"rider_txt_{selected_venue}_{selected_date.isoformat()}_{target_race_no}_{boat_no}",
            )

        submitted_riders = st.form_submit_button(
            f"✅ {target_race_label} の選手を反映", use_container_width=True
        )
        if submitted_riders:
            for boat_no in range(1, 7):
                assigned_key = f"rider_assigned_{selected_venue}_{selected_date.isoformat()}_{target_race_no}_{boat_no}"
                st.session_state[assigned_key] = match_rider_name(
                    direct_inputs[boat_no], rider_names_sorted
                )
            st.rerun()

    for boat_no in range(1, 7):
        assigned_key = f"rider_assigned_{selected_venue}_{selected_date.isoformat()}_{target_race_no}_{boat_no}"
        selected_riders[boat_no] = st.session_state.get(assigned_key, "（未選択 / 平均）")

with st.expander("📋 1R〜12R 出走選手の一括編集・CSV読込", expanded=False):
    st.caption("1R〜12Rの全出走表をまとめて編集し、「💾 1R〜12Rを一括保存」で反映できます。")
    with st.form(key=f"bulk_lineup_form_{selected_venue}_{selected_date.isoformat()}"):
        edited_lineup_df = st.data_editor(
            lineup_df,
            use_container_width=True,
            hide_index=True,
            num_rows="fixed",
            key=f"lineup_editor_{selected_venue}_{selected_date.isoformat()}",
        )
        bulk_save_clicked = st.form_submit_button("💾 1R〜12Rを一括保存", use_container_width=True)
        if bulk_save_clicked:
            normalized_bulk = normalize_lineup_df(edited_lineup_df)
            st.session_state[lineup_state_key] = normalized_bulk
            for r_num in range(1, 13):
                r_lbl = f"{r_num}R"
                r_row = normalized_bulk[normalized_bulk["レース"] == r_lbl].iloc[0]
                for b_num in range(1, 7):
                    c_name = str(r_row.get(f"{b_num}号艇", "")).strip()
                    assigned_key = f"rider_assigned_{selected_venue}_{selected_date.isoformat()}_{r_num}_{b_num}"
                    st.session_state[assigned_key] = (
                        c_name if (c_name and c_name in rider_options) else "（未選択 / 平均）"
                    )
            st.success("1R〜12Rの出走選手を一括保存・反映しました。")
            st.rerun()

    st.divider()
    st.download_button(
        label="📄 1R〜12R 出走選手ひな形CSVをダウンロード",
        data=df_to_csv_bytes(create_lineup_template_df()),
        file_name=f"lineup_template_{selected_venue}_{selected_date.isoformat()}.csv",
        mime="text/csv",
        use_container_width=True,
        key=f"dl_lineup_template_{selected_venue}_{selected_date.isoformat()}",
    )
    uploaded_lineup_csv = st.file_uploader(
        "1R〜12R出走選手CSVをアップロード（レース,1号艇〜6号艇 / 縦持ち対応）",
        type=["csv"],
        key=f"upload_lineup_{selected_venue}_{selected_date.isoformat()}",
    )
    if uploaded_lineup_csv is not None:
        parsed_lineup = normalize_lineup_df(read_csv_auto_encoding(uploaded_lineup_csv))
        st.session_state[lineup_state_key] = parsed_lineup
        for r_num in range(1, 13):
            r_lbl = f"{r_num}R"
            r_row = parsed_lineup[parsed_lineup["レース"] == r_lbl].iloc[0]
            for b_num in range(1, 7):
                c_name = str(r_row.get(f"{b_num}号艇", "")).strip()
                assigned_key = f"rider_assigned_{selected_venue}_{selected_date.isoformat()}_{r_num}_{b_num}"
                st.session_state[assigned_key] = (
                    c_name if (c_name and c_name in rider_options) else "（未選択 / 平均）"
                )
        st.success("1R〜12Rの出走選手CSVを一括読み込み・反映しました。")
        st.rerun()

    uploaded_riders_csv = st.file_uploader(
        "選手戦績CSVをアップロード（選手名,出走回数,1着回数,2着回数,3着回数）",
        type=["csv"],
        key="upload_riders_past_csv",
    )
    if uploaded_riders_csv is not None:
        parsed_riders = normalize_riders_df(read_csv_auto_encoding(uploaded_riders_csv))
        st.session_state["riders_df"] = parsed_riders
        save_riders_df(parsed_riders, riders_path)
        st.success(f"選手戦績CSV（{len(parsed_riders)}名）を読み込み、保存しました。")
        st.rerun()


st.divider()


# =====================================================================
# 3. 結果が出ているレースの着順を入力する
# =====================================================================
st.header("3️⃣ 結果が出ているレースの着順を入力する")
if applied_races:
    st.caption(f"過去データへ加算済みレース: {', '.join(f'{r}R' for r in sorted(applied_races))}")

input_mode = st.radio(
    "着順入力方法",
    options=["選択式（0〜6）", "直接入力（例: 123 / 1-2-3）"],
    horizontal=False,
    key="race_input_mode_v2",
)

current_race_df = normalize_race_df(st.session_state[race_state_key]).copy()
choices = [0, 1, 2, 3, 4, 5, 6]
parse_errors: list[str] = []

if input_mode == "選択式（0〜6）":
    for idx in range(12):
        race_label = f"{idx + 1}R"
        r_col1, r_col2, r_col3, r_col4 = st.columns([0.75, 1.0, 1.0, 1.0])
        with r_col1:
            st.markdown(f"**{race_label}**")
        with r_col2:
            v1 = st.selectbox(
                f"{race_label} 1着",
                options=choices,
                index=choices.index(int(current_race_df.loc[idx, "1着"])),
                key=f"sel_v2_{selected_venue}_{selected_date.isoformat()}_{idx}_1st",
                label_visibility="collapsed",
            )
        with r_col3:
            v2 = st.selectbox(
                f"{race_label} 2着",
                options=choices,
                index=choices.index(int(current_race_df.loc[idx, "2着"])),
                key=f"sel_v2_{selected_venue}_{selected_date.isoformat()}_{idx}_2nd",
                label_visibility="collapsed",
            )
        with r_col4:
            v3 = st.selectbox(
                f"{race_label} 3着",
                options=choices,
                index=choices.index(int(current_race_df.loc[idx, "3着"])),
                key=f"sel_v2_{selected_venue}_{selected_date.isoformat()}_{idx}_3rd",
                label_visibility="collapsed",
            )
        current_race_df.loc[idx, ["1着", "2着", "3着"]] = [v1, v2, v3]
else:
    for idx in range(12):
        race_label = f"{idx + 1}R"
        b1, b2, b3 = (
            int(current_race_df.loc[idx, "1着"]),
            int(current_race_df.loc[idx, "2着"]),
            int(current_race_df.loc[idx, "3着"]),
        )
        default_str = "" if (b1 == 0 and b2 == 0 and b3 == 0) else f"{b1}-{b2}-{b3}"
        d_col1, d_col2 = st.columns([0.7, 2.3])
        with d_col1:
            st.markdown(f"**{race_label}**")
        with d_col2:
            typed = st.text_input(
                f"{race_label} 着順入力",
                value=default_str,
                placeholder="例: 123 または 1-2-3",
                key=f"dir_v2_{selected_venue}_{selected_date.isoformat()}_{idx}",
                label_visibility="collapsed",
            )
        parsed = parse_direct_top3(typed)
        if parsed is None:
            parse_errors.append(race_label)
        else:
            current_race_df.loc[idx, ["1着", "2着", "3着"]] = [parsed[0], parsed[1], parsed[2]]

normalized_race_df = normalize_race_df(current_race_df)
st.session_state[race_state_key] = normalized_race_df

if parse_errors:
    st.warning(f"⚠️ 入力形式を確認してください: {', '.join(parse_errors)}")

dup_races = find_duplicate_races(normalized_race_df)
if dup_races:
    st.warning(f"⚠️ 同一レース内で1着・2着・3着の艇番が重複しています: {', '.join(dup_races)}")

tally_df = tally_race_df(normalized_race_df)

if st.button("💾 本日の結果CSVを保存", use_container_width=True):
    saved_file = save_race_df(normalized_race_df, selected_venue, selected_date)
    st.success(f"保存しました: `{saved_file}`")

if st.button("🔄 1R〜12R入力をクリア", use_container_width=True):
    st.session_state[race_state_key] = default_race_df()
    st.session_state[applied_races_key] = set()
    st.rerun()

with st.expander("結果CSVの読込・DL／過去データへの足し算", expanded=False):
    uploaded_race_csv = st.file_uploader(
        "1R〜12R結果CSVをアップロード（レース,1着,2着,3着）",
        type=["csv"],
        key=f"upload_race_{selected_venue}_{selected_date.isoformat()}",
    )
    if uploaded_race_csv is not None:
        st.session_state[race_state_key] = normalize_race_df(read_csv_auto_encoding(uploaded_race_csv))
        st.session_state[applied_races_key] = set()
        st.success("1R〜12R結果CSVを読み込みました。")
        st.rerun()

    st.download_button(
        label="⬇️ 1R〜12R結果CSVをダウンロード",
        data=df_to_csv_bytes(normalized_race_df),
        file_name=f"{selected_venue}_{selected_date.isoformat()}.csv",
        mime="text/csv",
        use_container_width=True,
    )

    st.divider()
    applied_text = ", ".join(f"{r}R" for r in sorted(applied_races)) if applied_races else "なし"
    st.caption(f"過去データ対象: `{past_path}` ／ 加算済みレース: {applied_text}")
    confirm_past_action = st.checkbox(
        f"{selected_venue} の過去データに未反映レースを足し算することに同意する",
        value=False,
        key=f"confirm_past_action_{selected_venue}",
    )
    if st.button(
        "➕ 過去データに足し算（未反映レースのみ）",
        type="primary",
        use_container_width=True,
        disabled=not confirm_past_action,
    ):
        if dup_races:
            st.error(f"重複艇番があるため加算を中止しました: {', '.join(dup_races)}")
        else:
            unapplied_tally, newly_added = tally_unapplied_races(normalized_race_df, applied_races)
            if not newly_added:
                st.info("新しく足し算できる未反映レースがありません。")
            else:
                updated_past = past_df.copy()
                for col in ["1着回数", "2着回数", "3着回数", "出走回数"]:
                    updated_past[col] = (
                        pd.to_numeric(updated_past[col], errors="coerce").fillna(0).astype(int)
                        + pd.to_numeric(unapplied_tally[col], errors="coerce").fillna(0).astype(int)
                    )
                st.session_state[past_state_key] = updated_past
                save_past_df(updated_past, past_path)
                applied_races.update(newly_added)
                st.session_state[applied_races_key] = applied_races
                st.success(f"{selected_venue} の過去データに **{', '.join(f'{r}R' for r in newly_added)}** を加算しました。")
                st.rerun()


st.divider()


# =====================================================================
# 4. 次のレースの入賞確率・3連単・大穴を予想する
# =====================================================================
finished_count = sum(
    1
    for _, row in normalized_race_df.iterrows()
    if any(1 <= int(row[c]) <= 6 for c in ("1着", "2着", "3着"))
)
next_race_no = min(12, finished_count + 1)

st.header(f"4️⃣ 次のレース（{next_race_no}R目安）入賞確率・3連単・大穴予想")

prob_df = compute_probabilities(
    past_df=past_df,
    recent_tally_df=tally_df,
    riders_df=riders_df,
    selected_riders=selected_riders,
    prior_weight=prior_weight,
    recent_weight=recent_weight,
    rider_weight=rider_weight,
)

st.subheader(f"📊 {selected_venue} {next_race_no}R目安 入賞確率")
render_mobile_prob_table(prob_df)

top_n_tri = 5
main_tri_df, upset_tri_df = compute_trifecta_main_and_upset(
    prob_df=prob_df,
    top_n=top_n_tri,
    upset_max_prob=upset_max_prob,
)

st.subheader(f"🎯 {selected_venue} 3連単 本命・上位候補（上位5点）")
render_trifecta_table(main_tri_df.head(5), score_col="推定確率(%)")

st.subheader(f"💥 {selected_venue} 3連単 大穴候補（上位5点）")
render_trifecta_table(upset_tri_df.head(5), score_col="大穴スコア")
