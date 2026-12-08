# ==================== [1/3 START] ====================
import base64
import os
from io import StringIO
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote

import pandas as pd
import requests
import streamlit as st

st.set_page_config(
    page_title="ボートレース 3連単予想＆過去データ管理",
    layout="wide",
)

PAST_DATA_DIR = Path("venues")
PAST_DATA_DIR.mkdir(exist_ok=True)

VENUES: List[str] = [
    "桐生", "戸田", "江戸川", "平和島", "多摩川", "浜名湖",
    "蒲郡", "常滑", "津", "三国", "びわこ", "住之江",
    "尼崎", "鳴門", "丸亀", "児島", "宮島", "徳山",
    "下関", "若松", "芦屋", "福岡", "唐津", "大村",
]

QUICK_VENUES: List[str] = ["常滑", "多摩川", "蒲郡", "住之江", "浜名湖", "尼崎"]

COLUMNS: List[str] = [
    "r1", "r2", "r3", "r4", "r5", "r6",
    "r7", "r8", "r9", "r10", "r11", "r12",
]

RANK_SCORE_MAP: Dict[str, float] = {
    "A1": 4.0,
    "A2": 2.0,
    "B1": 0.5,
    "B2": -1.0,
}


def _get_secret(key: str, default: str = "") -> str:
    try:
        if key in st.secrets:
            val = st.secrets[key]
            return str(val).strip() if val is not None else default
    except Exception:
        pass
    return os.environ.get(key, default).strip()


def get_github_config() -> Tuple[str, str, str]:
    token = _get_secret("GITHUB_TOKEN", "")
    repo = _get_secret("GITHUB_REPO", "itahiro-prog/boatrace-predictor")
    branch = _get_secret("GITHUB_BRANCH", "main")
    return token, repo, branch


def sync_csv_to_github(venue: str, df: pd.DataFrame) -> Tuple[bool, str]:
    token, repo, branch = get_github_config()
    if not token:
        return False, "GITHUB_TOKEN が未設定のためローカル保存のみ実行しました。"
    if not repo or "/" not in repo:
        return False, f"GITHUB_REPO が不正です: {repo}"

    rel_path = f"venues/{venue}.csv"
    encoded_path = quote(rel_path, safe="/")
    api_url = f"https://api.github.com/repos/{repo}/contents/{encoded_path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    sha: Optional[str] = None
    try:
        get_resp = requests.get(
            api_url,
            headers=headers,
            params={"ref": branch},
            timeout=15,
        )
        if get_resp.status_code == 200:
            sha = get_resp.json().get("sha")
        elif get_resp.status_code != 404:
            return False, f"GitHub 既存ファイル確認エラー ({get_resp.status_code}): {get_resp.text}"
    except Exception as e:
        return False, f"GitHub 通信エラー (GET): {e}"

    csv_buf = StringIO()
    df.to_csv(csv_buf, index=False, encoding="utf-8-sig")
    content_b64 = base64.b64encode(csv_buf.getvalue().encode("utf-8")).decode("ascii")

    payload: Dict[str, object] = {
        "message": f"Update {rel_path}",
        "content": content_b64,
        "branch": branch,
    }
    if sha:
        payload["sha"] = sha

    try:
        put_resp = requests.put(api_url, headers=headers, json=payload, timeout=20)
        if put_resp.status_code in (200, 201):
            return True, f"GitHub の {rel_path}（{branch}）へ自動保存しました。"
        return False, f"GitHub 保存失敗 ({put_resp.status_code}): {put_resp.text}"
    except Exception as e:
        return False, f"GitHub 通信エラー (PUT): {e}"


def empty_past_df() -> pd.DataFrame:
    return pd.DataFrame(columns=["date", "race_no", "sanrentan", "raw_input"])


def past_csv_path(venue: str) -> Path:
    return PAST_DATA_DIR / f"{venue}.csv"


def load_past_df(venue: str) -> pd.DataFrame:
    path = past_csv_path(venue)
    if path.exists():
        try:
            df = pd.read_csv(path, dtype=str).fillna("")
            for col in ["date", "race_no", "sanrentan", "raw_input"]:
                if col not in df.columns:
                    df[col] = ""
            return df[["date", "race_no", "sanrentan", "raw_input"]]
        except Exception:
            pass
    return empty_past_df()


def save_past_df(venue: str, df: pd.DataFrame) -> Tuple[bool, str]:
    path = past_csv_path(venue)
    path.parent.mkdir(parents=True, exist_ok=True)
    clean_df = df.copy()
    for col in ["date", "race_no", "sanrentan", "raw_input"]:
        if col not in clean_df.columns:
            clean_df[col] = ""
    clean_df = clean_df[["date", "race_no", "sanrentan", "raw_input"]].fillna("")
    clean_df.to_csv(path, index=False, encoding="utf-8-sig")
    return sync_csv_to_github(venue, clean_df)
# ==================== [1/3 END] ====================

# ==================== [2/3 START] ====================
def normalize_sanrentan(val: str) -> str:
    digits = [ch for ch in str(val).strip() if ch in "123456"]
    if len(digits) == 3 and len(set(digits)) == 3:
        return f"{digits[0]}-{digits[1]}-{digits[2]}"
    cleaned = str(val).strip().replace("＝", "=").replace("－", "-")
    parts = [p.strip() for p in cleaned.split("-") if p.strip() in {"1", "2", "3", "4", "5", "6"}]
    if len(parts) == 3 and len(set(parts)) == 3:
        return "-".join(parts)
    return ""


def parse_bulk_ranks(text: str) -> List[List[str]]:
    parsed_races: List[List[str]] = []
    valid_ranks = set(RANK_SCORE_MAP.keys())
    for line in str(text).splitlines():
        line = line.strip()
        if not line:
            continue
        tokens = [
            tok.strip().upper()
            for tok in line.replace(",", " ").replace("/", " ").replace("-", " ").split()
            if tok.strip()
        ]
        row_ranks = [t if t in valid_ranks else "" for t in tokens[:6]]
        while len(row_ranks) < 6:
            row_ranks.append("")
        parsed_races.append(row_ranks)
    return parsed_races


def get_race_rank_map(
    parsed_race_ranks: List[List[str]],
    race_idx: int = 0,
) -> Dict[str, str]:
    rank_map: Dict[str, str] = {str(i): "" for i in range(1, 7)}
    if 0 <= race_idx < len(parsed_race_ranks):
        row = parsed_race_ranks[race_idx]
        for boat_idx in range(min(6, len(row))):
            r = row[boat_idx].strip().upper()
            if r in RANK_SCORE_MAP:
                rank_map[str(boat_idx + 1)] = r
    return rank_map


def compute_stats(df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, int]]:
    first_cnt = {str(i): 0 for i in range(1, 7)}
    second_cnt = {str(i): 0 for i in range(1, 7)}
    third_cnt = {str(i): 0 for i in range(1, 7)}
    combo_cnt: Dict[str, int] = {}
    valid_races = 0

    for _, row in df.iterrows():
        combo = normalize_sanrentan(row.get("sanrentan", ""))
        if not combo:
            continue
        b1, b2, b3 = combo.split("-")
        first_cnt[b1] += 1
        second_cnt[b2] += 1
        third_cnt[b3] += 1
        combo_cnt[combo] = combo_cnt.get(combo, 0) + 1
        valid_races += 1

    rows = []
    for boat in range(1, 7):
        k = str(boat)
        c1, c2, c3 = first_cnt[k], second_cnt[k], third_cnt[k]
        total3 = c1 + c2 + c3
        rate1 = (c1 / valid_races * 100.0) if valid_races else 0.0
        rate3 = (total3 / valid_races * 100.0) if valid_races else 0.0
        rows.append({
            "艇番": f"{boat}号艇",
            "1着": c1,
            "2着": c2,
            "3着": c3,
            "3連対数": total3,
            "1着率(%)": round(rate1, 1),
            "3連率(%)": round(rate3, 1),
        })

    return pd.DataFrame(rows), combo_cnt


def predict_sanrentan(
    stats_df: pd.DataFrame,
    combo_cnt: Dict[str, int],
    race_inputs: List[str],
    parsed_race_ranks: Optional[List[List[str]]] = None,
    target_race_idx: int = 0,
    w_first: float = 3.5,
    w_second: float = 2.0,
    w_third: float = 1.0,
    w_combo: float = 2.5,
    w_rank: float = 1.0,
) -> Tuple[List[Dict[str, object]], List[Dict[str, object]]]:
    score_map: Dict[str, float] = {}
    rate3_map: Dict[str, float] = {}

    for _, r in stats_df.iterrows():
        boat_num = int(str(r["艇番"]).replace("号艇", ""))
        base = (
            float(r["1着"]) * w_first
            + float(r["2着"]) * w_second
            + float(r["3着"]) * w_third
            + 1.0
        )
        score_map[str(boat_num)] = base
        rate3_map[str(boat_num)] = float(r.get("3連率(%)", 0.0))

    for raw in race_inputs:
        c = normalize_sanrentan(raw)
        if c:
            b1, b2, b3 = c.split("-")
            score_map[b1] = score_map.get(b1, 1.0) + 1.5
            score_map[b2] = score_map.get(b2, 1.0) + 1.0
            score_map[b3] = score_map.get(b3, 1.0) + 0.5

    race_ranks = get_race_rank_map(parsed_race_ranks or [], target_race_idx)
    for boat_str, rank_code in race_ranks.items():
        if rank_code in RANK_SCORE_MAP:
            score_map[boat_str] = max(
                0.2,
                score_map.get(boat_str, 1.0) + RANK_SCORE_MAP[rank_code] * w_rank,
            )

    ranked_boats = sorted(score_map.items(), key=lambda x: x[1], reverse=True)
    top_boats = [b for b, _ in ranked_boats[:6]]
    total_boat_score = sum(v for _, v in ranked_boats) or 1.0

    candidates = []
    for b1 in top_boats:
        for b2 in top_boats:
            if b2 == b1:
                continue
            for b3 in top_boats:
                if b3 in (b1, b2):
                    continue
                combo = f"{b1}-{b2}-{b3}"
                past_hits = combo_cnt.get(combo, 0)
                prob_score = (
                    (score_map[b1] / total_boat_score)
                    * (score_map[b2] / total_boat_score)
                    * (score_map[b3] / total_boat_score)
                    * 1000.0
                )
                fav_score = round(prob_score + past_hits * w_combo, 2)

                ranks_3 = [
                    race_ranks.get(b1, ""),
                    race_ranks.get(b2, ""),
                    race_ranks.get(b3, ""),
                ]
                b_cnt = sum(1 for rk in ranks_3 if rk in ("B1", "B2"))
                hole_bonus = max(0.0, 5.0 - past_hits * 1.5) + b_cnt * 1.2
                hole_score = round(prob_score * 0.55 + hole_bonus, 2)

                avg_rate3 = round(
                    (
                        rate3_map.get(b1, 0.0)
                        + rate3_map.get(b2, 0.0)
                        + rate3_map.get(b3, 0.0)
                    )
                    / 3.0,
                    1,
                )
                rank_label = "-".join([rk if rk else "?" for rk in ranks_3])

                candidates.append({
                    "3連単": combo,
                    "ランク": rank_label,
                    "本命スコア": fav_score,
                    "穴スコア": hole_score,
                    "過去出現": past_hits,
                    "平均3連率(%)": avg_rate3,
                })

    fav_sorted = sorted(candidates, key=lambda x: x["本命スコア"], reverse=True)
    favorites = [
        {
            "順位": i + 1,
            "3連単": item["3連単"],
            "ランク": item["ランク"],
            "スコア": item["本命スコア"],
            "過去出現": item["過去出現"],
            "平均3連率(%)": item["平均3連率(%)"],
        }
        for i, item in enumerate(fav_sorted[:5])
    ]

    hole_pool = fav_sorted[5:24]
    hole_sorted = sorted(hole_pool, key=lambda x: x["穴スコア"], reverse=True)
    dark_horses = [
        {
            "候補": i + 1,
            "3連単": item["3連単"],
            "ランク": item["ランク"],
            "穴スコア": item["穴スコア"],
            "過去出現": item["過去出現"],
            "平均3連率(%)": item["平均3連率(%)"],
        }
        for i, item in enumerate(hole_sorted[:3])
    ]
    return favorites, dark_horses


def build_all_races_summary(
    stats_df: pd.DataFrame,
    combo_cnt: Dict[str, int],
    race_inputs: List[str],
    parsed_race_ranks: List[List[str]],
) -> pd.DataFrame:
    summary_rows: List[Dict[str, object]] = []
    for race_idx in range(12):
        race_label = f"{race_idx + 1}R"
        actual_raw = race_inputs[race_idx].strip() if race_idx < len(race_inputs) else ""
        actual_norm = normalize_sanrentan(actual_raw) if actual_raw else ""

        favorites, dark_horses = predict_sanrentan(
            stats_df=stats_df,
            combo_cnt=combo_cnt,
            race_inputs=race_inputs,
            parsed_race_ranks=parsed_race_ranks,
            target_race_idx=race_idx,
        )
        fav_top = favorites[0] if favorites else {}
        hole_top = dark_horses[0] if dark_horses else {}
        race_rank_row = parsed_race_ranks[race_idx] if race_idx < len(parsed_race_ranks) else []
        ranks_display = " ".join([r for r in race_rank_row if r]) if any(race_rank_row) else "-"

        summary_rows.append({
            "レース": race_label,
            "ランク(1〜6枠)": ranks_display,
            "本命1位": fav_top.get("3連単", "-"),
            "本命スコア": fav_top.get("スコア", "-"),
            "大穴1位": hole_top.get("3連単", "-"),
            "穴スコア": hole_top.get("穴スコア", "-"),
            "入力結果": actual_norm or actual_raw or "-",
        })
    return pd.DataFrame(summary_rows)


def sync_query_params(venue: str, race_inputs: List[str], race_date: str) -> None:
    params: Dict[str, str] = {"venue": venue, "date": race_date}
    for idx, col in enumerate(COLUMNS):
        val = race_inputs[idx].strip()
        if val:
            params[col] = val
    try:
        st.query_params.clear()
        for k, v in params.items():
            st.query_params[k] = v
    except Exception:
        pass
# ==================== [2/3 END] ====================

# ==================== [3/3 START] ====================
qp = st.query_params
init_venue = str(qp.get("venue", "常滑"))
if init_venue not in VENUES:
    init_venue = "常滑"
init_date = str(qp.get("date", pd.Timestamp.today().strftime("%Y-%m-%d")))

if "selected_venue" not in st.session_state:
    st.session_state["selected_venue"] = init_venue
if "race_date" not in st.session_state:
    st.session_state["race_date"] = init_date
if "target_race_no" not in st.session_state:
    st.session_state["target_race_no"] = 1
if "bulk_ranks_text" not in st.session_state:
    st.session_state["bulk_ranks_text"] = ""

for col in COLUMNS:
    key = f"race_{col}"
    if key not in st.session_state:
        st.session_state[key] = str(qp.get(col, ""))


def _set_target_race(race_num: int) -> None:
    st.session_state["target_race_no"] = max(1, min(12, int(race_num)))


st.title("🚤 ボートレース 3連単予想＆過去データ管理")

# --- 第1章：スクロール短縮の開催場選択と過去データCSV管理 ---
st.header("第1章：開催場と過去データCSV")
selected_venue = st.session_state["selected_venue"]

st.caption("よく使う開催場（ワンタップ切替）")
q_cols = st.columns(len(QUICK_VENUES))
for idx, v_name in enumerate(QUICK_VENUES):
    with q_cols[idx]:
        if st.button(
            v_name,
            key=f"quick_venue_{v_name}",
            type="primary" if v_name == selected_venue else "secondary",
            width="stretch",
        ):
            st.session_state["selected_venue"] = v_name
            st.rerun()

with st.expander(f"🏟️ 全24場から選ぶ（現在：{selected_venue}）", expanded=False):
    for row_start in range(0, len(VENUES), 6):
        btn_cols = st.columns(6)
        for idx, venue_name in enumerate(VENUES[row_start : row_start + 6]):
            with btn_cols[idx]:
                is_active = venue_name == selected_venue
                if st.button(
                    venue_name,
                    key=f"venue_btn_{venue_name}",
                    type="primary" if is_active else "secondary",
                    width="stretch",
                ):
                    st.session_state["selected_venue"] = venue_name
                    st.rerun()

selected_venue = st.session_state["selected_venue"]
past_df = load_past_df(selected_venue)

col_v1, col_v2 = st.columns([2, 3])
with col_v1:
    st.info(f"現在の選択開催場：**{selected_venue}**（過去データ：{len(past_df)}件）")
    race_date = st.text_input("対象日（YYYY-MM-DD）", value=st.session_state["race_date"])
    st.session_state["race_date"] = race_date

with col_v2:
    csv_bytes = past_df.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")
    st.download_button(
        label=f"⬇️ {selected_venue} 過去データCSVをダウンロード",
        data=csv_bytes,
        file_name=f"{selected_venue}.csv",
        mime="text/csv",
    )
    uploaded_csv = st.file_uploader(
        f"{selected_venue}.csv を差し替えアップロード",
        type=["csv"],
        key=f"upload_{selected_venue}",
    )
    if uploaded_csv is not None:
        try:
            up_df = pd.read_csv(uploaded_csv, dtype=str).fillna("")
            for c in ["date", "race_no", "sanrentan", "raw_input"]:
                if c not in up_df.columns:
                    up_df[c] = ""
            ok, msg = save_past_df(
                selected_venue,
                up_df[["date", "race_no", "sanrentan", "raw_input"]],
            )
            past_df = load_past_df(selected_venue)
            (st.success if ok else st.warning)(msg)
        except Exception as e:
            st.error(f"CSV読み込みエラー: {e}")

with st.expander(f"現在の過去データ（{selected_venue}：{len(past_df)}件）を表示", expanded=False):
    st.dataframe(past_df, width="stretch")

# --- 第2章：ランク一括入力・レース結果（r1〜r12）・12R一覧連動・予想・グラフ ---
st.header("第2章：出場選手ランク一括入力・1R〜12R一覧連動・3連単予想")

st.subheader("🏅 出場選手ランクの一括入力（1行＝1レース：1〜6号艇）")
bulk_ranks_text = st.text_area(
    "A1 / A2 / B1 / B2 をスペース・カンマ・スラッシュ・ハイフン区切りで1行に6艇分を入力（上から1R〜12R対応）",
    value=st.session_state["bulk_ranks_text"],
    height=130,
    placeholder="例:\nA1 B1 B1 A2 B2 B1\nA2 A1 B1 B2 B1 B2",
    key="bulk_ranks_textarea",
)
st.session_state["bulk_ranks_text"] = bulk_ranks_text
parsed_race_ranks = parse_bulk_ranks(bulk_ranks_text)

if parsed_race_ranks:
    with st.expander("パース済みランク表（1〜6号艇）を確認", expanded=False):
        preview_rows = [
            {
                "レース": f"{r_idx + 1}R",
                "1号艇": r_list[0],
                "2号艇": r_list[1],
                "3号艇": r_list[2],
                "4号艇": r_list[3],
                "5号艇": r_list[4],
                "6号艇": r_list[5],
            }
            for r_idx, r_list in enumerate(parsed_race_ranks)
        ]
        st.dataframe(pd.DataFrame(preview_rows), width="stretch", hide_index=True)

st.subheader("📝 レース結果入力（r1〜r12）")
race_inputs: List[str] = []
cols_top = st.columns(6)
for i in range(6):
    with cols_top[i]:
        val = st.text_input(COLUMNS[i].upper(), key=f"race_{COLUMNS[i]}", placeholder="例: 1-2-3")
        race_inputs.append(val)

cols_bot = st.columns(6)
for i in range(6, 12):
    with cols_bot[i - 6]:
        val = st.text_input(COLUMNS[i].upper(), key=f"race_{COLUMNS[i]}", placeholder="例: 2-4-1")
        race_inputs.append(val)

sync_query_params(selected_venue, race_inputs, race_date)

stats_df, combo_cnt = compute_stats(past_df)

st.subheader("📋 1R〜12R 予想サマリー一覧（番号ボタンで詳細切替）")
race_btn_cols = st.columns(12)
for r_num in range(1, 13):
    with race_btn_cols[r_num - 1]:
        is_current = st.session_state["target_race_no"] == r_num
        if st.button(
            f"{r_num}R",
            key=f"pick_race_{r_num}",
            type="primary" if is_current else "secondary",
            width="stretch",
        ):
            _set_target_race(r_num)
            st.rerun()

all_races_df = build_all_races_summary(
    stats_df=stats_df,
    combo_cnt=combo_cnt,
    race_inputs=race_inputs,
    parsed_race_ranks=parsed_race_ranks,
)
display_summary_df = all_races_df.copy()
cur_no = int(st.session_state["target_race_no"])
display_summary_df.insert(
    0,
    "選択",
    ["▶" if (i + 1) == cur_no else "" for i in range(len(display_summary_df))],
)

st.dataframe(
    display_summary_df,
    width="stretch",
    hide_index=True,
)

target_race_no = int(st.session_state["target_race_no"])
target_race_idx = target_race_no - 1

favorites, dark_horses = predict_sanrentan(
    stats_df=stats_df,
    combo_cnt=combo_cnt,
    race_inputs=race_inputs,
    parsed_race_ranks=parsed_race_ranks,
    target_race_idx=target_race_idx,
)

st.subheader(f"🔎 選択レース詳細：{target_race_no}R")
col_p1, col_p2 = st.columns(2)
with col_p1:
    st.markdown(f"#### 🎯 本命候補（上位5件・{target_race_no}R）")
    if favorites:
        st.table(pd.DataFrame(favorites))
    else:
        st.info("過去データを追加すると予想スコアが算出されます。")

with col_p2:
    st.markdown(f"#### 💥 大穴候補（上位3件・{target_race_no}R）")
    if dark_horses:
        st.table(pd.DataFrame(dark_horses))
    else:
        st.info("データが蓄積されると大穴候補が表示されます。")

st.subheader("📊 艇番別 過去成績集計＆グラフ")
st.dataframe(stats_df, width="stretch", hide_index=True)

if not stats_df.empty and int(stats_df["3連対数"].sum()) > 0:
    chart_base_df = stats_df.set_index("艇番")
    col_g1, col_g2 = st.columns(2)
    with col_g1:
        st.markdown("##### 着順別回数（1着・2着・3着）")
        st.bar_chart(chart_base_df[["1着", "2着", "3着"]], width="stretch")
    with col_g2:
        st.markdown("##### 3連率（%）")
        st.bar_chart(chart_base_df[["3連率(%)"]], width="stretch")
else:
    st.info("過去データが蓄積されると、艇番別の着順グラフと3連率グラフが表示されます。")

# --- 第3章：過去データへの足し算と GitHub 自動保存 ---
st.header("第3章：過去データに足し算（GitHub 自動保存）")
if st.button("➕ 入力したレース結果を過去データに足し算して保存", type="primary"):
    new_rows = []
    for idx, raw_val in enumerate(race_inputs):
        norm = normalize_sanrentan(raw_val)
        if norm:
            new_rows.append({
                "date": race_date,
                "race_no": f"{idx + 1}R",
                "sanrentan": norm,
                "raw_input": raw_val.strip(),
            })

    if not new_rows:
        st.warning("有効な3連単データ（例: 1-2-3 または 123）が1件も入力されていません。")
    else:
        updated_df = pd.concat([past_df, pd.DataFrame(new_rows)], ignore_index=True)
        ok, msg = save_past_df(selected_venue, updated_df)
        st.session_state["last_save_status"] = (ok, msg, len(new_rows))
        st.rerun()

if "last_save_status" in st.session_state:
    ok, msg, added_cnt = st.session_state["last_save_status"]
    if ok:
        st.success(f"{added_cnt}件を過去データに足し算しました。{msg}")
    else:
        st.error(f"{added_cnt}件をローカルに足し算しましたが、GitHub 同期で問題が起きました：{msg}")
# ==================== [3/3 END] ====================

