# ==================== [1/3 START] ====================
import base64
import json
import os
import re
from io import StringIO
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import quote

import altair as alt
import pandas as pd
import requests
import streamlit as st

st.set_page_config(
    page_title="ボートレース 3連単予想＆過去データ管理",
    layout="wide",
)

PAST_DATA_DIR = Path("venues")
PAST_DATA_DIR.mkdir(exist_ok=True)

ALL_DRAFTS_REL_PATH = "venues/_drafts.json"
ALL_DRAFTS_PATH = PAST_DATA_DIR / "_drafts.json"
LAST_STATE_PATH = PAST_DATA_DIR / "_last_state.json"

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

RANK_CHOICES: List[str] = ["", "A1", "A2", "B1", "B2"]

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


def fetch_github_file_with_sha(rel_path: str) -> Tuple[Optional[str], Optional[str]]:
    token, repo, branch = get_github_config()
    if not token or not repo or "/" not in repo:
        return None, None
    encoded_path = quote(rel_path, safe="/")
    api_url = f"https://api.github.com/repos/{repo}/contents/{encoded_path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    try:
        resp = requests.get(api_url, headers=headers, params={"ref": branch}, timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            sha = data.get("sha")
            b64_content = str(data.get("content", "")).replace("\n", "")
            text = base64.b64decode(b64_content).decode("utf-8") if b64_content else ""
            return text, sha
    except Exception:
        pass
    return None, None


def put_github_file_safe(
    rel_path: str,
    text_content: str,
    commit_msg: str,
) -> Tuple[bool, str]:
    token, repo, branch = get_github_config()
    if not token:
        return False, "GITHUB_TOKEN が未設定のためローカルのみ保存しました。"
    if not repo or "/" not in repo:
        return False, f"GITHUB_REPO が不正です: {repo}"

    encoded_path = quote(rel_path, safe="/")
    api_url = f"https://api.github.com/repos/{repo}/contents/{encoded_path}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    content_b64 = base64.b64encode(text_content.encode("utf-8")).decode("ascii")

    for attempt in range(2):
        _, latest_sha = fetch_github_file_with_sha(rel_path)
        payload: Dict[str, object] = {
            "message": commit_msg,
            "content": content_b64,
            "branch": branch,
        }
        if latest_sha:
            payload["sha"] = latest_sha

        try:
            put_resp = requests.put(api_url, headers=headers, json=payload, timeout=20)
            if put_resp.status_code in (200, 201):
                return True, f"GitHub の {rel_path}（{branch}）へ最新状態で保存しました。"
            if put_resp.status_code == 409 and attempt == 0:
                continue
            return False, f"GitHub 保存失敗 ({put_resp.status_code}): {put_resp.text}"
        except Exception as e:
            return False, f"GitHub 通信エラー (PUT): {e}"

    return False, "GitHub 保存時に競合が発生しました。時間をおいて再度お試しください。"


def sync_csv_to_github(venue: str, df: pd.DataFrame) -> Tuple[bool, str]:
    rel_path = f"venues/{venue}.csv"
    csv_buf = StringIO()
    df.to_csv(csv_buf, index=False, encoding="utf-8-sig")
    return put_github_file_safe(
        rel_path=rel_path,
        text_content=csv_buf.getvalue(),
        commit_msg=f"Update {rel_path}",
    )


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
def _empty_single_draft(default_date: str) -> Dict[str, object]:
    return {
        "date": default_date,
        "bulk_ranks": "",
        "races": {col: "" for col in COLUMNS},
    }


def _normalize_single_draft(raw_obj: object, default_date: str) -> Dict[str, object]:
    base = _empty_single_draft(default_date)
    if not isinstance(raw_obj, dict):
        return base
    base["date"] = str(raw_obj.get("date") or default_date)
    base["bulk_ranks"] = str(raw_obj.get("bulk_ranks") or "")
    races_raw = raw_obj.get("races") if isinstance(raw_obj.get("races"), dict) else {}
    races_map: Dict[str, str] = base["races"]  # type: ignore[assignment]
    for col in COLUMNS:
        races_map[col] = str(races_raw.get(col) or "")
    return base


def _load_all_drafts_store(pull_github: bool = True) -> Dict[str, Dict[str, object]]:
    raw_text = ""
    if pull_github:
        remote_text, _ = fetch_github_file_with_sha(ALL_DRAFTS_REL_PATH)
        if remote_text:
            raw_text = remote_text
            ALL_DRAFTS_PATH.parent.mkdir(parents=True, exist_ok=True)
            ALL_DRAFTS_PATH.write_text(raw_text, encoding="utf-8")

    if not raw_text and ALL_DRAFTS_PATH.exists():
        try:
            raw_text = ALL_DRAFTS_PATH.read_text(encoding="utf-8")
        except Exception:
            raw_text = ""

    store: Dict[str, Dict[str, object]] = {}
    if raw_text:
        try:
            parsed = json.loads(raw_text)
            venues_block = parsed.get("venues") if isinstance(parsed, dict) else parsed
            if isinstance(venues_block, dict):
                today_str = pd.Timestamp.today().strftime("%Y-%m-%d")
                for v_name, v_draft in venues_block.items():
                    store[str(v_name)] = _normalize_single_draft(v_draft, today_str)
        except Exception:
            pass
    return store


def load_venue_draft(venue: str, default_date: str, pull_github: bool = True) -> Dict[str, object]:
    store = _load_all_drafts_store(pull_github=pull_github)
    if venue in store:
        return _normalize_single_draft(store[venue], default_date)
    return _empty_single_draft(default_date)


def save_venue_draft(
    venue: str,
    race_date: str,
    bulk_ranks: str,
    race_inputs: List[str],
    push_github: bool = False,
) -> Tuple[bool, str]:
    store = _load_all_drafts_store(pull_github=push_github)
    store[venue] = {
        "date": race_date,
        "bulk_ranks": bulk_ranks,
        "races": {
            COLUMNS[i]: (race_inputs[i] if i < len(race_inputs) else "")
            for i in range(len(COLUMNS))
        },
    }
    json_str = json.dumps({"venues": store}, ensure_ascii=False, indent=2)

    ALL_DRAFTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    ALL_DRAFTS_PATH.write_text(json_str, encoding="utf-8")

    if push_github:
        return put_github_file_safe(
            rel_path=ALL_DRAFTS_REL_PATH,
            text_content=json_str,
            commit_msg=f"Update draft ({venue})",
        )
    return True, "ローカルの _drafts.json を更新しました。"


def normalize_sanrentan(val: str) -> str:
    digits = [ch for ch in str(val).strip() if ch in "123456"]
    if len(digits) == 3 and len(set(digits)) == 3:
        return f"{digits[0]}-{digits[1]}-{digits[2]}"
    cleaned = str(val).strip().replace("＝", "=").replace("－", "-")
    parts = [p.strip() for p in cleaned.split("-") if p.strip() in {"1", "2", "3", "4", "5", "6"}]
    if len(parts) == 3 and len(set(parts)) == 3:
        return "-".join(parts)
    return ""


def rank_pick_key(venue: str, race_no: int, boat_no: int) -> str:
    return f"rank_pick_{venue}_{race_no}R_{boat_no}号艇"


def light_rank_pick_key(venue: str, race_no: int, boat_no: int) -> str:
    return f"light_rank_{venue}_{race_no}R_{boat_no}艇"


def _ensure_venue_rank_cache(venue: str) -> Dict[int, Dict[int, str]]:
    if "_ranks_cache" not in st.session_state:
        st.session_state["_ranks_cache"] = {}
    cache_all: Dict[str, Dict[int, Dict[int, str]]] = st.session_state["_ranks_cache"]
    if venue not in cache_all:
        cache_all[venue] = {
            r_no: {b_no: "" for b_no in range(1, 7)}
            for r_no in range(1, 13)
        }
    return cache_all[venue]


def _sync_race_keys_from_cache(venue: str, race_no: int) -> None:
    v_cache = _ensure_venue_rank_cache(venue)
    r_map = v_cache.get(race_no, {b_no: "" for b_no in range(1, 7)})
    for b_no in range(1, 7):
        val = str(r_map.get(b_no, "")).strip().upper()
        if val not in RANK_CHOICES:
            val = ""
        st.session_state[rank_pick_key(venue, race_no, b_no)] = val
        st.session_state[light_rank_pick_key(venue, race_no, b_no)] = val


def cache_to_matrix(venue: str) -> List[List[str]]:
    v_cache = _ensure_venue_rank_cache(venue)
    matrix: List[List[str]] = []
    for r_no in range(1, 13):
        row: List[str] = []
        r_map = v_cache.get(r_no, {})
        for b_no in range(1, 7):
            val = str(r_map.get(b_no, "")).strip().upper()
            row.append(val if val in RANK_SCORE_MAP else "")
        matrix.append(row)
    return matrix


def cache_to_draft_bulk_text(venue: str) -> str:
    matrix = cache_to_matrix(venue)
    lines: List[str] = []
    for row in matrix:
        if any(cell in RANK_SCORE_MAP for cell in row):
            lines.append(" ".join([cell if cell in RANK_SCORE_MAP else "-" for cell in row[:6]]))
        else:
            lines.append("")
    return "\n".join(lines).rstrip("\n")


def apply_draft_bulk_text_to_cache(venue: str, bulk_ranks_text: str) -> None:
    v_cache = _ensure_venue_rank_cache(venue)
    raw_lines = str(bulk_ranks_text).splitlines()
    digit_map = {"1": "A1", "2": "A2", "3": "B1", "4": "B2"}

    for r_no in range(1, 13):
        line = raw_lines[r_no - 1].strip() if (r_no - 1) < len(raw_lines) else ""
        if not line:
            for b_no in range(1, 7):
                v_cache[r_no][b_no] = ""
            continue

        tokens = re.findall(r"(?i)\b(?:A1|A2|B1|B2)\b", line)
        if not tokens:
            compact = re.sub(r"[\s,/\-・]+", "", line).upper()
            matched_pairs = re.findall(r"A1|A2|B1|B2", compact)
            if matched_pairs:
                tokens = matched_pairs
            elif len(compact) == 6 and all(ch in digit_map for ch in compact):
                tokens = [digit_map[ch] for ch in compact]
            else:
                parts = [
                    p.strip().upper()
                    for p in line.replace(",", " ").replace("/", " ").replace("-", " ").split()
                    if p.strip()
                ]
                tokens = [p if p in RANK_SCORE_MAP else "" for p in parts[:6]]

        for b_no in range(1, 7):
            cand = tokens[b_no - 1].strip().upper() if (b_no - 1) < len(tokens) else ""
            v_cache[r_no][b_no] = cand if cand in RANK_SCORE_MAP else ""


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
                    "平均3連率(%)": avg_rate3,
                })

    fav_sorted = sorted(candidates, key=lambda x: x["本命スコア"], reverse=True)
    favorites = [
        {
            "順位": i + 1,
            "3連単": item["3連単"],
            "ランク": item["ランク"],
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
            "平均3連率(%)": item["平均3連率(%)"],
        }
        for i, item in enumerate(hole_sorted[:3])
    ]
    return favorites, dark_horses


def judge_race_hit(
    actual_raw: str,
    favorites: List[Dict[str, object]],
    dark_horses: List[Dict[str, object]],
) -> Dict[str, object]:
    actual_combo = normalize_sanrentan(actual_raw)
    if not actual_combo:
        return {
            "status": "pending",
            "actual": "",
            "fav_exact": [],
            "hole_exact": [],
            "fav_trio": [],
            "hole_trio": [],
        }

    actual_set = set(actual_combo.split("-"))

    fav_exact = [
        str(row["3連単"])
        for row in favorites
        if str(row.get("3連単", "")) == actual_combo
    ]
    hole_exact = [
        str(row["3連単"])
        for row in dark_horses
        if str(row.get("3連単", "")) == actual_combo
    ]

    fav_trio = [
        str(row["3連単"])
        for row in favorites
        if str(row.get("3連単", "")) != actual_combo
        and set(str(row.get("3連単", "")).split("-")) == actual_set
    ]
    hole_trio = [
        str(row["3連単"])
        for row in dark_horses
        if str(row.get("3連単", "")) != actual_combo
        and set(str(row.get("3連単", "")).split("-")) == actual_set
    ]

    return {
        "status": "judged",
        "actual": actual_combo,
        "fav_exact": fav_exact,
        "hole_exact": hole_exact,
        "fav_trio": fav_trio,
        "hole_trio": hole_trio,
    }


def build_hit_summary_df(
    stats_df: pd.DataFrame,
    combo_cnt: Dict[str, int],
    race_inputs: List[str],
    parsed_race_ranks: List[List[str]],
) -> pd.DataFrame:
    summary_rows: List[Dict[str, str]] = []

    for r_idx in range(len(COLUMNS)):
        raw_val = race_inputs[r_idx] if r_idx < len(race_inputs) else ""
        norm_actual = normalize_sanrentan(raw_val)
        if not norm_actual:
            continue

        fav_r, hole_r = predict_sanrentan(
            stats_df=stats_df,
            combo_cnt=combo_cnt,
            race_inputs=race_inputs,
            parsed_race_ranks=parsed_race_ranks,
            target_race_idx=r_idx,
        )
        hit = judge_race_hit(norm_actual, fav_r, hole_r)

        fav_ex = hit["fav_exact"]  # type: ignore[assignment]
        hole_ex = hit["hole_exact"]  # type: ignore[assignment]
        fav_tr = hit["fav_trio"]  # type: ignore[assignment]
        hole_tr = hit["hole_trio"]  # type: ignore[assignment]

        if fav_ex or hole_ex:
            tags = []
            if fav_ex:
                tags.append(f"本命({', '.join(fav_ex)})")
            if hole_ex:
                tags.append(f"大穴({', '.join(hole_ex)})")
            verdict = "🎉 3連単的中：" + " / ".join(tags)
        elif fav_tr or hole_tr:
            trio_tags = []
            if fav_tr:
                trio_tags.append(f"本命({', '.join(fav_tr)})")
            if hole_tr:
                trio_tags.append(f"大穴({', '.join(hole_tr)})")
            verdict = "✨ 同3艇あり：" + " / ".join(trio_tags)
        else:
            verdict = "❌ 不的中"

        fav_top5_str = "、".join([str(x["3連単"]) for x in fav_r]) if fav_r else "-"
        hole_top3_str = "、".join([str(x["3連単"]) for x in hole_r]) if hole_r else "-"

        summary_rows.append({
            "レース": f"{r_idx + 1}R",
            "結果": norm_actual,
            "判定": verdict,
            "本命上位5": fav_top5_str,
            "大穴上位3": hole_top3_str,
        })

    if not summary_rows:
        return pd.DataFrame(columns=["レース", "結果", "判定", "本命上位5", "大穴上位3"])
    return pd.DataFrame(summary_rows)
# ==================== [2/3 END] ====================

# ==================== [3/3 START] ====================
st.markdown(
    """
    <style>
    [data-testid="stVegaLiteChart"],
    [data-testid="stVegaLiteChart"] > div,
    [data-testid="stVegaLiteChart"] canvas,
    [data-testid="stVegaLiteChart"] svg {
        touch-action: pan-y !important;
        user-select: none !important;
        -webkit-user-select: none !important;
        -webkit-touch-callout: none !important;
    }
    #vg-tooltip-element,
    .vg-tooltip {
        display: none !important;
        opacity: 0 !important;
        visibility: hidden !important;
        pointer-events: none !important;
    }
    div[data-testid="stRadio"] > div[role="radiogroup"] {
        flex-wrap: wrap !important;
        gap: 6px !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

default_today = pd.Timestamp.today().strftime("%Y-%m-%d")

if "selected_venue" not in st.session_state:
    st.session_state["selected_venue"] = "常滑"
if "race_date" not in st.session_state:
    st.session_state["race_date"] = default_today
if "target_race_no" not in st.session_state:
    st.session_state["target_race_no"] = 1
if "bulk_ranks_text" not in st.session_state:
    st.session_state["bulk_ranks_text"] = ""


def load_session_meta_state(pull_github: bool = True) -> Tuple[str, str, int]:
    default_v = "常滑"
    default_d = pd.Timestamp.today().strftime("%Y-%m-%d")
    default_r = 1

    sources: List[dict] = []
    if pull_github:
        remote_text, _ = fetch_github_file_with_sha(ALL_DRAFTS_REL_PATH)
        if remote_text:
            try:
                parsed_r = json.loads(remote_text)
                if isinstance(parsed_r, dict):
                    sources.append(parsed_r)
            except Exception:
                pass

    if LAST_STATE_PATH.exists():
        try:
            parsed_l = json.loads(LAST_STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(parsed_l, dict):
                sources.append(parsed_l)
        except Exception:
            pass

    if ALL_DRAFTS_PATH.exists():
        try:
            parsed_d = json.loads(ALL_DRAFTS_PATH.read_text(encoding="utf-8"))
            if isinstance(parsed_d, dict):
                sources.append(parsed_d)
        except Exception:
            pass

    for src in sources:
        v_cand = str(src.get("last_venue") or "").strip()
        d_cand = str(src.get("last_race_date") or "").strip()
        r_raw = src.get("last_target_race_no", default_r)
        try:
            r_cand = max(1, min(12, int(r_raw)))
        except Exception:
            r_cand = default_r

        if v_cand in VENUES:
            return v_cand, (d_cand or default_d), r_cand

    return default_v, default_d, default_r


def sync_all_draft_and_meta_to_github(
    venue: str,
    race_date: str,
    target_race_no: int,
    push_github: bool = True,
) -> Tuple[bool, str]:
    safe_venue = venue if venue in VENUES else "常滑"
    safe_date = str(race_date).strip() or pd.Timestamp.today().strftime("%Y-%m-%d")
    safe_race = max(1, min(12, int(target_race_no)))

    cur_ranks = cache_to_draft_bulk_text(safe_venue)
    st.session_state["bulk_ranks_text"] = cur_ranks
    cur_races = [st.session_state.get(f"race_{col}", "") for col in COLUMNS]

    store = _load_all_drafts_store(pull_github=push_github)
    store[safe_venue] = {
        "date": safe_date,
        "bulk_ranks": cur_ranks,
        "races": {
            COLUMNS[i]: (cur_races[i] if i < len(cur_races) else "")
            for i in range(len(COLUMNS))
        },
    }

    meta_obj = {
        "last_venue": safe_venue,
        "last_race_date": safe_date,
        "last_target_race_no": safe_race,
    }
    LAST_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    LAST_STATE_PATH.write_text(
        json.dumps(meta_obj, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    payload = {
        "last_venue": safe_venue,
        "last_race_date": safe_date,
        "last_target_race_no": safe_race,
        "venues": store,
    }
    json_str = json.dumps(payload, ensure_ascii=False, indent=2)
    ALL_DRAFTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    ALL_DRAFTS_PATH.write_text(json_str, encoding="utf-8")

    if push_github:
        return put_github_file_safe(
            rel_path=ALL_DRAFTS_REL_PATH,
            text_content=json_str,
            commit_msg=f"Auto-save draft ({safe_venue} {safe_race}R {safe_date})",
        )
    return True, "ローカルに保存しました。"


def clear_venue_draft_and_inputs(
    venue: str,
    race_date: str,
    target_race_no: int = 1,
    push_github: bool = True,
) -> Tuple[bool, str]:
    safe_venue = venue if venue in VENUES else "常滑"
    safe_date = str(race_date).strip() or pd.Timestamp.today().strftime("%Y-%m-%d")
    safe_race = max(1, min(12, int(target_race_no)))

    v_cache = _ensure_venue_rank_cache(safe_venue)
    for r_no in range(1, 13):
        for b_no in range(1, 7):
            v_cache[r_no][b_no] = ""
            s_key = rank_pick_key(safe_venue, r_no, b_no)
            l_key = light_rank_pick_key(safe_venue, r_no, b_no)
            if s_key in st.session_state:
                st.session_state[s_key] = ""
            if l_key in st.session_state:
                st.session_state[l_key] = ""

    st.session_state["bulk_ranks_text"] = ""

    empty_races = ["" for _ in COLUMNS]
    for col in COLUMNS:
        st.session_state[f"race_{col}"] = ""

    ok_d, msg_d = save_venue_draft(
        venue=safe_venue,
        race_date=safe_date,
        bulk_ranks="",
        race_inputs=empty_races,
        push_github=push_github,
    )
    sync_all_draft_and_meta_to_github(
        venue=safe_venue,
        race_date=safe_date,
        target_race_no=safe_race,
        push_github=False,
    )
    return ok_d, msg_d


def apply_venue_to_widgets(venue: str, fallback_date: str, pull_github: bool = True) -> None:
    draft = load_venue_draft(venue, fallback_date, pull_github=pull_github)
    d_str = str(draft["date"] or fallback_date)
    b_ranks = str(draft["bulk_ranks"])
    st.session_state["race_date"] = d_str
    st.session_state["bulk_ranks_text"] = b_ranks

    apply_draft_bulk_text_to_cache(venue, b_ranks)
    cur_r = int(st.session_state.get("target_race_no", 1))
    _sync_race_keys_from_cache(venue, cur_r)

    races_map: Dict[str, str] = draft["races"]  # type: ignore[assignment]
    for col in COLUMNS:
        st.session_state[f"race_{col}"] = str(races_map.get(col, ""))


if "_draft_initialized" not in st.session_state:
    st.session_state["_draft_initialized"] = True
    init_v, init_d, init_r = load_session_meta_state(pull_github=True)
    st.session_state["selected_venue"] = init_v
    st.session_state["race_date"] = init_d
    st.session_state["target_race_no"] = init_r
    apply_venue_to_widgets(init_v, init_d, pull_github=True)
    _sync_race_keys_from_cache(init_v, init_r)

# ウィジェット生成前に保留プリセット・保留同期を安全に反映
if "_pending_preset_rank" in st.session_state:
    p_val = str(st.session_state.pop("_pending_preset_rank"))
    cur_v_p = st.session_state.get("selected_venue", "常滑")
    p_cache = _ensure_venue_rank_cache(cur_v_p)
    for r_i in range(1, 13):
        for b_i in range(1, 7):
            p_cache[r_i][b_i] = p_val
            st.session_state[rank_pick_key(cur_v_p, r_i, b_i)] = p_val
            st.session_state[light_rank_pick_key(cur_v_p, r_i, b_i)] = p_val
    st.session_state["bulk_ranks_text"] = cache_to_draft_bulk_text(cur_v_p)

if st.session_state.pop("_pending_upper_sync", False):
    cur_v_u = st.session_state.get("selected_venue", "常滑")
    cur_r_u = int(st.session_state.get("target_race_no", 1))
    _sync_race_keys_from_cache(cur_v_u, cur_r_u)


def _set_target_race(race_num: int) -> None:
    new_r = max(1, min(12, int(race_num)))
    st.session_state["target_race_no"] = new_r
    cur_v = st.session_state.get("selected_venue", "常滑")
    cur_d = st.session_state.get("race_date", default_today)
    _sync_race_keys_from_cache(cur_v, new_r)
    ok_m, msg_m = sync_all_draft_and_meta_to_github(cur_v, cur_d, new_r, push_github=True)
    st.session_state["last_draft_sync_status"] = (ok_m, msg_m)


def _collect_current_inputs() -> Tuple[str, str, List[str]]:
    cur_venue = st.session_state.get("selected_venue", "常滑")
    cur_date = st.session_state.get("race_date", default_today)
    cur_ranks = cache_to_draft_bulk_text(cur_venue)
    st.session_state["bulk_ranks_text"] = cur_ranks
    cur_races = [st.session_state.get(f"race_{col}", "") for col in COLUMNS]
    return cur_date, cur_ranks, cur_races


def switch_venue(next_venue: str) -> None:
    cur_venue = st.session_state.get("selected_venue", next_venue)
    if cur_venue == next_venue:
        return
    cur_date = st.session_state.get("race_date", default_today)
    cur_race = int(st.session_state.get("target_race_no", 1))
    ok_d, msg_d = sync_all_draft_and_meta_to_github(cur_venue, cur_date, cur_race, push_github=True)
    st.session_state["last_draft_sync_status"] = (ok_d, f"[{cur_venue} 自動保存] {msg_d}")
    st.session_state["selected_venue"] = next_venue
    apply_venue_to_widgets(next_venue, cur_date, pull_github=True)
    sync_all_draft_and_meta_to_github(
        next_venue,
        st.session_state.get("race_date", cur_date),
        cur_race,
        push_github=True,
    )
    st.rerun()


def reload_draft_from_github() -> Tuple[bool, str]:
    cur_venue = st.session_state.get("selected_venue", "常滑")
    cur_date = st.session_state.get("race_date", default_today)
    remote_text, _ = fetch_github_file_with_sha(ALL_DRAFTS_REL_PATH)
    if not remote_text:
        return False, "GitHub 上に _drafts.json が見つからないか、取得できませんでした。"

    try:
        parsed = json.loads(remote_text)
        venues_block = parsed.get("venues") if isinstance(parsed, dict) else parsed
        if not isinstance(venues_block, dict):
            return False, "_drafts.json の形式が不正です。"
    except Exception as e:
        return False, f"_drafts.json の解析に失敗しました: {e}"

    ALL_DRAFTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    ALL_DRAFTS_PATH.write_text(remote_text, encoding="utf-8")
    apply_venue_to_widgets(cur_venue, cur_date, pull_github=False)
    return True, f"GitHub から最新ドラフトを再読込しました（{cur_venue}）。"


st.title("🚤 ボートレース 3連単予想＆過去データ管理")

# --- 第1章：開催場選択・ドラフト同期・過去データCSV ---
st.header("第1章：開催場・ドラフト同期・過去データCSV")
selected_venue = st.session_state["selected_venue"]

st.caption("よく使う開催場（切替時に前の開催場ドラフトを GitHub 自動保存）")
q_cols = st.columns(len(QUICK_VENUES))
for idx, v_name in enumerate(QUICK_VENUES):
    with q_cols[idx]:
        if st.button(
            v_name,
            key=f"quick_venue_{v_name}",
            type="primary" if v_name == selected_venue else "secondary",
            width="stretch",
        ):
            switch_venue(v_name)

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
                    switch_venue(venue_name)

selected_venue = st.session_state["selected_venue"]
past_df = load_past_df(selected_venue)
v_cache = _ensure_venue_rank_cache(selected_venue)

col_v1, col_v2 = st.columns([2, 3])
with col_v1:
    st.info(f"現在の選択開催場：**{selected_venue}**（過去データ：{len(past_df)}件）")
    prev_race_date = str(st.session_state.get("race_date", default_today))
    race_date = st.text_input("対象日（YYYY-MM-DD）", value=prev_race_date)
    if race_date != prev_race_date:
        st.session_state["race_date"] = race_date
        ok_d_chg, msg_d_chg = sync_all_draft_and_meta_to_github(
            venue=selected_venue,
            race_date=race_date,
            target_race_no=int(st.session_state.get("target_race_no", 1)),
            push_github=True,
        )
        st.session_state["last_draft_sync_status"] = (ok_d_chg, msg_d_chg)

    btn_d1, btn_d2 = st.columns(2)
    with btn_d1:
        if st.button("☁️ ドラフト保存", key="save_draft_btn", width="stretch"):
            cur_d, cur_rk, cur_rc = _collect_current_inputs()
            ok_d, msg_d = save_venue_draft(
                venue=selected_venue,
                race_date=cur_d,
                bulk_ranks=cur_rk,
                race_inputs=cur_rc,
                push_github=True,
            )
            sync_all_draft_and_meta_to_github(
                venue=selected_venue,
                race_date=cur_d,
                target_race_no=int(st.session_state.get("target_race_no", 1)),
                push_github=False,
            )
            st.session_state["last_draft_sync_status"] = (ok_d, msg_d)
            st.rerun()
    with btn_d2:
        if st.button("🔄 最新ドラフト再読込", key="reload_draft_btn", width="stretch"):
            ok_r, msg_r = reload_draft_from_github()
            st.session_state["last_draft_sync_status"] = (ok_r, msg_r)
            st.rerun()

    if "last_draft_sync_status" in st.session_state:
        ok_s, msg_s = st.session_state["last_draft_sync_status"]
        (st.success if ok_s else st.warning)(msg_s)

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

# --- 第2章：レース切替・ランク選択・レース結果・予想・的中判定・固定グラフ ---
st.header("第2章：レース切替・出場選手ランク選択・3連単予想")

st.caption("対象レース選択（1R〜12R）")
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

target_race_no = int(st.session_state["target_race_no"])
target_race_idx = target_race_no - 1

st.subheader(f"🏅 選手ランク選択（{target_race_no}R・1〜6号艇リスト）")
upper_pair_cols = st.columns(2)
upper_changed = False

for col_idx, boat_range in enumerate([range(1, 4), range(4, 7)]):
    with upper_pair_cols[col_idx]:
        for boat_no in boat_range:
            s_key = rank_pick_key(selected_venue, target_race_no, boat_no)
            l_key = light_rank_pick_key(selected_venue, target_race_no, boat_no)
            cached_val = str(v_cache[target_race_no].get(boat_no, "")).strip().upper()
            if cached_val not in RANK_CHOICES:
                cached_val = ""
            if s_key not in st.session_state:
                st.session_state[s_key] = cached_val

            picked = st.selectbox(
                f"{boat_no}号艇",
                options=RANK_CHOICES,
                key=s_key,
            )
            if picked != cached_val:
                v_cache[target_race_no][boat_no] = picked
                st.session_state[l_key] = picked
                upper_changed = True

if upper_changed:
    st.session_state["bulk_ranks_text"] = cache_to_draft_bulk_text(selected_venue)
    st.rerun()

with st.expander("📋 レース別ランクをリスト選択（省スペース・軽量）", expanded=False):
    p_cols = st.columns(4)
    p_items = [("全A1", "A1"), ("全A2", "A2"), ("全B1", "B1"), ("クリア", "")]
    for idx, (lbl, val) in enumerate(p_items):
        with p_cols[idx]:
            if st.button(lbl, key=f"light_preset_{selected_venue}_{idx}", width="stretch"):
                st.session_state["_pending_preset_rank"] = val
                st.rerun()

    st.caption("編集するレース（iPhoneでもタップしやすい横並び選択）")
    edit_r_no = st.radio(
        "編集するレース",
        options=list(range(1, 13)),
        format_func=lambda n: f"{n}R",
        horizontal=True,
        label_visibility="collapsed",
        key=f"light_edit_race_{selected_venue}",
    )

    prev_edit_r = st.session_state.get(f"_prev_edit_r_{selected_venue}")
    if prev_edit_r != edit_r_no:
        st.session_state[f"_prev_edit_r_{selected_venue}"] = edit_r_no
        for b_init in range(1, 7):
            c_init = str(v_cache[edit_r_no].get(b_init, "")).strip().upper()
            st.session_state[light_rank_pick_key(selected_venue, edit_r_no, b_init)] = (
                c_init if c_init in RANK_CHOICES else ""
            )

    lower_pair_cols = st.columns(2)
    lower_changed = False

    for col_idx, boat_range in enumerate([range(1, 4), range(4, 7)]):
        with lower_pair_cols[col_idx]:
            for b_no in boat_range:
                l_key = light_rank_pick_key(selected_venue, edit_r_no, b_no)
                cached_val = str(v_cache[edit_r_no].get(b_no, "")).strip().upper()
                if cached_val not in RANK_CHOICES:
                    cached_val = ""
                if l_key not in st.session_state:
                    st.session_state[l_key] = cached_val

                picked = st.selectbox(
                    f"{b_no}号艇",
                    options=RANK_CHOICES,
                    key=l_key,
                )
                if picked != cached_val:
                    v_cache[edit_r_no][b_no] = picked
                    if edit_r_no == target_race_no:
                        st.session_state["_pending_upper_sync"] = True
                    lower_changed = True

    if lower_changed:
        st.session_state["bulk_ranks_text"] = cache_to_draft_bulk_text(selected_venue)
        st.rerun()

parsed_race_ranks = cache_to_matrix(selected_venue)
st.session_state["bulk_ranks_text"] = cache_to_draft_bulk_text(selected_venue)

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

stats_df, combo_cnt = compute_stats(past_df)

favorites, dark_horses = predict_sanrentan(
    stats_df=stats_df,
    combo_cnt=combo_cnt,
    race_inputs=race_inputs,
    parsed_race_ranks=parsed_race_ranks,
    target_race_idx=target_race_idx,
)

st.subheader(f"🔎 予想結果：{target_race_no}R")
col_p1, col_p2 = st.columns(2)
with col_p1:
    st.markdown(f"#### 🎯 本命候補（上位5件・{target_race_no}R）")
    if favorites:
        st.table(pd.DataFrame(favorites))
    else:
        st.info("過去データを追加すると予想候補が表示されます。")

with col_p2:
    st.markdown(f"#### 💥 大穴候補（上位3件・{target_race_no}R）")
    if dark_horses:
        st.table(pd.DataFrame(dark_horses))
    else:
        st.info("データが蓄積されると大穴候補が表示されます。")

# 単レース的中判定
current_race_raw = race_inputs[target_race_idx] if 0 <= target_race_idx < len(race_inputs) else ""
hit_info = judge_race_hit(current_race_raw, favorites, dark_horses)

st.markdown(f"#### 🎯 的中判定（{target_race_no}R）")
if hit_info["status"] == "pending":
    st.caption(f"{target_race_no}R の着順結果（{COLUMNS[target_race_idx].upper()}）を入力すると的中判定が表示されます。")
else:
    actual_str = str(hit_info["actual"])
    fav_ex = hit_info["fav_exact"]  # type: ignore[assignment]
    hole_ex = hit_info["hole_exact"]  # type: ignore[assignment]
    fav_tr = hit_info["fav_trio"]  # type: ignore[assignment]
    hole_tr = hit_info["hole_trio"]  # type: ignore[assignment]

    if fav_ex or hole_ex:
        hits_msg = []
        if fav_ex:
            hits_msg.append(f"本命候補で3連単的中（{', '.join(fav_ex)}）")
        if hole_ex:
            hits_msg.append(f"大穴候補で3連単的中（{', '.join(hole_ex)}）")
        st.success(f"🎉 **{target_race_no}R 結果：{actual_str}** → " + " / ".join(hits_msg))
    elif fav_tr or hole_tr:
        trio_msg = []
        if fav_tr:
            trio_msg.append(f"本命候補に同3艇あり（{', '.join(fav_tr)}）")
        if hole_tr:
            trio_msg.append(f"大穴候補に同3艇あり（{', '.join(hole_tr)}）")
        st.info(f"✨ **{target_race_no}R 結果：{actual_str}** → 3連単は不的中ですが、" + " / ".join(trio_msg))
    else:
        st.warning(f"❌ **{target_race_no}R 結果：{actual_str}** → 今回の本命・大穴候補には該当なし（不的中）")

# 1R〜12R 的中・不的中一覧表（結果入力済みのみ）
st.markdown("#### 📋 1R〜12R 的中・不的中一覧（結果入力済み）")
hit_summary_df = build_hit_summary_df(
    stats_df=stats_df,
    combo_cnt=combo_cnt,
    race_inputs=race_inputs,
    parsed_race_ranks=parsed_race_ranks,
)
if not hit_summary_df.empty:
    st.dataframe(hit_summary_df, width="stretch", hide_index=True)
else:
    st.caption("r1〜r12 に着順結果を入力すると、入力済みレースの的中・不的中一覧が表示されます。")

st.subheader("📊 艇番別 過去成績集計＆グラフ")
st.dataframe(stats_df, width="stretch", hide_index=True)

if not stats_df.empty and int(stats_df["3連対数"].sum()) > 0:
    melted_df = stats_df.melt(
        id_vars=["艇番"],
        value_vars=["1着", "2着", "3着"],
        var_name="着順",
        value_name="回数",
    )
    col_g1, col_g2 = st.columns(2)
    with col_g1:
        st.markdown("##### 着順別回数（1着・2着・3着）")
        chart_123 = (
            alt.Chart(melted_df)
            .mark_bar()
            .encode(
                x=alt.X("艇番:N", sort=None, title="艇番", axis=alt.Axis(labelAngle=0)),
                y=alt.Y("回数:Q", title="回数"),
                color=alt.Color("着順:N", title="着順"),
                xOffset="着順:N",
            )
            .properties(height=240)
        )
        st.altair_chart(chart_123, use_container_width=True)

    with col_g2:
        st.markdown("##### 3連率（%）")
        chart_rate3 = (
            alt.Chart(stats_df)
            .mark_bar()
            .encode(
                x=alt.X("艇番:N", sort=None, title="艇番", axis=alt.Axis(labelAngle=0)),
                y=alt.Y("3連率(%):Q", title="3連率(%)"),
            )
            .properties(height=240)
        )
        st.altair_chart(chart_rate3, use_container_width=True)
else:
    st.info("過去データが蓄積されると、艇番別の着順グラフと3連率グラフが表示されます。")

# --- 第3章：過去データへの足し算と GitHub 自動保存＋ドラフト初期化 ---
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
        ok_csv, msg_csv = save_past_df(selected_venue, updated_df)
        ok_clr, msg_clr = clear_venue_draft_and_inputs(
            venue=selected_venue,
            race_date=race_date,
            target_race_no=target_race_no,
            push_github=True,
        )
        st.session_state["last_save_status"] = (
            ok_csv and ok_clr,
            f"{msg_csv} / ドラフト初期化：{msg_clr}",
            len(new_rows),
        )
        st.rerun()

if "last_save_status" in st.session_state:
    ok, msg, added_cnt = st.session_state["last_save_status"]
    if ok:
        st.success(f"{added_cnt}件を過去データに足し算し、ドラフトを空にしました。{msg}")
    else:
        st.error(f"{added_cnt}件を足し算しましたが、保存・同期で問題が起きました：{msg}")
# ==================== [3/3 END] ====================
