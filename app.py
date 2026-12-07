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

# --- iPhone向け：ボタン・セレクトボックス・直接入力欄・行間・グラフスクロール調整CSS ---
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

    div[data-baseweb="popover"] > div,
    div[data-baseweb="popover"] ul,
    div[data-baseweb="menu"] {
        max-height: 24vh !important;
        overflow-y: auto !important;
    }

    div[data-testid="stVegaLiteChart"],
    div[data-testid="stVegaLiteChart"] > div,
    div[data-testid="stVegaLiteChart"] canvas,
    div[data-testid="stArrowVegaLiteChart"],
    div[data-testid="stArrowVegaLiteChart"] > div,
    div[data-testid="stArrowVegaLiteChart"] canvas {
        pointer-events: none !important;
        touch-action: pan-y !important;
    }

    section.main,
    div[data-testid="stMainBlockContainer"] {
        padding-bottom: 22rem !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

VENUES_DIR = Path("venues")
RESULTS_DIR = Path("results")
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
    "芦屋",
    "下関",
    "宮島",
    "桐生",
    "戸田",
    "江戸川",
    "三国",
    "児島",
    "多摩川",
    "徳山",
    "尼崎",
    "福岡",
           
]

BOATS = [f"{i}号艇" for i in range(1, 7)]
PAST_COLS = ["艇番", "1着回数", "2着回数", "3着回数", "出走回数"]
RACE_COLS = ["レース", "1着", "2着", "3着"]
RANK_OPTIONS = ["未設定", "A1", "A2", "B1", "B2"]
RANK_WIDE_COLS = ["レース"] + [f"{b}号艇" for b in range(1, 7)]

# 級別ランクごとの基準補正倍率（B1を1.00基準に設定）
RANK_BASE_MULTIPLIERS: dict[str, tuple[float, float, float]] = {
    "未設定": (1.00, 1.00, 1.00),
    "A1": (1.45, 1.30, 1.18),
    "A2": (1.20, 1.15, 1.10),
    "B1": (1.00, 1.00, 1.00),
    "B2": (0.62, 0.72, 0.82),
}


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


def create_rank_template_df() -> pd.DataFrame:
    rows = []
    for r in range(1, 13):
        row = {"レース": f"{r}R"}
        for b in range(1, 7):
            row[f"{b}号艇"] = "未設定"
        rows.append(row)
    return pd.DataFrame(rows, columns=RANK_WIDE_COLS)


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

def normalize_rank_value(raw_val) -> str:
    s = str(raw_val).strip().upper()
    s = s.translate(str.maketrans("ＡＢ１２", "AB12")).replace("級", "")
    if s in ("A1", "A2", "B1", "B2"):
        return s
    return "未設定"


def normalize_rank_df(df: pd.DataFrame) -> pd.DataFrame:
    grid: dict[str, dict[str, str]] = {
        f"{r}R": {f"{b}号艇": "未設定" for b in range(1, 7)} for r in range(1, 13)
    }
    if df is None or df.empty:
        return create_rank_template_df()

    work = df.copy()
    work.columns = [str(c).strip() for c in work.columns]

    def norm_race_label(raw_r) -> str:
        s = str(raw_r).strip().upper()
        if s.isdigit() and 1 <= int(s) <= 12:
            return f"{int(s)}R"
        if s.endswith("R") and s[:-1].isdigit() and 1 <= int(s[:-1]) <= 12:
            return f"{int(s[:-1])}R"
        return ""

    for idx, row in work.iterrows():
        r_label = norm_race_label(row.get("レース", ""))
        if not r_label and idx < 12:
            r_label = f"{idx + 1}R"
        if r_label not in grid:
            continue
        for b in range(1, 7):
            col = f"{b}号艇"
            if col in work.columns:
                grid[r_label][col] = normalize_rank_value(row.get(col, "未設定"))

    return pd.DataFrame(
        [{"レース": f"{r}R", **grid[f"{r}R"]} for r in range(1, 13)],
        columns=RANK_WIDE_COLS,
    )


def parse_direct_ranks(raw_text: str) -> list[str] | None:
    s = str(raw_text).strip().upper()
    if s == "":
        return ["未設定"] * 6
    s = s.translate(str.maketrans("ＡＢ１２、，／/-", "AB12      "))
    s = s.replace("級", "")
    tokens = re.findall(r"(?:A1|A2|B1|B2|0|未設定)", s)
    if len(tokens) != 6:
        return None
    return ["未設定" if t in ("0", "未設定") else t for t in tokens]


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


def save_past_df(df: pd.DataFrame, csv_path: Path) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    normalize_past_df(df).to_csv(csv_path, index=False, encoding="utf-8-sig")


def overwrite_venue_csv_on_download(
    df: pd.DataFrame, state_key: str, csv_path: Path
) -> None:
    norm_df = normalize_past_df(df)
    st.session_state[state_key] = norm_df
    save_past_df(norm_df, csv_path)


def save_race_df(df: pd.DataFrame, venue: str, target_date: date) -> Path:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RESULTS_DIR / f"{venue}_{target_date.isoformat()}.csv"
    normalize_race_df(df).to_csv(out_path, index=False, encoding="utf-8-sig")
    return out_path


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


def build_venue_counts_chart_df(past_df: pd.DataFrame) -> pd.DataFrame:
    norm = normalize_past_df(past_df)
    rows = []
    for _, r in norm.iterrows():
        rows.append(
            {
                "艇番": str(r["艇番"]),
                "1着回数": int(r["1着回数"]),
                "2着回数": int(r["2着回数"]),
                "3着回数": int(r["3着回数"]),
            }
        )
    return pd.DataFrame(rows).set_index("艇番")


def build_venue_top3_rate_chart_df(past_df: pd.DataFrame) -> pd.DataFrame:
    norm = normalize_past_df(past_df)
    rows = []
    for _, r in norm.iterrows():
        w1 = int(r["1着回数"])
        w2 = int(r["2着回数"])
        w3 = int(r["3着回数"])
        runs = int(r["出走回数"])
        top3_rate = round((w1 + w2 + w3) / runs * 100.0, 1) if runs > 0 else 0.0
        rows.append(
            {
                "艇番": str(r["艇番"]),
                "3連率(%)": top3_rate,
            }
        )
    return pd.DataFrame(rows).set_index("艇番")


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


def get_initial_venue_from_params() -> str:
    raw = st.query_params.get("venue", "")
    if isinstance(raw, list):
        raw = raw[0] if raw else ""
    val = str(raw).strip()
    return val if val in VENUES else VENUES[0]


def get_initial_date_from_params() -> date:
    raw = st.query_params.get("date", "")
    if isinstance(raw, list):
        raw = raw[0] if raw else ""
    val = str(raw).strip()
    if val:
        try:
            return date.fromisoformat(val)
        except ValueError:
            pass
    return date.today()


def sync_venue_and_date_to_url(venue: str, target_date: date) -> None:
    prev_scope = st.session_state.get("_url_scope_key")
    cur_scope = f"{venue}_{target_date.isoformat()}"
    if prev_scope is not None and prev_scope != cur_scope:
        for idx in range(12):
            k = f"r{idx + 1}"
            if k in st.query_params:
                del st.query_params[k]
    st.session_state["_url_scope_key"] = cur_scope
    st.query_params["venue"] = venue
    st.query_params["date"] = target_date.isoformat()


def encode_race_df_to_params(race_df: pd.DataFrame) -> dict[str, str]:
    norm = normalize_race_df(race_df)
    params: dict[str, str] = {}
    for idx in range(12):
        b1, b2, b3 = (
            int(norm.loc[idx, "1着"]),
            int(norm.loc[idx, "2着"]),
            int(norm.loc[idx, "3着"]),
        )
        key = f"r{idx + 1}"
        if any(1 <= x <= 6 for x in (b1, b2, b3)):
            params[key] = f"{b1}{b2}{b3}"
    return params


def decode_race_df_from_params() -> pd.DataFrame:
    df = default_race_df()
    for idx in range(12):
        raw_val = st.query_params.get(f"r{idx + 1}", "")
        if isinstance(raw_val, list):
            raw_val = raw_val[0] if raw_val else ""
        parsed = parse_direct_top3(str(raw_val))
        if parsed is not None:
            df.loc[idx, ["1着", "2着", "3着"]] = [parsed[0], parsed[1], parsed[2]]
    return normalize_race_df(df)


def sync_race_params_to_url(race_df: pd.DataFrame) -> None:
    encoded = encode_race_df_to_params(race_df)
    for idx in range(12):
        k = f"r{idx + 1}"
        if k in encoded:
            st.query_params[k] = encoded[k]
        elif k in st.query_params:
            del st.query_params[k]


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


def compute_rank_multipliers(
    selected_ranks: dict[int, str],
    rank_weight: float = 1.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    mult_1st = np.ones(6, dtype=float)
    mult_2nd = np.ones(6, dtype=float)
    mult_3rd = np.ones(6, dtype=float)

    eff = float(rank_weight)
    if eff <= 0.0:
        return mult_1st, mult_2nd, mult_3rd

    for boat_no in range(1, 7):
        idx = boat_no - 1
        rank_str = normalize_rank_value(selected_ranks.get(boat_no, "未設定"))
        b1, b2, b3 = RANK_BASE_MULTIPLIERS.get(rank_str, (1.0, 1.0, 1.0))
        mult_1st[idx] = np.clip(1.0 + (b1 - 1.0) * eff, 0.4, 2.0)
        mult_2nd[idx] = np.clip(1.0 + (b2 - 1.0) * eff, 0.4, 2.0)
        mult_3rd[idx] = np.clip(1.0 + (b3 - 1.0) * eff, 0.4, 2.0)

    return mult_1st, mult_2nd, mult_3rd


def compute_probabilities(
    past_df: pd.DataFrame,
    recent_tally_df: pd.DataFrame | None = None,
    selected_ranks: dict[int, str] | None = None,
    prior_weight: float = 5.0,
    recent_weight: float = 1.5,
    rank_weight: float = 1.0,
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

    m1, m2, m3 = compute_rank_multipliers(
        selected_ranks=selected_ranks if selected_ranks is not None else {},
        rank_weight=rank_weight,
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


def evaluate_race_hit(
    actual_top3: tuple[int, int, int],
    past_df: pd.DataFrame,
    prior_race_df: pd.DataFrame,
    race_ranks: dict[int, str],
    prior_weight: float,
    recent_weight: float,
    rank_weight: float,
    top_n: int = 5,
    upset_max_prob: float = 2.0,
) -> dict[str, str]:
    b1, b2, b3 = actual_top3
    actual_str = f"{b1}-{b2}-{b3}"
    if not (1 <= b1 <= 6 and 1 <= b2 <= 6 and 1 <= b3 <= 6):
        return {
            "結果": actual_str if any(x > 0 for x in actual_top3) else "未入力",
            "本命判定": "-",
            "大穴判定": "-",
            "1着予想順位": "-",
        }
    if len({b1, b2, b3}) < 3:
        return {
            "結果": actual_str,
            "本命判定": "重複あり",
            "大穴判定": "重複あり",
            "1着予想順位": "-",
        }

    prior_tally = tally_race_df(prior_race_df)
    prob_df = compute_probabilities(
        past_df=past_df,
        recent_tally_df=prior_tally,
        selected_ranks=race_ranks,
        prior_weight=prior_weight,
        recent_weight=recent_weight,
        rank_weight=rank_weight,
    )
    main_df, upset_df = compute_trifecta_main_and_upset(
        prob_df=prob_df,
        top_n=top_n,
        upset_max_prob=upset_max_prob,
    )

    main_list = main_df["買い目"].astype(str).tolist()
    upset_list = upset_df["買い目"].astype(str).tolist()

    main_hit = f"🎯 的中（{main_list.index(actual_str) + 1}位）" if actual_str in main_list else "×"
    upset_hit = f"💥 的中（{upset_list.index(actual_str) + 1}位）" if actual_str in upset_list else "×"

    ranked_1st = prob_df.sort_values(by="1着確率(%)", ascending=False).reset_index(drop=True)
    boat1_label = f"{b1}号艇"
    rank_1st_matches = ranked_1st.index[ranked_1st["艇番"] == boat1_label].tolist()
    rank_1st_txt = f"{boat1_label} {rank_1st_matches[0] + 1}位" if rank_1st_matches else "-"

    return {
        "結果": actual_str,
        "本命判定": main_hit,
        "大穴判定": upset_hit,
        "1着予想順位": rank_1st_txt,
    }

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
    rank_weight = st.slider("級別ランク（A1〜B2）の反映度", min_value=0.0, max_value=2.0, value=1.0, step=0.2)
    upset_max_prob = st.slider("大穴候補の確率上限(%)", min_value=0.5, max_value=5.0, value=2.0, step=0.5)


st.title("🚤 ボートレース 3連単予想アプリ")


# =====================================================================
# 1. レース場と日付を選ぶ（過去データ反映済み状態にする）
# =====================================================================
st.header("1️⃣ レース場と日付を選ぶ（過去データ反映）")

init_venue = get_initial_venue_from_params()
selected_venue = st.pills(
    "開催場を選択",
    options=VENUES,
    default=init_venue,
    selection_mode="single",
    key="top_venue_pills",
)
if not selected_venue:
    selected_venue = init_venue

init_date = get_initial_date_from_params()
selected_date = st.date_input("対象日", value=init_date, key="top_date_input")
if not isinstance(selected_date, date):
    selected_date = init_date

sync_venue_and_date_to_url(selected_venue, selected_date)

past_state_key = f"past_df_{selected_venue}"
race_state_key = f"race_df_{selected_venue}_{selected_date.isoformat()}"
applied_races_key = f"applied_races_{selected_venue}_{selected_date.isoformat()}"
rank_state_key = f"rank_df_{selected_venue}_{selected_date.isoformat()}"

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
        st.session_state[race_state_key] = decode_race_df_from_params()

if applied_races_key not in st.session_state:
    st.session_state[applied_races_key] = set()

if rank_state_key not in st.session_state:
    st.session_state[rank_state_key] = create_rank_template_df()

past_df = st.session_state[past_state_key]
applied_races: set[int] = st.session_state[applied_races_key]
rank_df = normalize_rank_df(st.session_state[rank_state_key])

venue_feat = summarize_venue_feature(past_df)
st.info(
    f"**{selected_venue}（{selected_date.isoformat()}）** 過去データ反映中 ／ "
    f"傾向: **{venue_feat['傾向ラベル']}** ／ "
    f"1号艇1着率: **{venue_feat['1号艇1着率']}** ／ "
    f"4〜6号艇1着比率: **{venue_feat['4〜6号艇1着比率']}**"
)

if int(past_df["出走回数"].sum()) <= 0:
    st.caption(
        "※ まだ過去データの出走回数が0のため、0で表示されています。第3章から結果を足し算すると反映されます。"
    )

st.subheader(f"📈 {selected_venue} 艇番別 1〜3着回数")
counts_chart_df = build_venue_counts_chart_df(past_df)
st.bar_chart(counts_chart_df, use_container_width=True)

st.subheader(f"📊 {selected_venue} 艇番別 3連率（%）")
top3_rate_chart_df = build_venue_top3_rate_chart_df(past_df)
st.bar_chart(top3_rate_chart_df, use_container_width=True)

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
        label=f"⬇️ {selected_venue} 過去データCSVをダウンロード（venues/{selected_venue}.csv に上書き保存）",
        data=df_to_csv_bytes(past_df),
        file_name=f"{selected_venue}.csv",
        mime="text/csv",
        use_container_width=True,
        on_click=overwrite_venue_csv_on_download,
        args=(past_df, past_state_key, past_path),
    )


st.divider()


# =====================================================================
# 2. 各艇の選手ランク（級別: A1 / A2 / B1 / B2）を設定する
# =====================================================================
st.header("2️⃣ 各艇の選手ランク（級別）を設定する")

selected_ranks: dict[int, str] = {}

target_race_no = st.selectbox(
    "予想・表示するレース（1R〜12R）",
    options=list(range(1, 13)),
    format_func=lambda r: f"{r}R",
    index=0,
    key=f"target_rank_race_{selected_venue}_{selected_date.isoformat()}",
)
target_race_label = f"{target_race_no}R"

for r_num in range(1, 13):
    r_lbl = f"{r_num}R"
    r_row = rank_df[rank_df["レース"] == r_lbl].iloc[0]
    for b_num in range(1, 7):
        r_key = f"boat_rank_{selected_venue}_{selected_date.isoformat()}_{r_num}_{b_num}"
        if r_key not in st.session_state:
            st.session_state[r_key] = normalize_rank_value(r_row.get(f"{b_num}号艇", "未設定"))

st.subheader(f"🏅 {target_race_label} の選手ランク（1〜6号艇）")

rank_input_mode = st.radio(
    "ランク入力方法",
    options=["セレクト選択（A1/A2/B1/B2）", "6艇まとめて直接入力（例: A1 B1 A2 B1 B2 A1）"],
    horizontal=False,
    key="rank_input_mode_v1",
)

if rank_input_mode == "セレクト選択（A1/A2/B1/B2）":
    for boat_no in range(1, 7):
        r_key = f"boat_rank_{selected_venue}_{selected_date.isoformat()}_{target_race_no}_{boat_no}"
        cur_rank = normalize_rank_value(st.session_state.get(r_key, "未設定"))
        idx = RANK_OPTIONS.index(cur_rank)
        picked_rank = st.selectbox(
            f"{target_race_label} {boat_no}号艇 ランク",
            options=RANK_OPTIONS,
            index=idx,
            key=f"rank_sel_{selected_venue}_{selected_date.isoformat()}_{target_race_no}_{boat_no}_{idx}",
        )
        st.session_state[r_key] = picked_rank
        selected_ranks[boat_no] = picked_rank
else:
    with st.form(key=f"rank_direct_form_{selected_venue}_{selected_date.isoformat()}_{target_race_no}"):
        cur_list = [
            st.session_state.get(
                f"boat_rank_{selected_venue}_{selected_date.isoformat()}_{target_race_no}_{b}",
                "未設定",
            )
            for b in range(1, 7)
        ]
        init_line = "" if all(x == "未設定" for x in cur_list) else " ".join(cur_list)
        typed_ranks = st.text_input(
            f"{target_race_label} 1〜6号艇のランク（スペース区切りで6艇分）",
            value=init_line,
            placeholder="例: A1 B1 A2 B1 B2 A1",
            key=f"rank_txt_{selected_venue}_{selected_date.isoformat()}_{target_race_no}",
        )
        submitted_ranks = st.form_submit_button(
            f"✅ {target_race_label} のランクを反映", use_container_width=True
        )
        if submitted_ranks:
            parsed_list = parse_direct_ranks(typed_ranks)
            if parsed_list is None:
                st.error("⚠️ A1・A2・B1・B2（未設定は 0）を6艇分スペース区切りで入力してください。")
            else:
                for boat_no in range(1, 7):
                    r_key = f"boat_rank_{selected_venue}_{selected_date.isoformat()}_{target_race_no}_{boat_no}"
                    st.session_state[r_key] = parsed_list[boat_no - 1]
                st.rerun()

    for boat_no in range(1, 7):
        r_key = f"boat_rank_{selected_venue}_{selected_date.isoformat()}_{target_race_no}_{boat_no}"
        selected_ranks[boat_no] = normalize_rank_value(st.session_state.get(r_key, "未設定"))

if st.button(f"🔄 {target_race_label} のランクを未設定に戻す", use_container_width=True):
    for boat_no in range(1, 7):
        r_key = f"boat_rank_{selected_venue}_{selected_date.isoformat()}_{target_race_no}_{boat_no}"
        st.session_state[r_key] = "未設定"
    st.rerun()

with st.expander("📋 1R〜12R ランクの一括編集・CSV読込", expanded=False):
    current_grid_rows = []
    for r_num in range(1, 13):
        row_dict = {"レース": f"{r_num}R"}
        for b_num in range(1, 7):
            r_key = f"boat_rank_{selected_venue}_{selected_date.isoformat()}_{r_num}_{b_num}"
            row_dict[f"{b_num}号艇"] = normalize_rank_value(st.session_state.get(r_key, "未設定"))
        current_grid_rows.append(row_dict)
    grid_df = pd.DataFrame(current_grid_rows, columns=RANK_WIDE_COLS)

    with st.form(key=f"bulk_rank_form_{selected_venue}_{selected_date.isoformat()}"):
        edited_rank_df = st.data_editor(
            grid_df,
            use_container_width=True,
            hide_index=True,
            num_rows="fixed",
            column_config={
                f"{b}号艇": st.column_config.SelectboxColumn(
                    f"{b}号艇", options=RANK_OPTIONS, required=True
                )
                for b in range(1, 7)
            },
            key=f"rank_editor_{selected_venue}_{selected_date.isoformat()}",
        )
        bulk_rank_clicked = st.form_submit_button("💾 1R〜12Rのランクを一括保存", use_container_width=True)
        if bulk_rank_clicked:
            normalized_bulk_rank = normalize_rank_df(edited_rank_df)
            st.session_state[rank_state_key] = normalized_bulk_rank
            for r_num in range(1, 13):
                r_row = normalized_bulk_rank[normalized_bulk_rank["レース"] == f"{r_num}R"].iloc[0]
                for b_num in range(1, 7):
                    r_key = f"boat_rank_{selected_venue}_{selected_date.isoformat()}_{r_num}_{b_num}"
                    st.session_state[r_key] = normalize_rank_value(r_row.get(f"{b_num}号艇", "未設定"))
            st.success("1R〜12Rの選手ランクを一括反映しました。")
            st.rerun()

    st.divider()
    st.download_button(
        label="📄 1R〜12R ランクひな形CSVをダウンロード",
        data=df_to_csv_bytes(create_rank_template_df()),
        file_name=f"rank_template_{selected_venue}_{selected_date.isoformat()}.csv",
        mime="text/csv",
        use_container_width=True,
        key=f"dl_rank_template_{selected_venue}_{selected_date.isoformat()}",
    )
    uploaded_rank_csv = st.file_uploader(
        "1R〜12RランクCSVをアップロード（レース,1号艇〜6号艇）",
        type=["csv"],
        key=f"upload_rank_{selected_venue}_{selected_date.isoformat()}",
    )
    if uploaded_rank_csv is not None:
        parsed_rank_df = normalize_rank_df(read_csv_auto_encoding(uploaded_rank_csv))
        st.session_state[rank_state_key] = parsed_rank_df
        for r_num in range(1, 13):
            r_row = parsed_rank_df[parsed_rank_df["レース"] == f"{r_num}R"].iloc[0]
            for b_num in range(1, 7):
                r_key = f"boat_rank_{selected_venue}_{selected_date.isoformat()}_{r_num}_{b_num}"
                st.session_state[r_key] = normalize_rank_value(r_row.get(f"{b_num}号艇", "未設定"))
        st.success("1R〜12RのランクCSVを読み込み・反映しました。")
        st.rerun()


st.divider()


# =====================================================================
# 3. 結果が出ているレースの着順を入力する
# =====================================================================
st.header("3️⃣ 結果が出ているレースの着順を入力する")
if applied_races:
    st.caption(f"過去データへ加算済みレース: {', '.join(f'{r}R' for r in sorted(applied_races))}")

current_race_df = normalize_race_df(st.session_state[race_state_key]).copy()
parse_errors: list[str] = []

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
sync_race_params_to_url(normalized_race_df)

if parse_errors:
    st.warning(f"⚠️ 入力形式を確認してください: {', '.join(parse_errors)}")

dup_races = find_duplicate_races(normalized_race_df)
if dup_races:
    st.warning(f"⚠️ 同一レース内で1着・2着・3着の艇番が重複しています: {', '.join(dup_races)}")

tally_df = tally_race_df(normalized_race_df)

st.subheader("🎯 入力済みレースの的中判定")
hit_rows = []
for idx in range(12):
    r_num = idx + 1
    r_lbl = f"{r_num}R"
    actual_tuple = (
        int(normalized_race_df.loc[idx, "1着"]),
        int(normalized_race_df.loc[idx, "2着"]),
        int(normalized_race_df.loc[idx, "3着"]),
    )
    if not any(1 <= x <= 6 for x in actual_tuple):
        continue

    prior_df = normalized_race_df.iloc[:idx].copy()
    r_ranks = {
        b_num: normalize_rank_value(
            st.session_state.get(
                f"boat_rank_{selected_venue}_{selected_date.isoformat()}_{r_num}_{b_num}",
                "未設定",
            )
        )
        for b_num in range(1, 7)
    }
    judged = evaluate_race_hit(
        actual_top3=actual_tuple,
        past_df=past_df,
        prior_race_df=prior_df,
        race_ranks=r_ranks,
        prior_weight=prior_weight,
        recent_weight=recent_weight,
        rank_weight=rank_weight,
        top_n=5,
        upset_max_prob=upset_max_prob,
    )
    hit_rows.append({"レース": r_lbl, **judged})

if hit_rows:
    st.dataframe(pd.DataFrame(hit_rows), use_container_width=True, hide_index=True)
else:
    st.caption("※ 着順を入力すると、各レースの本命・大穴的中判定がここに表示されます。")

if st.button("💾 本日の結果CSVを保存", use_container_width=True):
    saved_file = save_race_df(normalized_race_df, selected_venue, selected_date)
    st.success(f"保存しました: `{saved_file}`")

if st.button("🔄 1R〜12R入力をクリア", use_container_width=True):
    empty_race_df = default_race_df()
    st.session_state[race_state_key] = empty_race_df
    st.session_state[applied_races_key] = set()
    sync_race_params_to_url(empty_race_df)
    st.rerun()

confirm_key = f"confirm_past_action_{selected_venue}"
confirm_cb_key = f"confirm_past_cb_{selected_venue}"
reset_confirm_key = f"reset_confirm_{selected_venue}"

if st.session_state.get(reset_confirm_key, False):
    st.session_state[confirm_cb_key] = False
    st.session_state[confirm_key] = False
    st.session_state[reset_confirm_key] = False

with st.expander(
    "結果CSVの読込・DL／過去データへの足し算",
    expanded=bool(st.session_state.get(confirm_key, False)),
):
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
        key=confirm_cb_key,
    )
    if confirm_past_action:
        st.session_state[confirm_key] = True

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
                st.session_state[reset_confirm_key] = True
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
    selected_ranks=selected_ranks,
    prior_weight=prior_weight,
    recent_weight=recent_weight,
    rank_weight=rank_weight,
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
