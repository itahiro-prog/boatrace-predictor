from datetime import date
from pathlib import Path
import pandas as pd
import streamlit as st

st.set_page_config(page_title="ボートレース 艇番別入賞確率予想アプリ", layout="wide")
st.title("ボートレース 艇番別入賞確率予想アプリ")

page = st.sidebar.radio(
    "表示するページを選択",
    ["入賞確率予想アプリ", "使い方・説明書"],
)

if page == "使い方・説明書":
    st.header("アプリの使い方・説明書")

    st.markdown("### 1. アプリの概要")
    st.markdown(
        "開催場ごとの過去成績データ（CSV）と、当日のレース結果（1R〜12Rの1着・2着・3着）を組み合わせて、"
        "1〜6号艇の **予想1着確率・2着確率・3着確率・3連対率** を計算し、表と棒グラフで可視化するアプリです。"
    )

    st.divider()
    st.markdown("### 2. フォルダとCSVファイルの構成")
    st.code(
        "python/\n"
        "├── app.py                  # アプリ本体\n"
        "├── venues/                 # 開催場ごとの過去データCSVを置くフォルダ\n"
        "│   ├── 住之江.csv\n"
        "│   ├── 大村.csv\n"
        "│   └── ...\n"
        "└── results/                # 日付・開催場ごとの入力結果CSVの保存先（自動作成）\n"
        "    └── 住之江_2026-12-05.csv",
        language="text",
    )
    st.markdown("- **`venues/{開催場名}.csv` に必要な列名**：`艇番`, `1着回数`, `2着回数`, `3着回数`, `出走回数`")

    st.divider()
    st.markdown("### 3. 画面ごとの使い方")
    st.markdown("#### ① 開催場選択と過去データ（CSV集計）")
    st.markdown(
        "1. **開催場を選択してください** から対象の場を選びます。\n"
        "2. `venues/{開催場名}.csv` があれば読み込み、なければサンプルデータを表示します。\n"
        "3. 過去データをもとに、**過去1着率(%)・過去2着率(%)・過去3着率(%)・過去3連対率(%)** が自動計算されます。"
    )

    st.markdown("#### ② 対象日の選択と1R〜12Rの着順入力・過去データ加算")
    st.markdown(
        "1. **保存・読み込み対象の日付** で日付を選びます（初期値は今日の日付）。\n"
        "2. **レースごとの着順を入力（1R〜12R）** の表で、終了したレースの **1着・2着・3着** に艇番（`1`〜`6`）を入力します（未実施は `0` のまま）。\n"
        "3. 同じレース内で艇番が重複している場合は警告メッセージが表示されます。\n"
        "4. **CSV保存ボタン** を押すと `results/{開催場名}_{YYYY-MM-DD}.csv` として保存され、次回その日付を選んだときに自動読み込みされます。\n"
        "5. **当日結果を過去データに足し算** ボタンを押すと、選択中の開催場CSV（`venues/{開催場名}.csv`）に当日の成績が加算されます。"
    )

    st.markdown("#### ③ 本日の入賞確率予想とグラフ表示")
    st.markdown(
        "1. **当日データの反映度** スライダー（`0%`〜`100%`）で、過去データと当日データの重視バランスを調整します（`0%`：過去のみ / `30%`：初期値 / `100%`：当日のみ）。\n"
        "2. 1〜6号艇ごとの予想確率が表に表示され、下部に **予想1着確率（%）** と **予想3連対率（%）** の棒グラフが並びます。"
    )

    st.divider()
    st.markdown("### 4. 困ったときのチェックポイント")
    st.markdown(
        "- **画面が更新されないとき**：ブラウザ上で **R** キーを押すと最新のコードが再読み込みされます。\n"
        "- **CSVが読み込めないとき**：列名（`艇番`, `1着回数`, `2着回数`, `3着回数`, `出走回数`）に余分なスペースや文字違いがないか確認してください。"
    )

    st.stop()


# --- ここから「入賞確率予想アプリ」 ---
VENUES_DIR = Path("venues")
RESULTS_DIR = Path("results")
VENUES_DIR.mkdir(exist_ok=True)
RESULTS_DIR.mkdir(exist_ok=True)

DEFAULT_VENUES = ["住之江", "大村", "平和島", "戸田", "常滑", "芦屋"]


def load_csv_safe(path: Path) -> pd.DataFrame:
    for enc in ("utf-8-sig", "utf-8", "cp932"):
        try:
            return pd.read_csv(path, encoding=enc)
        except Exception:
            continue
    return pd.read_csv(path)


def default_past_df() -> pd.DataFrame:
    return pd.DataFrame({
        "艇番": [f"{i}号艇" for i in range(1, 7)],
        "1着回数": [120, 85, 70, 55, 40, 25],
        "2着回数": [95, 90, 80, 70, 60, 45],
        "3着回数": [80, 85, 85, 75, 70, 60],
        "出走回数": [400, 400, 400, 400, 400, 400],
    })


def normalize_past_df(df: pd.DataFrame) -> pd.DataFrame:
    base = default_past_df()
    for col in ("1着回数", "2着回数", "3着回数", "出走回数"):
        if col in df.columns:
            vals = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int).values[:6]
            base[col] = vals
    base["出走回数"] = base["出走回数"].clip(lower=1)
    return base


def default_race_df() -> pd.DataFrame:
    return pd.DataFrame({
        "レース": [f"{r}R" for r in range(1, 13)],
        "1着": [0] * 12,
        "2着": [0] * 12,
        "3着": [0] * 12,
    })


def normalize_race_df(df: pd.DataFrame) -> pd.DataFrame:
    base = default_race_df()
    for col in ("1着", "2着", "3着"):
        if col in df.columns:
            base[col] = (
                pd.to_numeric(df[col], errors="coerce")
                .fillna(0)
                .astype(int)
                .clip(0, 6)
                .values[:12]
            )
    return base


# 1. 開催場選択と過去データ読み込み
csv_venues = sorted(p.stem for p in VENUES_DIR.glob("*.csv"))
venue_options = sorted(set(DEFAULT_VENUES + csv_venues))

st.subheader("1. 開催場を選択してください")
selected_venue = st.selectbox("開催場", venue_options, key="selected_venue_box")

past_csv_path = VENUES_DIR / f"{selected_venue}.csv"
if past_csv_path.exists():
    try:
        past_df = normalize_past_df(load_csv_safe(past_csv_path))
        st.caption(f"過去データ: `{past_csv_path}` を読み込みました。")
    except Exception:
        past_df = default_past_df()
        st.warning(f"`{past_csv_path}` の読み込みに失敗したため、サンプルデータを表示しています。")
else:
    past_df = default_past_df()
    st.caption(f"`{past_csv_path}` が見つからないため、サンプルデータを表示しています。")

calc_df = past_df.copy()
calc_df["過去1着率(%)"] = (calc_df["1着回数"] / calc_df["出走回数"] * 100).round(1)
calc_df["過去2着率(%)"] = (calc_df["2着回数"] / calc_df["出走回数"] * 100).round(1)
calc_df["過去3着率(%)"] = (calc_df["3着回数"] / calc_df["出走回数"] * 100).round(1)
calc_df["過去3連対率(%)"] = (
    (calc_df["1着回数"] + calc_df["2着回数"] + calc_df["3着回数"]) / calc_df["出走回数"] * 100
).round(1)

st.dataframe(calc_df, use_container_width=True, hide_index=True)

st.divider()

# 2. 日付選択・1R〜12R着順入力・CSV保存・過去データ加算
st.subheader("2. レースごとの着順を入力（1R〜12R）")

target_date = st.date_input("保存・読み込み対象の日付", value=date.today(), key="target_date_input")
date_str = target_date.strftime("%Y-%m-%d")
session_key = f"{selected_venue}_{date_str}"
saved_path = RESULTS_DIR / f"{selected_venue}_{date_str}.csv"

if "venue_race_inputs" not in st.session_state:
    st.session_state["venue_race_inputs"] = {}

if "added_to_past_keys" not in st.session_state:
    st.session_state["added_to_past_keys"] = set()

if session_key not in st.session_state["venue_race_inputs"]:
    if saved_path.exists():
        try:
            st.session_state["venue_race_inputs"][session_key] = normalize_race_df(
                load_csv_safe(saved_path)
            )
        except Exception:
            st.session_state["venue_race_inputs"][session_key] = default_race_df()
    else:
        st.session_state["venue_race_inputs"][session_key] = default_race_df()

st.caption(
    "終わったレースの1着・2着・3着の艇番（1〜6）を入力してください。"
    "未実施のレースは 0 のままでOKです。開催場や日付を切り替えても入力内容が保持されます。"
)

current_race_df = st.session_state["venue_race_inputs"][session_key]

edited_races = st.data_editor(
    current_race_df,
    key=f"race_editor_{session_key}",
    hide_index=True,
    use_container_width=True,
    disabled=["レース"],
    column_config={
        "1着": st.column_config.NumberColumn("1着", min_value=0, max_value=6, step=1),
        "2着": st.column_config.NumberColumn("2着", min_value=0, max_value=6, step=1),
        "3着": st.column_config.NumberColumn("3着", min_value=0, max_value=6, step=1),
    },
)

st.session_state["venue_race_inputs"][session_key] = normalize_race_df(edited_races)
active_races_df = st.session_state["venue_race_inputs"][session_key]

# 重複チェック（0は除外）
dup_races = []
for _, r_row in active_races_df.iterrows():
    picked = [
        int(v)
        for v in (r_row["1着"], r_row["2着"], r_row["3着"])
        if int(v) != 0
    ]
    if len(picked) != len(set(picked)):
        dup_races.append(r_row["レース"])

if dup_races:
    st.warning(
        f"同じレースで艇番が重複しています: {', '.join(dup_races)}"
        "（1着・2着・3着に同じ艇番が入っていないか確認してください）"
    )

# 当日の自動集計
today_rows = []
for boat_num in range(1, 7):
    c1 = int((active_races_df["1着"] == boat_num).sum())
    c2 = int((active_races_df["2着"] == boat_num).sum())
    c3 = int((active_races_df["3着"] == boat_num).sum())
    # 1〜3着のいずれかに入ったレース数を当日出走数として集計
    runs = int(
        (
            (active_races_df["1着"] == boat_num)
            | (active_races_df["2着"] == boat_num)
            | (active_races_df["3着"] == boat_num)
        ).sum()
    )
    today_rows.append({
        "艇番": f"{boat_num}号艇",
        "当日1着": c1,
        "当日2着": c2,
        "当日3着": c3,
        "当日入着数": runs,
    })

edited_today = pd.DataFrame(today_rows)

st.caption("▼ 当日の自動集計結果")
st.dataframe(edited_today, use_container_width=True, hide_index=True)

# ボタン群：CSV保存 / 0に戻す / 過去データへ足し算
col_save, col_reset, col_add = st.columns([1, 1, 1])

with col_save:
    if st.button(
        f"「{selected_venue}_{date_str}.csv」として保存",
        use_container_width=True,
        key=f"save_btn_{session_key}",
    ):
        active_races_df.to_csv(saved_path, index=False, encoding="utf-8-sig")
        st.success(f"`{saved_path}` に保存しました。")

with col_reset:
    if st.button(
        f"「{selected_venue}（{date_str}）」の1R〜12R入力を0に戻す",
        use_container_width=True,
        key=f"reset_btn_{session_key}",
    ):
        st.session_state["venue_race_inputs"][session_key] = default_race_df()
        st.rerun()

already_added = session_key in st.session_state["added_to_past_keys"]

with col_add:
    add_label = (
        f"「{selected_venue}」の過去データに足し算（反映済み）"
        if already_added
        else f"「{selected_venue}」の過去データに足し算"
    )
    if st.button(add_label, use_container_width=True, key=f"add_past_btn_{session_key}"):
        if dup_races:
            st.error("重複しているレースがあるため足し算できません。先に入力を修正してください。")
        else:
            updated_past = past_df.copy()
            # 入力済みのレース数（1〜3着のいずれかに0以外がある行）を1レース分として加算
            completed_races = int(
                (
                    (active_races_df["1着"] != 0)
                    | (active_races_df["2着"] != 0)
                    | (active_races_df["3着"] != 0)
                ).sum()
            )
            for idx in range(6):
                t_row = edited_today.iloc[idx]
                updated_past.loc[idx, "1着回数"] = int(updated_past.loc[idx, "1着回数"]) + int(t_row["当日1着"])
                updated_past.loc[idx, "2着回数"] = int(updated_past.loc[idx, "2着回数"]) + int(t_row["当日2着"])
                updated_past.loc[idx, "3着回数"] = int(updated_past.loc[idx, "3着回数"]) + int(t_row["当日3着"])
                updated_past.loc[idx, "出走回数"] = int(updated_past.loc[idx, "出走回数"]) + completed_races

            updated_past.to_csv(past_csv_path, index=False, encoding="utf-8-sig")
            st.session_state["added_to_past_keys"].add(session_key)
            st.success(f"`{past_csv_path}` に当日の結果を加算して保存しました！")
            st.rerun()

if already_added:
    st.info(f"`{selected_venue}`（{date_str}）のデータは過去データへ反映済みです。")
# --- ダウンロードボタン群（1R〜12R結果CSV / 過去データCSV） ---
current_past_for_dl = (
    updated_past if "updated_past" in locals() else past_df
)

race_csv_bytes = active_races_df.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")
past_csv_bytes = current_past_for_dl.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")

st.caption("▼ ブラウザからCSVをダウンロード（iPhone・別PC・クラウド利用時のバックアップ用）")
col_dl_race, col_dl_past = st.columns(2)

with col_dl_race:
    st.download_button(
        label=f"1R〜12R結果CSVをダウンロード（{selected_venue}_{date_str}.csv）",
        data=race_csv_bytes,
        file_name=f"{selected_venue}_{date_str}.csv",
        mime="text/csv",
        use_container_width=True,
        key=f"dl_race_btn_{session_key}",
    )

with col_dl_past:
    st.download_button(
        label=f"過去データCSVをダウンロード（{selected_venue}_過去データ.csv）",
        data=past_csv_bytes,
        file_name=f"{selected_venue}_過去データ.csv",
        mime="text/csv",
        use_container_width=True,
        key=f"dl_past_btn_{selected_venue}_{date_str}",
    )
st.divider()
# --- CSVアップロード機能（過去データCSV / 1R〜12R結果CSV） ---
st.caption("▼ 手元のCSVファイルを画面から読み込む")
col_up_past, col_up_race = st.columns(2)

with col_up_past:
    uploaded_past = st.file_uploader(
        "過去データCSVをアップロード",
        type=["csv"],
        key=f"up_past_{selected_venue}",
    )
    if uploaded_past is not None:
        past_up_key = f"past_{selected_venue}_{uploaded_past.file_id}"
        if st.session_state.get("last_uploaded_past_key") != past_up_key:
            try:
                loaded_past_up = normalize_past_df(pd.read_csv(uploaded_past))
                loaded_past_up.to_csv(past_csv_path, index=False, encoding="utf-8-sig")
                st.session_state["last_uploaded_past_key"] = past_up_key
                st.success(f"過去データCSVを読み込み、`{past_csv_path}` に反映しました。")
                st.rerun()
            except Exception as e:
                st.error(f"過去データCSVの読み込みに失敗しました: {e}")

with col_up_race:
    uploaded_race = st.file_uploader(
        "1R〜12R結果CSVをアップロード",
        type=["csv"],
        key=f"up_race_{session_key}",
    )
    if uploaded_race is not None:
        race_up_key = f"race_{session_key}_{uploaded_race.file_id}"
        if st.session_state.get("last_uploaded_race_key") != race_up_key:
            try:
                loaded_race_up = normalize_race_df(pd.read_csv(uploaded_race))
                st.session_state["venue_race_inputs"][session_key] = loaded_race_up
                loaded_race_up.to_csv(saved_path, index=False, encoding="utf-8-sig")
                st.session_state["last_uploaded_race_key"] = race_up_key
                st.success(f"1R〜12R結果CSVを読み込み、`{session_key}` に反映しました。")
                st.rerun()
            except Exception as e:
                st.error(f"1R〜12R結果CSVの読み込みに失敗しました: {e}")

# 3. 本日の入賞確率予想とグラフ表示
st.subheader("3. 本日の入賞確率予想とグラフ表示")

today_weight = st.slider(
    "当日データの反映度（0% = 過去データのみ / 100% = 当日データのみ）",
    min_value=0,
    max_value=100,
    value=30,
    step=5,
    key="today_weight_slider",
)

w_today = today_weight / 100.0
w_past = 1.0 - w_today
today_races = int(edited_today["当日1着"].sum())

pred_rows = []
for idx, row in calc_df.iterrows():
    boat = row["艇番"]
    t_row = edited_today.iloc[idx]

    p1_past = row["1着回数"] / row["出走回数"] * 100
    p2_past = row["2着回数"] / row["出走回数"] * 100
    p3_past = row["3着回数"] / row["出走回数"] * 100

    if today_races > 0:
        p1_today = t_row["当日1着"] / today_races * 100
        p2_today = t_row["当日2着"] / today_races * 100
        p3_today = t_row["当日3着"] / today_races * 100
    else:
        p1_today, p2_today, p3_today = p1_past, p2_past, p3_past

    pred1 = round(p1_past * w_past + p1_today * w_today, 1)
    pred2 = round(p2_past * w_past + p2_today * w_today, 1)
    pred3 = round(p3_past * w_past + p3_today * w_today, 1)
    pred_top3 = round(pred1 + pred2 + pred3, 1)

    pred_rows.append({
        "艇番": boat,
        "予想1着確率(%)": pred1,
        "予想2着確率(%)": pred2,
        "予想3着確率(%)": pred3,
        "予想3連対率(%)": pred_top3,
    })

pred_df = pd.DataFrame(pred_rows)
st.dataframe(pred_df, use_container_width=True, hide_index=True)

chart_df = pred_df.set_index("艇番")[["予想1着確率(%)", "予想3連対率(%)"]]

col_g1, col_g2 = st.columns(2)
with col_g1:
    st.caption("▼ 予想1着確率（%）")
    st.bar_chart(chart_df[["予想1着確率(%)"]])

with col_g2:
    st.caption("▼ 予想3連対率（%）")
    st.bar_chart(chart_df[["予想3連対率(%)"]])
