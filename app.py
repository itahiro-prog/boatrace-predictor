from datetime import date
from io import BytesIO, StringIO
from pathlib import Path
import numpy as np
import pandas as pd
import streamlit as st

st.set_page_config(
    page_title="ボートレース 入賞確率予想アプリ",
    page_icon="🚤",
    layout="wide",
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


def compute_probabilities(past_df: pd.DataFrame, prior_weight: float = 5.0) -> pd.DataFrame:
    """
    過去データ（1着・2着・3着・出走回数）から入賞確率を計算する。
    prior_weight が大きいほど事前分布の重みが強くなる。
    """
    norm = normalize_past_df(past_df)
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
                "出走回数": int(runs),
                "1着確率(%)": round(p1 * 100, 1),
                "2着確率(%)": round(p2 * 100, 1),
                "3着確率(%)": round(p3 * 100, 1),
                "3連対目安(%)": round(p_top3 * 100, 1),
            }
        )

    return pd.DataFrame(rows)


# --- サイドバー：説明書・設定 ---
with st.sidebar:
    st.header("📘 使い方・説明書")
    st.markdown(
        """
        1. **開催場と日付を選択**：画面一番上で開催場（12場）を選び、対象日を指定します。
        2. **1R〜12Rを入力（またはCSV読込）**：着順（`1`〜`6`、`0`は未入力）を入力するか、1R〜12R結果CSVをアップロードします。
        3. **過去データへ反映**：
           - **過去データに足し算**：既存の `venues/{開催場}.csv` に今回の集計を加算します。
           - **過去データを上書き**：`venues/{開催場}.csv` を今回の集計で上書きします。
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
    with st.expander("CSVフォーマット仕様を見る"):
        st.caption("1R〜12R結果CSV：`レース,1着,2着,3着`（0〜6の整数）")
        st.code("レース,1着,2着,3着\n1R,1,2,3\n2R,2,4,1", language="csv")
        st.caption("過去データCSV：`艇番,1着回数,2着回数,3着回数,出走回数`")
        st.code(
            "艇番,1着回数,2着回数,3着回数,出走回数\n1号艇,10,5,3,20",
            language="csv",
        )


# --- 一番上の開催場セレクトボックスと日付選択 ---
st.title("🚤 ボートレース 入賞確率予想アプリ")

top_col1, top_col2 = st.columns([2, 1])
with top_col1:
    selected_venue = st.selectbox(
        "開催場を選択",
        options=VENUES,
        index=0,
        key="top_venue_selectbox",
    )
with top_col2:
    selected_date = st.date_input(
        "対象日",
        value=date.today(),
        key="top_date_input",
    )

past_state_key = f"past_df_{selected_venue}"
race_state_key = f"race_df_{selected_venue}_{selected_date.isoformat()}"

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

past_df = st.session_state[past_state_key]


# --- 予想確率の表示 ---
# --- 予想確率の表示（iPhone縦画面でも見やすいレイアウト） ---
st.subheader(f"📊 {selected_venue} 入賞確率予想")
prob_df = compute_probabilities(past_df, prior_weight=prior_weight)

# 短い列名にして横幅を節約
compact_prob_df = prob_df.rename(
    columns={
        "艇番": "艇",
        "出走回数": "走",
        "1着確率(%)": "1着%",
        "2着確率(%)": "2着%",
        "3着確率(%)": "3着%",
        "3連対目安(%)": "3連対%",
    }
)[["艇", "走", "1着%", "2着%", "3着%", "3連対%"]]

st.dataframe(
    compact_prob_df,
    use_container_width=True,
    hide_index=True,
)

chart_df = prob_df.set_index("艇番")[["1着確率(%)", "2着確率(%)", "3着確率(%)"]]
st.bar_chart(chart_df, height=260)

st.divider()


# --- CSVアップロードエリア ---
st.subheader("📤 CSVアップロード")
up_col1, up_col2 = st.columns(2)

with up_col1:
    uploaded_race_csv = st.file_uploader(
        "1R〜12R結果CSVをアップロード（レース,1着,2着,3着）",
        type=["csv"],
        key=f"upload_race_{selected_venue}_{selected_date.isoformat()}",
    )
    if uploaded_race_csv is not None:
        parsed_race = normalize_race_df(read_csv_auto_encoding(uploaded_race_csv))
        st.session_state[race_state_key] = parsed_race
        st.success("1R〜12R結果CSVを読み込みました。")

with up_col2:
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
        st.success(f"{selected_venue} の過去データCSVを読み込み、保存しました。")


st.divider()


# --- 1R〜12R 入力・重複チェック・自動集計 ---
st.subheader(f"📝 {selected_venue}（{selected_date.isoformat()}）1R〜12R 結果入力")
st.caption("1着・2着・3着に 1〜6 の整数を入力してください（0 は未入力・対象外）。")

edited_race_df = st.data_editor(
    st.session_state[race_state_key],
    use_container_width=True,
    hide_index=True,
    num_rows="fixed",
    column_config={
        "レース": st.column_config.TextColumn("レース", disabled=True),
        "1着": st.column_config.NumberColumn("1着", min_value=0, max_value=6, step=1),
        "2着": st.column_config.NumberColumn("2着", min_value=0, max_value=6, step=1),
        "3着": st.column_config.NumberColumn("3着", min_value=0, max_value=6, step=1),
    },
    key=f"race_editor_{selected_venue}_{selected_date.isoformat()}",
)
normalized_race_df = normalize_race_df(edited_race_df)
st.session_state[race_state_key] = normalized_race_df

dup_races = find_duplicate_races(normalized_race_df)
if dup_races:
    st.warning(
        f"⚠️ 同一レース内で1着・2着・3着の艇番が重複しています: {', '.join(dup_races)}"
    )

tally_df = tally_race_df(normalized_race_df)
with st.expander("本日の1R〜12R 自動集計プレビューを見る", expanded=False):
    st.dataframe(tally_df, use_container_width=True, hide_index=True)


# --- アクションボタン（日付付きCSV保存・クリア） ---
act_col1, act_col2 = st.columns(2)

with act_col1:
    if st.button("💾 日付付きCSV保存", use_container_width=True):
        saved_file = save_race_df(normalized_race_df, selected_venue, selected_date)
        st.success(f"保存しました: `{saved_file}`")

with act_col2:
    if st.button("🔄 1R〜12R入力をクリア", use_container_width=True):
        st.session_state[race_state_key] = default_race_df()
        st.rerun()


# --- 誤タップ防止：過去データの「足し算」「上書き」（初期状態は折りたたみ） ---
with st.expander("⚠️ 過去データ更新を開く（足し算・上書き／誤操作防止のため通常は閉じています）", expanded=False):
    st.caption(
        f"対象ファイル: `{past_path}`（1着・2着・3着に重複艇番がある場合は実行されません）"
    )
    confirm_past_action = st.checkbox(
        f"{selected_venue} の過去データを更新することに同意する",
        value=False,
        key=f"confirm_past_action_{selected_venue}",
    )

    upd_col1, upd_col2 = st.columns(2)

    with upd_col1:
        if st.button(
            "➕ 過去データに足し算",
            type="primary",
            use_container_width=True,
            disabled=not confirm_past_action,
        ):
            if dup_races:
                st.error(
                    f"重複艇番があるため加算を中止しました: {', '.join(dup_races)}"
                )
            else:
                updated_past = past_df.copy()
                for col in ["1着回数", "2着回数", "3着回数", "出走回数"]:
                    updated_past[col] = (
                        pd.to_numeric(updated_past[col], errors="coerce").fillna(0).astype(int)
                        + pd.to_numeric(tally_df[col], errors="coerce").fillna(0).astype(int)
                    )
                st.session_state[past_state_key] = updated_past
                save_past_df(updated_past, past_path)
                st.success(f"{selected_venue} の過去データ（`{past_path}`）に集計を加算しました。")
                st.rerun()

    with upd_col2:
        if st.button(
            "📝 過去データを上書き",
            use_container_width=True,
            disabled=not confirm_past_action,
        ):
            if dup_races:
                st.error(
                    f"重複艇番があるため上書きを中止しました: {', '.join(dup_races)}"
                )
            else:
                overwritten_past = normalize_past_df(tally_df)
                st.session_state[past_state_key] = overwritten_past
                save_past_df(overwritten_past, past_path)
                st.success(f"{selected_venue} の過去データ（`{past_path}`）を今回の集計で上書きしました。")
                st.rerun()
            
st.divider()


# --- CSVダウンロードエリア ---
st.subheader("📥 CSVダウンロード")
dl_col1, dl_col2 = st.columns(2)

with dl_col1:
    st.download_button(
        label="⬇️ 1R〜12R結果CSVをダウンロード",
        data=df_to_csv_bytes(normalized_race_df),
        file_name=f"{selected_venue}_{selected_date.isoformat()}.csv",
        mime="text/csv",
        use_container_width=True,    )
    
