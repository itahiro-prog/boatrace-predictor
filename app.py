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
