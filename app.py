from datetime import date
from io import BytesIO, StringIO
from pathlib import Path
import re
import numpy as np
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="ボートレース 入賞確率予想アプリ",
    page_icon="🚤",
    layout="wide",
)

# --- iPhone向け：ボタン・セレクトボックス・直接入力欄・行間を大きくするCSS ---
st.markdown(
    """
    <style>
    /* ボタンの高さ・文字サイズ拡大 */
    div.stButton > button {
        min-height: 3.1rem;
        font-size: 1.02rem;
        font-weight: 600;
        margin-bottom: 0.35rem;
    }

    /* セレクトボックスの選択枠の高さ・文字サイズ拡大（Safari自動ズーム防止にも有効） */
    div[data-baseweb="select"] > div {
        min-height: 2.9rem;
        font-size: 1.05rem;
        font-weight: 600;
        padding-top: 0.25rem;
        padding-bottom: 0.25rem;
    }

    /* セレクトボックス内の表示テキスト調整 */
    div[data-baseweb="select"] span {
        font-size: 1.05rem;
    }

    /* 直接入力テキストボックスの高さ・文字サイズ拡大 */
    div[data-testid="stTextInput"] input {
        min-height: 2.9rem;
        font-size: 1.05rem;
        font-weight: 600;
    }

    /* 行同士の間隔を少し広げて誤タップを軽減 */
    div[data-testid="stHorizontalBlock"] {
        margin-bottom: 0.35rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

VENUES_DIR = Path("venues")
RESULTS_DIR = Path("results")
VENUES_DIR.mkdir(parents=True, exist_ok=True)
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

# 画面一番上の開催場セレクトボックス（指定の12場）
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


def default_past_df() -> pd.DataFrame:
    """初期状態の過去データ（1号艇〜6号艇）を作成する"""
    return pd.DataFrame(
        [
            {
                "艇番": boat,
                "1着回数": 0,
                "2着回数": 0,
                "3着回数": 0,
                "出走回数": 0,
            }
            for boat in BOATS
        ]
    )


def default_race_df() -> pd.DataFrame:
    """初期状態の1R〜12R入力テーブルを作成する（0は未入力・対象外）"""
    return pd.DataFrame(
        [
            {
                "レース": f"{r}R",
                "1着": 0,
                "2着": 0,
                "3着": 0,
            }
            for r in range(1, 13)
        ]
    )


def normalize_past_df(df: pd.DataFrame) -> pd.DataFrame:
    """過去データCSVの列名・型・行順を正規化する"""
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
    """1R〜12R結果CSVの列名・型・行順（1R〜12R、0〜6の整数）を正規化する"""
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


def read_csv_auto_encoding(source) -> pd.DataFrame:
    """アップロードファイルまたはPathをUTF-8 / CP932自動判別でDataFrame化する"""
    if isinstance(source, Path):
        raw = source.read_bytes()
    else:
        raw = source.getvalue()

    for enc in ("utf-8-sig", "utf-8", "cp932", "shift_jis"):
        try:
            text = raw.decode(enc)
            return pd.read_csv(StringIO(text))
        except Exception:
            continue

    return pd.read_csv(StringIO(raw.decode("utf-8", errors="replace")))


def load_or_create_venue_past_df(venue: str) -> tuple[pd.DataFrame, Path]:
    """venues/{開催場名}.csv を読み込む（存在しなければ作成する）"""
    csv_path = VENUES_DIR / f"{venue}.csv"
    if csv_path.exists():
        loaded = normalize_past_df(read_csv_auto_encoding(csv_path))
    else:
        loaded = default_past_df()
        loaded.to_csv(csv_path, index=False, encoding="utf-8-sig")
    return loaded, csv_path


def save_past_df(df: pd.DataFrame, csv_path: Path) -> None:
    """過去データCSVを保存する"""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    normalize_past_df(df).to_csv(csv_path, index=False, encoding="utf-8-sig")


def save_race_df(df: pd.DataFrame, venue: str, target_date: date) -> Path:
    """results/{開催場名}_{YYYY-MM-DD}.csv を保存する"""
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out_path = RESULTS_DIR / f"{venue}_{target_date.isoformat()}.csv"
    normalize_race_df(df).to_csv(out_path, index=False, encoding="utf-8-sig")
    return out_path


def df_to_csv_bytes(df: pd.DataFrame) -> bytes:
    """DataFrameをUTF-8（BOM付き）CSVバイト列に変換する"""
    buf = BytesIO()
    df.to_csv(buf, index=False, encoding="utf-8-sig")
    return buf.getvalue()


def parse_direct_top3(raw_text: str) -> tuple[int, int, int] | None:
    """
    直接入力文字列（例: '123', '1-2-3', '1,2,3', '1 2 3', '0'）を (1着, 2着, 3着) に変換する。
    不正な桁数や 7 以上の数字が含まれる場合は None を返す。
    """
    s = str(raw_text).strip()
    if s == "" or s == "0":
        return (0, 0, 0)

    # 全角数字・区切り文字を半角・空白に正規化
    trans = str.maketrans("０１２３４５６－−ー、，／/", "0123456   ,,//")
    s = s.translate(trans)

    tokens = re.findall(r"[0-6]", s)
    # 区切り文字がない連続数字（例: "123"）の場合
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
    """1着・2着・3着内で重複する艇番（1〜6）があるレース名を返す"""
    dups = []
    for _, row in race_df.iterrows():
        boats = [int(row["1着"]), int(row["2着"]), int(row["3着"])]
        valid = [b for b in boats if 1 <= b <= 6]
        if len(valid) != len(set(valid)):
            dups.append(str(row["レース"]))
    return dups


def tally_race_df(race_df: pd.DataFrame) -> pd.DataFrame:
    """1R〜12R入力テーブルから艇番別の1着・2着・3着・出走回数を集計する"""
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

    rows = []
    for i in range(1, 7):
        rows.append(
            {
                "艇番": f"{i}号艇",
                "1着回数": counts[i]["1着回数"],
                "2着回数": counts[i]["2着回数"],
                "3着回数": counts[i]["3着回数"],
                "出走回数": counts[i]["出走回数"],
            }
        )
    return pd.DataFrame(rows)


def tally_unapplied_races(
    race_df: pd.DataFrame, already_applied: set[int]
) -> tuple[pd.DataFrame, list[int]]:
    """
    入力済みのレース（1〜6の着順が1つ以上あるレース）のうち、
    already_applied に含まれない未反映レースだけを集計し、今回加算したレース番号リストを返す。
    """
    target_rows = []
    newly_applied: list[int] = []

    for idx, row in race_df.iterrows():
        race_no = idx + 1
        b1 = int(row["1着"])
        b2 = int(row["2着"])
        b3 = int(row["3着"])
        has_result = any(1 <= b <= 6 for b in (b1, b2, b3))

        if has_result and race_no not in already_applied:
            target_rows.append(row)
            newly_applied.append(race_no)

    if not target_rows:
        return tally_race_df(pd.DataFrame(columns=RACE_COLS)), []

    sub_df = pd.DataFrame(target_rows)
    return tally_race_df(sub_df), newly_applied


def compute_probabilities(
    past_df: pd.DataFrame,
    recent_tally_df: pd.DataFrame | None = None,
    prior_weight: float = 5.0,
    recent_weight: float = 1.5,
) -> pd.DataFrame:
    """
    過去データに本日の1R〜12R集計（重み付き）を加味して入賞確率を計算する。
    recent_weight が大きいほど本日の1R〜12R結果が強く反映される。
    """
    norm = normalize_past_df(past_df).astype({"艇番": str})
    for c in ["1着回数", "2着回数", "3着回数", "出走回数"]:
        norm[c] = pd.to_numeric(norm[c], errors="coerce").fillna(0.0)

    if recent_tally_df is not None and recent_weight > 0.0:
        rec = normalize_past_df(recent_tally_df)
        for c in ["1着回数", "2着回数", "3着回数", "出走回数"]:
            norm[c] = norm[c] + pd.to_numeric(rec[c], errors="coerce").fillna(0.0) * float(recent_weight)

    base_1st = np.array([0.45, 0.18, 0.14, 0.10, 0.08, 0.05])
    base_2nd = np.array([0.22, 0.22, 0.18, 0.15, 0.13, 0.10])
    base_3rd = np.array([0.14, 0.18, 0.20, 0.18, 0.16, 0.14])

    rows = []
    for idx in range(6):
        boat = f"{idx + 1}号艇"
        w1 = float(norm.loc[idx, "1着回数"])
        w2 = float(norm.loc[idx, "2着回数"])
        w3 = float(norm.loc[idx, "3着回数"])
        runs = float(norm.loc[idx, "出走回数"])

        denom = runs + prior_weight
        p1 = (w1 + prior_weight * base_1st[idx]) / denom if denom > 0 else base_1st[idx]
        p2 = (w2 + prior_weight * base_2nd[idx]) / denom if denom > 0 else base_2nd[idx]
        p3 = (w3 + prior_weight * base_3rd[idx]) / denom if denom > 0 else base_3rd[idx]
        p_top3 = min(1.0, max(0.0, p1 + p2 + p3))

        rows.append(
            {
                "艇番": boat,
                "出走回数": int(round(runs)),
                "1着確率(%)": round(p1 * 100, 1),
                "2着確率(%)": round(p2 * 100, 1),
                "3着確率(%)": round(p3 * 100, 1),
                "3連対目安(%)": round(p_top3 * 100, 1),
            }
        )

    return pd.DataFrame(rows)


def compute_exacta_and_trifecta_candidates(
    prob_df: pd.DataFrame,
    top_n: int = 10,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    prob_df（艇番, 1着確率(%), 2着確率(%), 3着確率(%)）から
    2連単（1着-2着）と3連単（1着-2着-3着）の期待度上位候補を算出する。
    """
    boats = [f"{i}号艇" for i in range(1, 7)]
    p1_map: dict[str, float] = {}
    p2_map: dict[str, float] = {}
    p3_map: dict[str, float] = {}

    for _, row in prob_df.iterrows():
        b = str(row["艇番"]).strip()
        p1_map[b] = max(0.0, float(row["1着確率(%)"]) / 100.0)
        p2_map[b] = max(0.0, float(row["2着確率(%)"]) / 100.0)
        p3_map[b] = max(0.0, float(row["3着確率(%)"]) / 100.0)

    # --- 2連単（異なる2艇の順列: 30通り） ---
    exacta_rows = []
    raw_ex_scores = []
    for i, b1 in enumerate(boats):
        rem2 = sum(p2_map[boats[k]] for k in range(6) if k != i)
        for j, b2 in enumerate(boats):
            if i == j:
                continue
            p2_cond = (p2_map[b2] / rem2) if rem2 > 0 else (1.0 / 5.0)
            raw_score = p1_map[b1] * p2_cond
            raw_ex_scores.append(raw_score)
            exacta_rows.append(
                {
                    "買い目": f"{i + 1}-{j + 1}",
                    "構成": f"{i + 1}号艇→{j + 1}号艇",
                    "_raw": raw_score,
                }
            )

    ex_sum = sum(raw_ex_scores)
    for r in exacta_rows:
        prob_pct = (r["_raw"] / ex_sum * 100.0) if ex_sum > 0 else 0.0
        r["推定確率(%)"] = round(prob_pct, 1)

    exacta_df = (
        pd.DataFrame(exacta_rows)
        .sort_values(by="_raw", ascending=False)
        .head(top_n)
        .drop(columns=["_raw"])
        .reset_index(drop=True)
    )
    exacta_df.insert(0, "順位", range(1, len(exacta_df) + 1))

    # --- 3連単（異なる3艇の順列: 120通り） ---
    trifecta_rows = []
    raw_tri_scores = []
    for i, b1 in enumerate(boats):
        rem2 = sum(p2_map[boats[k]] for k in range(6) if k != i)
        for j, b2 in enumerate(boats):
            if i == j:
                continue
            p2_cond = (p2_map[b2] / rem2) if rem2 > 0 else (1.0 / 5.0)
            rem3 = sum(p3_map[boats[k]] for k in range(6) if k not in (i, j))
            for m, b3 in enumerate(boats):
                if m in (i, j):
                    continue
                p3_cond = (p3_map[b3] / rem3) if rem3 > 0 else (1.0 / 4.0)
                raw_score = p1_map[b1] * p2_cond * p3_cond
                raw_tri_scores.append(raw_score)
                trifecta_rows.append(
                    {
                        "買い目": f"{i + 1}-{j + 1}-{m + 1}",
                        "構成": f"{i + 1}→{j + 1}→{m + 1}",
                        "_raw": raw_score,
                    }
                )

    tri_sum = sum(raw_tri_scores)
    for r in trifecta_rows:
        prob_pct = (r["_raw"] / tri_sum * 100.0) if tri_sum > 0 else 0.0
        r["推定確率(%)"] = round(prob_pct, 1)

    trifecta_df = (
        pd.DataFrame(trifecta_rows)
        .sort_values(by="_raw", ascending=False)
        .head(top_n)
        .drop(columns=["_raw"])
        .reset_index(drop=True)
    )
    trifecta_df.insert(0, "順位", range(1, len(trifecta_df) + 1))

    return exacta_df, trifecta_df


def render_mobile_prob_table(df: pd.DataFrame) -> None:
    """iPhone縦画面でも横スクロールしにくいコンパクトな入賞確率表を描画する"""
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

    table_html = f"""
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
        <tbody>
          {"".join(html_rows)}
        </tbody>
      </table>
    </div>
    """
    st.markdown(table_html, unsafe_allow_html=True)


def render_combo_table(df: pd.DataFrame, combo_label: str) -> None:
    """iPhone縦画面でも横スクロールしにくい買い目候補表を描画する"""
    html_rows = []
    for _, r in df.iterrows():
        html_rows.append(
            f"<tr>"
            f"<td style='padding:6px 4px; text-align:center;'>{int(r['順位'])}</td>"
            f"<td style='padding:6px 4px; font-weight:700;'>{r['買い目']}</td>"
            f"<td style='padding:6px 4px; text-align:right; font-weight:600;'>{r['推定確率(%)']:.1f}%</td>"
            f"</tr>"
        )

    table_html = f"""
    <div style="width:100%; margin-bottom:0.6rem;">
      <table style="width:100%; border-collapse:collapse; font-size:14px; table-layout:fixed;">
        <thead>
          <tr style="border-bottom:2px solid #ccc; text-align:left;">
            <th style="width:18%; padding:6px 4px; text-align:center;">順</th>
            <th style="width:42%; padding:6px 4px;">{combo_label}</th>
            <th style="width:40%; padding:6px 4px; text-align:right;">推定確率</th>
          </tr>
        </thead>
        <tbody>
          {"".join(html_rows)}
        </tbody>
      </table>
    </div>
    """
    st.markdown(table_html, unsafe_allow_html=True)


# --- サイドバー：説明書・設定 ---
with st.sidebar:
    st.header("📘 使い方・説明書")
    st.markdown(
        """
        1. **開催場と日付を選択**：画面一番上で開催場（12場）を選び、対象日を指定します。
        2. **1R〜12Rを入力（またはCSV読込）**：選択式（`0〜6`）または直接入力（`123` / `1-2-3`）で入力するか、1R〜12R結果CSVをアップロードします。
        3. **過去データへ反映**：下の「⚠️ 過去データ更新を開く」から、同意チェック後に**足し算**（未反映レースのみ）または**上書き**を実行します。
        4. **CSV保存・ダウンロード**：日付付きCSV保存やブラウザダウンロードを行います。
        """
    )
    st.divider()
    prior_weight = st.slider(
        "事前重み（データが少ないときの補正）",
        min_value=0.0,
        max_value=30.0,
        value=5.0,
        step=1.0,
    )
    recent_weight = st.slider(
        "本日1R〜12Rの重み（0で過去データのみ）",
        min_value=0.0,
        max_value=5.0,
        value=1.5,
        step=0.5,
    )
    with st.expander("CSVフォーマット仕様を見る"):
        st.caption("1R〜12R結果CSV：`レース,1着,2着,3着`（0〜6の整数）")
        st.code("レース,1着,2着,3着\n1R,1,2,3\n2R,2,4,1", language="csv")
        st.caption("過去データCSV：`艇番,1着回数,2着回数,3着回数,出走回数`")
        st.code(
            "艇番,1着回数,2着回数,3着回数,出走回数\n1号艇,10,5,3,20",
            language="csv",
        )


# --- 一番上の開催場セレクトボックスと日付選択（縦並びでiPhoneでも押しやすい配置） ---
st.title("🚤 ボートレース 入賞確率予想アプリ")

selected_venue = st.selectbox(
    "開催場を選択",
    options=VENUES,
    index=0,
    key="top_venue_selectbox",
)
selected_date = st.date_input(
    "対象日",
    value=date.today(),
    key="top_date_input",
)

past_state_key = f"past_df_{selected_venue}"
race_state_key = f"race_df_{selected_venue}_{selected_date.isoformat()}"
applied_races_key = f"applied_races_{selected_venue}_{selected_date.isoformat()}"

if past_state_key not in st.session_state:
    loaded_past, past_path = load_or_create_venue_past_df(selected_venue)
    st.session_state[past_state_key] = loaded_past
else:
    _, past_path = load_or_create_venue_past_df(selected_venue)
    st.session_state[past_state_key] = normalize_past_df(st.session_state[past_state_key])

if race_state_key not in st.session_state:
    saved_race_path = RESULTS_DIR / f"{selected_venue}_{selected_date.isoformat()}.csv"
    if saved_race_path.exists():
        st.session_state[race_state_key] = normalize_race_df(
            read_csv_auto_encoding(saved_race_path)
        )
    else:
        st.session_state[race_state_key] = default_race_df()

if applied_races_key not in st.session_state:
    st.session_state[applied_races_key] = set()

past_df = st.session_state[past_state_key]
applied_races: set[int] = st.session_state[applied_races_key]
current_race_for_prob = normalize_race_df(st.session_state[race_state_key])
current_tally_for_prob = tally_race_df(current_race_for_prob)


# --- 予想確率の表示（
