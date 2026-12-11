# ==================== [1/4 START] ====================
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
import streamlit.components.v1 as components
from bs4 import BeautifulSoup

st.set_page_config(
    page_title="競艇当てるくん",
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

VENUE_JCD_MAP: Dict[str, str] = {
    "桐生": "01", "戸田": "02", "江戸川": "03", "平和島": "04", "多摩川": "05", "浜名湖": "06",
    "蒲郡": "07", "常滑": "08", "津": "09", "三国": "10", "びわこ": "11", "住之江": "12",
    "尼崎": "13", "鳴門": "14", "丸亀": "15", "児島": "16", "宮島": "17", "徳山": "18",
    "下関": "19", "若松": "20", "芦屋": "21", "福岡": "22", "唐津": "23", "大村": "24",
}

JCD_TO_VENUE_MAP: Dict[str, str] = {v: k for k, v in VENUE_JCD_MAP.items()}

PAGE_OPTIONS: List[str] = [
    "🎯 予想・入力",
    "🏁 結果・判定",
    "📊 成績・グラフ",
    "☁️ データ・保存",
]

PAGE_META: List[Tuple[str, str, str]] = [
    ("🎯 予想・入力", "🎯 予想・入力", "全12R一括取得・展示取得・ランク/勝率/2連率・予想"),
    ("🏁 結果・判定", "🏁 結果・判定", "3連単結果の入力・取得・的中判定"),
    ("📊 成績・グラフ", "📊 成績・グラフ", "艇番別集計・着順/3連率グラフ"),
    ("☁️ データ・保存", "☁️ データ・保存", "ドラフト同期・まとめ反映＆クリア"),
]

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


def sanitize_guest_id(raw_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "", str(raw_id or "").strip())
    return cleaned[:24]


def get_active_guest_id() -> str:
    return sanitize_guest_id(str(st.session_state.get("guest_id", "yoko")))


def get_draft_paths(guest_id: Optional[str] = None) -> Tuple[Path, str]:
    gid = sanitize_guest_id(get_active_guest_id() if guest_id is None else guest_id)
    if gid:
        rel = f"venues/guests/{gid}/_drafts.json"
        return Path(rel), rel
    return ALL_DRAFTS_PATH, ALL_DRAFTS_REL_PATH


def get_last_state_path(guest_id: Optional[str] = None) -> Path:
    gid = sanitize_guest_id(get_active_guest_id() if guest_id is None else guest_id)
    if gid:
        return Path(f"venues/guests/{gid}/_last_state.json")
    return LAST_STATE_PATH


def get_venue_csv_paths(venue: str, guest_id: Optional[str] = None) -> Tuple[Path, str]:
    gid = sanitize_guest_id(get_active_guest_id() if guest_id is None else guest_id)
    if gid:
        rel = f"venues/guests/{gid}/{venue}.csv"
        return Path(rel), rel
    return PAST_DATA_DIR / f"{venue}.csv", f"venues/{venue}.csv"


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
        resp = requests.get(api_url, headers=headers, params={"ref": branch}, timeout=12)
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
            put_resp = requests.put(api_url, headers=headers, json=payload, timeout=15)
            if put_resp.status_code in (200, 201):
                return True, f"GitHub の {rel_path}（{branch}）へ保存しました。"
            if put_resp.status_code == 409 and attempt == 0:
                continue
            return False, f"GitHub 保存失敗 ({put_resp.status_code}): {put_resp.text}"
        except Exception as e:
            return False, f"GitHub 通信エラー (PUT): {e}"

    return False, "GitHub 保存時に競合が発生しました。時間をおいて再度お試しください。"


def sync_csv_to_github(venue: str, df: pd.DataFrame, guest_id: Optional[str] = None) -> Tuple[bool, str]:
    _, rel_path = get_venue_csv_paths(venue, guest_id)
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


def load_past_df(venue: str, guest_id: Optional[str] = None) -> pd.DataFrame:
    gid = sanitize_guest_id(get_active_guest_id() if guest_id is None else guest_id)
    candidate_paths: List[Path] = []
    if gid:
        g_path, _ = get_venue_csv_paths(venue, gid)
        candidate_paths.append(g_path)
    candidate_paths.append(past_csv_path(venue))

    for path in candidate_paths:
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


def save_past_df(
    venue: str,
    df: pd.DataFrame,
    guest_id: Optional[str] = None,
    push_github: bool = True,
) -> Tuple[bool, str]:
    local_path, _ = get_venue_csv_paths(venue, guest_id)
    local_path.parent.mkdir(parents=True, exist_ok=True)
    clean_df = df.copy()
    for col in ["date", "race_no", "sanrentan", "raw_input"]:
        if col not in clean_df.columns:
            clean_df[col] = ""
    clean_df = clean_df[["date", "race_no", "sanrentan", "raw_input"]].fillna("")
    clean_df.to_csv(local_path, index=False, encoding="utf-8-sig")
    if not push_github:
        return True, f"ローカル（{local_path}）に保存しました。"
    return sync_csv_to_github(venue, clean_df, guest_id=guest_id)


def normalize_sanrentan(val: str) -> str:
    digits = [ch for ch in str(val).strip() if ch in "123456"]
    if len(digits) == 3 and len(set(digits)) == 3:
        return f"{digits[0]}-{digits[1]}-{digits[2]}"
    cleaned = str(val).strip().replace("＝", "=").replace("－", "-")
    parts = [p.strip() for p in cleaned.split("-") if p.strip() in {"1", "2", "3", "4", "5", "6"}]
    if len(parts) == 3 and len(set(parts)) == 3:
        return "-".join(parts)
    return ""


def auto_save_race_result_to_past(
    venue: str,
    race_date: str,
    race_no: int,
    raw_result: str,
    guest_id: Optional[str] = None,
    push_github: bool = False,
) -> Tuple[bool, str, bool]:
    norm = normalize_sanrentan(raw_result)
    if not norm:
        return True, "", False

    safe_date = str(race_date or "").strip() or pd.Timestamp.today().strftime("%Y-%m-%d")
    race_label = f"{int(race_no)}R"
    raw_clean = str(raw_result or "").strip()

    cur_df = load_past_df(venue, guest_id=guest_id).copy()
    if cur_df.empty:
        new_df = pd.DataFrame([{
            "date": safe_date,
            "race_no": race_label,
            "sanrentan": norm,
            "raw_input": raw_clean,
        }])
    else:
        mask = (cur_df["date"].astype(str) == safe_date) & (cur_df["race_no"].astype(str) == race_label)
        if mask.any():
            existing_norm = str(cur_df.loc[mask, "sanrentan"].iloc[0])
            existing_raw = str(cur_df.loc[mask, "raw_input"].iloc[0])
            if existing_norm == norm and existing_raw == raw_clean:
                return True, f"{race_label}（{norm}）は保存済みです。", False
            cur_df.loc[mask, "sanrentan"] = norm
            cur_df.loc[mask, "raw_input"] = raw_clean
            new_df = cur_df
        else:
            add_row = pd.DataFrame([{
                "date": safe_date,
                "race_no": race_label,
                "sanrentan": norm,
                "raw_input": raw_clean,
            }])
            new_df = pd.concat([cur_df, add_row], ignore_index=True)

    ok_local, _ = save_past_df(venue, new_df, guest_id=guest_id, push_github=False)
    if not push_github:
        return ok_local, f"{race_label}（{norm}）をローカル即時保存しました（GitHub自動プッシュ：OFF）。", True

    ok_gh, msg_gh = sync_csv_to_github(venue, new_df, guest_id=guest_id)
    return (
        ok_local and ok_gh,
        f"{race_label}（{norm}）をローカル即時保存し、GitHubへプッシュしました（{msg_gh}）。",
        True,
    )
# ==================== [1/4 END] ====================


# ==================== [2/4 START] ====================
def _fetch_official_html_with_diag(
    page_type: str,
    venue: str,
    race_date: str,
    race_no: int,
    session: Optional[requests.Session] = None,
    timeout_sec: float = 4.5,
) -> Tuple[Optional[str], str]:
    jcd = VENUE_JCD_MAP.get(venue)
    if not jcd:
        return None, "会場コード不明"
    hd = re.sub(r"[^0-9]", "", str(race_date or ""))
    if len(hd) != 8:
        hd = pd.Timestamp.today().strftime("%Y%m%d")
    rno = max(1, min(12, int(race_no)))

    url = f"https://www.boatrace.jp/owpc/pc/race/{page_type}?rno={rno}&jcd={jcd}&hd={hd}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
        "Referer": "https://www.boatrace.jp/owpc/pc/race/index",
    }
    try:
        client = session if session is not None else requests
        resp = client.get(url, headers=headers, timeout=timeout_sec)
        if resp.status_code == 200 and resp.text:
            return resp.text, f"HTTP200({len(resp.text)}B)"
        return None, f"HTTP{resp.status_code}"
    except requests.Timeout:
        return None, "タイムアウト"
    except Exception as exc:
        return None, f"通信エラー:{type(exc).__name__}"


def _fetch_official_html(
    page_type: str,
    venue: str,
    race_date: str,
    race_no: int,
    session: Optional[requests.Session] = None,
    timeout_sec: float = 4.5,
) -> Optional[str]:
    html_txt, _ = _fetch_official_html_with_diag(
        page_type=page_type,
        venue=venue,
        race_date=race_date,
        race_no=race_no,
        session=session,
        timeout_sec=timeout_sec,
    )
    return html_txt


def get_active_venues_cached(race_date_str: str) -> List[str]:
    """日付が変わったときだけ公式 index を確認し、セッションに保持して無駄な通信を省く。"""
    ymd = re.sub(r"[^0-9]", "", str(race_date_str or ""))
    if len(ymd) != 8:
        return list(VENUES)

    cached_date = st.session_state.get("_active_venues_date")
    cached_list = st.session_state.get("_active_venues_list")
    if cached_date == ymd and isinstance(cached_list, list) and cached_list:
        return list(cached_list)

    url = f"https://www.boatrace.jp/owpc/pc/race/index?hd={ymd}"
    found: List[str] = []
    try:
        resp = requests.get(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
            },
            timeout=4.0,
        )
        if resp.status_code == 200 and resp.text:
            soup = BeautifulSoup(resp.text, "html.parser")
            for a_tag in soup.find_all("a", href=True):
                m = re.search(r"jcd=(\d{2})", a_tag["href"])
                if m:
                    v_name = JCD_TO_VENUE_MAP.get(m.group(1))
                    if v_name and v_name not in found:
                        found.append(v_name)
            if not found:
                page_text = soup.get_text(" ", strip=True)
                for v_name in VENUES:
                    if v_name in page_text and v_name not in found:
                        found.append(v_name)
    except Exception:
        found = []

    result_list = found if found else list(VENUES)
    st.session_state["_active_venues_date"] = ymd
    st.session_state["_active_venues_list"] = result_list
    return list(result_list)


def _extract_6_boat_tbodies(html_text: str) -> List[object]:
    soup = BeautifulSoup(html_text, "html.parser")
    boat_tbodies: Dict[int, object] = {}

    for tb in soup.select("div.table1 table tbody"):
        trs = tb.find_all("tr")
        if len(trs) < 2:
            continue
        first_tr_tds = trs[0].find_all("td")
        found_boat: Optional[int] = None
        for td in first_tr_tds[:2]:
            txt = td.get_text(strip=True)
            if txt in {"1", "2", "3", "4", "5", "6"}:
                found_boat = int(txt)
                break

        if found_boat is not None and found_boat not in boat_tbodies:
            boat_tbodies[found_boat] = tb

    if len(boat_tbodies) == 6:
        return [boat_tbodies[b] for b in range(1, 7)]

    candidates = [
        tb for tb in soup.select("div.table1 table tbody")
        if len(tb.find_all("tr")) >= 2 and len(tb.find_all("td")) >= 6
    ]
    if len(candidates) >= 6:
        return candidates[:6]

    return soup.find_all("tbody")[:6]


def parse_racelist_winrate_rank_and_motor2ren(
    html_text: str,
) -> Tuple[Dict[int, str], Dict[int, str], Dict[int, str]]:
    """
    出走表（racelist）から 1〜6号艇の
    (全国勝率, ランク, モーター2連率) を抽出する。
    """
    winrates: Dict[int, str] = {b: "" for b in range(1, 7)}
    ranks: Dict[int, str] = {b: "" for b in range(1, 7)}
    motor_2ren: Dict[int, str] = {b: "" for b in range(1, 7)}
    if not html_text:
        return winrates, ranks, motor_2ren

    tbodies = _extract_6_boat_tbodies(html_text)
    for idx in range(min(6, len(tbodies))):
        boat_no = idx + 1
        tb = tbodies[idx]
        text_block = tb.get_text(" ", strip=True)

        # 1) ランク（A1 / A2 / B1 / B2）
        m_rank = re.search(r"\b(A1|A2|B1|B2)\b", text_block)
        if m_rank:
            ranks[boat_no] = m_rank.group(1).upper()

        after_rank = re.split(r"\b(?:A1|A2|B1|B2)\b", text_block, maxsplit=1)
        tail = after_rank[1] if len(after_rank) > 1 else text_block

        # 2) 全国勝率（通常 1.00〜9.99 の小数第2位）
        wr_matches = re.findall(r"\b([1-9]\.[0-9]{2})\b", tail)
        if wr_matches:
            winrates[boat_no] = wr_matches[0]
        else:
            all_dec = re.findall(r"\b([1-9]\.[0-9]{2})\b", text_block)
            if all_dec:
                winrates[boat_no] = all_dec[0]

        # 3) モーター2連率（xx.xx% または 2連率欄の小数第2位）
        pct_matches = re.findall(r"\b(\d{1,3}\.\d{2})\s*%", tail)
        found_m2 = False
        for cand in pct_matches:
            val = float(cand)
            if 0.0 <= val <= 100.0:
                motor_2ren[boat_no] = f"{val:.2f}"
                found_m2 = True
                break

        if not found_m2:
            two_dec_tail = re.findall(r"\b([1-9]\.[0-9]{2}|[1-8][0-9]\.[0-9]{2})\b", tail)
            if len(two_dec_tail) >= 2:
                val = float(two_dec_tail[1])
                if 5.0 <= val <= 90.0:
                    motor_2ren[boat_no] = f"{val:.2f}"

    return winrates, ranks, motor_2ren


def parse_beforeinfo_exhibits(html_text: str) -> Dict[int, str]:
    exhibits: Dict[int, str] = {b: "" for b in range(1, 7)}
    if not html_text:
        return exhibits

    tbodies = _extract_6_boat_tbodies(html_text)
    for idx in range(min(6, len(tbodies))):
        boat_no = idx + 1
        tb = tbodies[idx]

        tds = tb.find_all("td")
        found_ex = ""
        for td in reversed(tds):
            c_txt = td.get_text(" ", strip=True)
            m_ex = re.search(r"\b([67]\.[0-9]{2})\b", c_txt)
            if m_ex:
                found_ex = m_ex.group(1)
                break

        if not found_ex:
            text_block = tb.get_text(" ", strip=True)
            matches = re.findall(r"\b([67]\.[0-9]{2})\b", text_block)
            if matches:
                found_ex = matches[-1]

        exhibits[boat_no] = found_ex

    return exhibits


def parse_raceresult_sanrentan(html_text: str) -> str:
    if not html_text:
        return ""

    soup = BeautifulSoup(html_text, "html.parser")
    for sel in [
        "table.is-w495",
        "div.table1 table",
        "table",
    ]:
        for tbl in soup.select(sel):
            t_text = tbl.get_text(" ", strip=True)
            if "3連単" in t_text or "着" in t_text:
                m_dash = re.search(r"\b([1-6])\s*[-－–—=＝]\s*([1-6])\s*[-－–—=＝]\s*([1-6])\b", t_text)
                if m_dash:
                    b1, b2, b3 = m_dash.group(1), m_dash.group(2), m_dash.group(3)
                    if len({b1, b2, b3}) == 3:
                        norm = normalize_sanrentan(f"{b1}-{b2}-{b3}")
                        if norm:
                            return norm

    full_text = soup.get_text(" ", strip=True)
    m_full = re.search(r"3連単[^1-6]{0,30}([1-6])\s*[-－–—=＝]\s*([1-6])\s*[-－–—=＝]\s*([1-6])", full_text)
    if m_full:
        b1, b2, b3 = m_full.group(1), m_full.group(2), m_full.group(3)
        if len({b1, b2, b3}) == 3:
            norm = normalize_sanrentan(f"{b1}-{b2}-{b3}")
            if norm:
                return norm

    return ""


def fetch_all_12r_bulk_fast(
    venue: str,
    race_date: str,
    guest_id: Optional[str] = None,
    push_github_on_finish: bool = False,
) -> Tuple[int, int, List[str]]:
    """
    全12Rの「全国勝率・ランク・モーター2連率」と「確定済みの3連単結果」を一括取得する。
    高速化のためループ内のドラフト保存・GitHub同期は廃止し、完了後に1回だけ保存する。
    """
    r_cache = _ensure_venue_rank_cache(venue)
    m_cache, _ = _ensure_venue_motor_exhibit_cache(venue)  # モーター2連率を m_cache に格納
    w_cache = _ensure_venue_winrate_cache(venue)
    res_cache = _ensure_race_results_cache(venue)

    racelist_ok = 0
    result_ok = 0
    logs: List[str] = []

    prog = st.progress(0.0, text=f"{venue}（{race_date}）全12Rデータを一括取得中...")

    with requests.Session() as sess:
        for r_no in range(1, 13):
            html_list, diag_list = _fetch_official_html_with_diag(
                "racelist", venue, race_date, r_no, session=sess, timeout_sec=4.0
            )
            got_list = False
            if html_list:
                p_wr, p_rk, p_m2 = parse_racelist_winrate_rank_and_motor2ren(html_list)
                for b_no in range(1, 7):
                    if p_rk.get(b_no):
                        r_cache[r_no][b_no] = p_rk[b_no]
                        st.session_state[rank_pick_key(venue, r_no, b_no)] = p_rk[b_no]
                        st.session_state[light_rank_pick_key(venue, r_no, b_no)] = p_rk[b_no]
                        got_list = True
                    if p_wr.get(b_no):
                        w_cache[r_no][b_no] = p_wr[b_no]
                        st.session_state[winrate_num_key(venue, r_no, b_no)] = p_wr[b_no]
                        got_list = True
                    if p_m2.get(b_no):
                        m_cache[r_no][b_no] = p_m2[b_no]
                        st.session_state[motor_num_key(venue, r_no, b_no)] = p_m2[b_no]
                        got_list = True

            if got_list:
                racelist_ok += 1

            # 確定結果の確認（raceresult）
            html_res, _ = _fetch_official_html_with_diag(
                "raceresult", venue, race_date, r_no, session=sess, timeout_sec=3.5
            )
            sanrentan_val = parse_raceresult_sanrentan(html_res) if html_res else ""
            col_name = COLUMNS[r_no - 1]
            if sanrentan_val:
                res_cache[col_name] = sanrentan_val
                st.session_state[f"race_{col_name}"] = sanrentan_val
                st.session_state[f"result_page_input_{venue}_{r_no}"] = sanrentan_val
                result_ok += 1
                logs.append(f"{r_no}R:出走{'OK' if got_list else diag_list}/結果({sanrentan_val})")
            else:
                logs.append(f"{r_no}R:出走{'OK' if got_list else diag_list}/結果なし")

            prog.progress(r_no / 12.0, text=f"{venue} 全12R取得中（{r_no}/12R完了）")

    st.session_state["bulk_ranks_text"] = cache_to_draft_bulk_text(venue)
    cur_r = int(st.session_state.get("target_race_no", 1))
    _sync_race_keys_from_cache(venue, cur_r)

    # ループ内保存を廃止し、全12R終了後にまとめて1回だけ保存
    sync_all_draft_and_meta_to_github(
        venue=venue,
        race_date=race_date,
        target_race_no=cur_r,
        push_github=push_github_on_finish and (racelist_ok > 0 or result_ok > 0),
        guest_id=guest_id,
    )

    return racelist_ok, result_ok, logs


def fetch_available_exhibits_fast(
    venue: str,
    race_date: str,
    guest_id: Optional[str] = None,
    push_github_on_finish: bool = False,
) -> Tuple[int, List[str]]:
    """
    展示タイムが取得できる状態になっているレースのみを抽出し、
    ループ内保存を廃止して完了後に1回だけ保存する。
    """
    _, e_cache = _ensure_venue_motor_exhibit_cache(venue)
    ex_ok = 0
    logs: List[str] = []
    prog = st.progress(0.0, text=f"{venue}（{race_date}）公開中の展示タイムを確認中...")

    with requests.Session() as sess:
        for r_no in range(1, 13):
            html_before, diag_b = _fetch_official_html_with_diag(
                "beforeinfo", venue, race_date, r_no, session=sess, timeout_sec=3.5
            )
            p_ex = parse_beforeinfo_exhibits(html_before) if html_before else {}
            got_ex = False
            for b_no in range(1, 7):
                if p_ex.get(b_no):
                    e_cache[r_no][b_no] = p_ex[b_no]
                    st.session_state[exhibit_pick_key(venue, r_no, b_no)] = p_ex[b_no]
                    got_ex = True

            if got_ex:
                ex_ok += 1
                logs.append(f"{r_no}R:展示反映")
            else:
                logs.append(f"{r_no}R:未発表/対象外({diag_b})")

            prog.progress(r_no / 12.0, text=f"{venue} 展示タイム確認中（{r_no}/12R）")

    cur_r = int(st.session_state.get("target_race_no", 1))
    _sync_race_keys_from_cache(venue, cur_r)

    if ex_ok > 0:
        sync_all_draft_and_meta_to_github(
            venue=venue,
            race_date=race_date,
            target_race_no=cur_r,
            push_github=push_github_on_finish,
            guest_id=guest_id,
        )

    return ex_ok, logs


def fetch_and_apply_official_result_only(
    venue: str,
    race_date: str,
    race_no: int,
    guest_id: Optional[str] = None,
    push_github: bool = False,
) -> Tuple[bool, str]:
    safe_r = max(1, min(12, int(race_no)))
    html_result = _fetch_official_html("raceresult", venue, race_date, safe_r, timeout_sec=4.5)
    if not html_result:
        return False, f"公式サイトから {venue} {safe_r}R（{race_date}）の結果ページを取得できませんでした。"

    sanrentan_val = parse_raceresult_sanrentan(html_result)
    if not sanrentan_val:
        return False, f"{venue} {safe_r}R（{race_date}）の確定3連単が見つかりませんでした（未確定・未公開の可能性）。"

    res_cache = _ensure_race_results_cache(venue)
    col_name = COLUMNS[safe_r - 1]
    res_cache[col_name] = sanrentan_val
    st.session_state[f"race_{col_name}"] = sanrentan_val
    st.session_state[f"result_page_input_{venue}_{safe_r}"] = sanrentan_val

    ok_auto, msg_auto, _ = auto_save_race_result_to_past(
        venue=venue,
        race_date=race_date,
        race_no=safe_r,
        raw_result=sanrentan_val,
        guest_id=guest_id,
        push_github=push_github,
    )
    sync_all_draft_and_meta_to_github(
        venue=venue,
        race_date=race_date,
        target_race_no=safe_r,
        push_github=push_github,
        guest_id=guest_id,
    )

    detail = msg_auto or f"{safe_r}R（{sanrentan_val}）を反映しました。"
    return ok_auto, f"公式結果（{sanrentan_val}）を取得して反映しました。{detail}"


def _empty_12x6_map() -> Dict[str, Dict[str, str]]:
    return {
        str(r_no): {str(b_no): "" for b_no in range(1, 7)}
        for r_no in range(1, 13)
    }


def _normalize_12x6_map(raw_map: object) -> Dict[str, Dict[str, str]]:
    base = _empty_12x6_map()
    if not isinstance(raw_map, dict):
        return base
    for r_no in range(1, 13):
        r_key = str(r_no)
        raw_boats = raw_map.get(r_key) if isinstance(raw_map.get(r_key), dict) else raw_map.get(r_no)
        if isinstance(raw_boats, dict):
            for b_no in range(1, 7):
                b_key = str(b_no)
                val = raw_boats.get(b_key) if b_key in raw_boats else raw_boats.get(b_no, "")
                base[r_key][b_key] = str(val or "").strip()
    return base


def _empty_single_draft(default_date: str) -> Dict[str, object]:
    return {
        "date": default_date,
        "bulk_ranks": "",
        "races": {col: "" for col in COLUMNS},
        "motors": _empty_12x6_map(),
        "exhibits": _empty_12x6_map(),
        "winrates": _empty_12x6_map(),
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
    base["motors"] = _normalize_12x6_map(raw_obj.get("motors"))
    base["exhibits"] = _normalize_12x6_map(raw_obj.get("exhibits"))
    base["winrates"] = _normalize_12x6_map(raw_obj.get("winrates"))
    return base


def _load_all_drafts_store(
    pull_github: bool = True,
    guest_id: Optional[str] = None,
) -> Dict[str, Dict[str, object]]:
    local_draft_path, rel_draft_path = get_draft_paths(guest_id)
    raw_text = ""
    if pull_github:
        remote_text, _ = fetch_github_file_with_sha(rel_draft_path)
        if remote_text:
            raw_text = remote_text
            local_draft_path.parent.mkdir(parents=True, exist_ok=True)
            local_draft_path.write_text(raw_text, encoding="utf-8")

    if not raw_text and local_draft_path.exists():
        try:
            raw_text = local_draft_path.read_text(encoding="utf-8")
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


def load_venue_draft(
    venue: str,
    default_date: str,
    pull_github: bool = True,
    guest_id: Optional[str] = None,
) -> Dict[str, object]:
    store = _load_all_drafts_store(pull_github=pull_github, guest_id=guest_id)
    if venue in store:
        return _normalize_single_draft(store[venue], default_date)
    return _empty_single_draft(default_date)


def rank_pick_key(venue: str, race_no: int, boat_no: int) -> str:
    return f"rank_pick_{venue}_{race_no}R_{boat_no}号艇"


def light_rank_pick_key(venue: str, race_no: int, boat_no: int) -> str:
    return f"light_rank_{venue}_{race_no}R_{boat_no}艇"


def motor_num_key(venue: str, race_no: int, boat_no: int) -> str:
    return f"motor_no_{venue}_{race_no}R_{boat_no}号艇"


def exhibit_pick_key(venue: str, race_no: int, boat_no: int) -> str:
    return f"exhibit_time_{venue}_{race_no}R_{boat_no}号艇"


def winrate_num_key(venue: str, race_no: int, boat_no: int) -> str:
    return f"win_rate_{venue}_{race_no}R_{boat_no}号艇"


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


def _ensure_venue_motor_exhibit_cache(
    venue: str,
) -> Tuple[Dict[int, Dict[int, str]], Dict[int, Dict[int, str]]]:
    if "_motors_cache" not in st.session_state:
        st.session_state["_motors_cache"] = {}
    if "_exhibits_cache" not in st.session_state:
        st.session_state["_exhibits_cache"] = {}

    m_all: Dict[str, Dict[int, Dict[int, str]]] = st.session_state["_motors_cache"]
    e_all: Dict[str, Dict[int, Dict[int, str]]] = st.session_state["_exhibits_cache"]

    if venue not in m_all:
        m_all[venue] = {r_no: {b_no: "" for b_no in range(1, 7)} for r_no in range(1, 13)}
    if venue not in e_all:
        e_all[venue] = {r_no: {b_no: "" for b_no in range(1, 7)} for r_no in range(1, 13)}

    return m_all[venue], e_all[venue]


def _ensure_venue_winrate_cache(venue: str) -> Dict[int, Dict[int, str]]:
    if "_winrates_cache" not in st.session_state:
        st.session_state["_winrates_cache"] = {}
    w_all: Dict[str, Dict[int, Dict[int, str]]] = st.session_state["_winrates_cache"]
    if venue not in w_all:
        w_all[venue] = {r_no: {b_no: "" for b_no in range(1, 7)} for r_no in range(1, 13)}
    return w_all[venue]


def _sync_race_keys_from_cache(venue: str, race_no: int) -> None:
    v_cache = _ensure_venue_rank_cache(venue)
    r_map = v_cache.get(race_no, {b_no: "" for b_no in range(1, 7)})
    for b_no in range(1, 7):
        val = str(r_map.get(b_no, "")).strip().upper()
        if val not in RANK_CHOICES:
            val = ""
        st.session_state[rank_pick_key(venue, race_no, b_no)] = val
        st.session_state[light_rank_pick_key(venue, race_no, b_no)] = val

    m_cache, e_cache = _ensure_venue_motor_exhibit_cache(venue)
    w_cache = _ensure_venue_winrate_cache(venue)
    for b_no in range(1, 7):
        st.session_state[motor_num_key(venue, race_no, b_no)] = str(m_cache[race_no].get(b_no, ""))
        st.session_state[exhibit_pick_key(venue, race_no, b_no)] = str(e_cache[race_no].get(b_no, ""))
        st.session_state[winrate_num_key(venue, race_no, b_no)] = str(w_cache[race_no].get(b_no, ""))


def _cache_to_serialized_12x6(
    cache_12x6: Dict[int, Dict[int, str]],
) -> Dict[str, Dict[str, str]]:
    out: Dict[str, Dict[str, str]] = {}
    for r_no in range(1, 13):
        r_map = cache_12x6.get(r_no, {})
        out[str(r_no)] = {
            str(b_no): str(r_map.get(b_no, "")).strip()
            for b_no in range(1, 7)
        }
    return out


def _apply_serialized_12x6_to_cache(
    cache_12x6: Dict[int, Dict[int, str]],
    raw_map: Dict[str, Dict[str, str]],
) -> None:
    for r_no in range(1, 13):
        r_boats = raw_map.get(str(r_no), {})
        for b_no in range(1, 7):
            cache_12x6[r_no][b_no] = str(r_boats.get(str(b_no), "")).strip()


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
# ==================== [2/4 END] ====================


# ==================== [2/4 START] ====================
def _fetch_official_html_with_diag(
    page_type: str,
    venue: str,
    race_date: str,
    race_no: int,
    session: Optional[requests.Session] = None,
    timeout_sec: float = 4.5,
) -> Tuple[Optional[str], str]:
    jcd = VENUE_JCD_MAP.get(venue)
    if not jcd:
        return None, "会場コード不明"
    hd = re.sub(r"[^0-9]", "", str(race_date or ""))
    if len(hd) != 8:
        hd = pd.Timestamp.today().strftime("%Y%m%d")
    rno = max(1, min(12, int(race_no)))

    url = f"https://www.boatrace.jp/owpc/pc/race/{page_type}?rno={rno}&jcd={jcd}&hd={hd}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
        "Referer": "https://www.boatrace.jp/owpc/pc/race/index",
    }
    try:
        client = session if session is not None else requests
        resp = client.get(url, headers=headers, timeout=timeout_sec)
        if resp.status_code == 200 and resp.text:
            return resp.text, f"HTTP200({len(resp.text)}B)"
        return None, f"HTTP{resp.status_code}"
    except requests.Timeout:
        return None, "タイムアウト"
    except Exception as exc:
        return None, f"通信エラー:{type(exc).__name__}"


def _fetch_official_html(
    page_type: str,
    venue: str,
    race_date: str,
    race_no: int,
    session: Optional[requests.Session] = None,
    timeout_sec: float = 4.5,
) -> Optional[str]:
    html_txt, _ = _fetch_official_html_with_diag(
        page_type=page_type,
        venue=venue,
        race_date=race_date,
        race_no=race_no,
        session=session,
        timeout_sec=timeout_sec,
    )
    return html_txt


def get_active_venues_cached(race_date_str: str) -> List[str]:
    """日付が変わったときだけ公式 index を確認し、セッションに保持して無駄な通信を省く。"""
    ymd = re.sub(r"[^0-9]", "", str(race_date_str or ""))
    if len(ymd) != 8:
        return list(VENUES)

    cached_date = st.session_state.get("_active_venues_date")
    cached_list = st.session_state.get("_active_venues_list")
    if cached_date == ymd and isinstance(cached_list, list) and cached_list:
        return list(cached_list)

    url = f"https://www.boatrace.jp/owpc/pc/race/index?hd={ymd}"
    found: List[str] = []
    try:
        resp = requests.get(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
            },
            timeout=4.0,
        )
        if resp.status_code == 200 and resp.text:
            soup = BeautifulSoup(resp.text, "html.parser")
            for a_tag in soup.find_all("a", href=True):
                m = re.search(r"jcd=(\d{2})", a_tag["href"])
                if m:
                    v_name = JCD_TO_VENUE_MAP.get(m.group(1))
                    if v_name and v_name not in found:
                        found.append(v_name)
            if not found:
                page_text = soup.get_text(" ", strip=True)
                for v_name in VENUES:
                    if v_name in page_text and v_name not in found:
                        found.append(v_name)
    except Exception:
        found = []

    result_list = found if found else list(VENUES)
    st.session_state["_active_venues_date"] = ymd
    st.session_state["_active_venues_list"] = result_list
    return list(result_list)


def _extract_6_boat_tbodies(html_text: str) -> List[object]:
    soup = BeautifulSoup(html_text, "html.parser")
    boat_tbodies: Dict[int, object] = {}

    for tb in soup.select("div.table1 table tbody"):
        trs = tb.find_all("tr")
        if len(trs) < 2:
            continue
        first_tr_tds = trs[0].find_all("td")
        found_boat: Optional[int] = None
        for td in first_tr_tds[:2]:
            txt = td.get_text(strip=True)
            if txt in {"1", "2", "3", "4", "5", "6"}:
                found_boat = int(txt)
                break

        if found_boat is not None and found_boat not in boat_tbodies:
            boat_tbodies[found_boat] = tb

    if len(boat_tbodies) == 6:
        return [boat_tbodies[b] for b in range(1, 7)]

    candidates = [
        tb for tb in soup.select("div.table1 table tbody")
        if len(tb.find_all("tr")) >= 2 and len(tb.find_all("td")) >= 6
    ]
    if len(candidates) >= 6:
        return candidates[:6]

    return soup.find_all("tbody")[:6]


def parse_racelist_winrate_rank_and_motor2ren(
    html_text: str,
) -> Tuple[Dict[int, str], Dict[int, str], Dict[int, str]]:
    """
    出走表（racelist）から 1〜6号艇の
    (全国勝率, ランク, モーター2連率) を抽出する。
    """
    winrates: Dict[int, str] = {b: "" for b in range(1, 7)}
    ranks: Dict[int, str] = {b: "" for b in range(1, 7)}
    motor_2ren: Dict[int, str] = {b: "" for b in range(1, 7)}
    if not html_text:
        return winrates, ranks, motor_2ren

    tbodies = _extract_6_boat_tbodies(html_text)
    for idx in range(min(6, len(tbodies))):
        boat_no = idx + 1
        tb = tbodies[idx]
        text_block = tb.get_text(" ", strip=True)

        # 1) ランク（A1 / A2 / B1 / B2）
        m_rank = re.search(r"\b(A1|A2|B1|B2)\b", text_block)
        if m_rank:
            ranks[boat_no] = m_rank.group(1).upper()

        after_rank = re.split(r"\b(?:A1|A2|B1|B2)\b", text_block, maxsplit=1)
        tail = after_rank[1] if len(after_rank) > 1 else text_block

        # 2) 全国勝率（通常 1.00〜9.99 の小数第2位）
        wr_matches = re.findall(r"\b([1-9]\.[0-9]{2})\b", tail)
        if wr_matches:
            winrates[boat_no] = wr_matches[0]
        else:
            all_dec = re.findall(r"\b([1-9]\.[0-9]{2})\b", text_block)
            if all_dec:
                winrates[boat_no] = all_dec[0]

        # 3) モーター2連率（xx.xx% または 2連率欄の小数第2位）
        pct_matches = re.findall(r"\b(\d{1,3}\.\d{2})\s*%", tail)
        found_m2 = False
        for cand in pct_matches:
            val = float(cand)
            if 0.0 <= val <= 100.0:
                motor_2ren[boat_no] = f"{val:.2f}"
                found_m2 = True
                break

        if not found_m2:
            two_dec_tail = re.findall(r"\b([1-9]\.[0-9]{2}|[1-8][0-9]\.[0-9]{2})\b", tail)
            if len(two_dec_tail) >= 2:
                val = float(two_dec_tail[1])
                if 5.0 <= val <= 90.0:
                    motor_2ren[boat_no] = f"{val:.2f}"

    return winrates, ranks, motor_2ren


def parse_beforeinfo_exhibits(html_text: str) -> Dict[int, str]:
    exhibits: Dict[int, str] = {b: "" for b in range(1, 7)}
    if not html_text:
        return exhibits

    tbodies = _extract_6_boat_tbodies(html_text)
    for idx in range(min(6, len(tbodies))):
        boat_no = idx + 1
        tb = tbodies[idx]

        tds = tb.find_all("td")
        found_ex = ""
        for td in reversed(tds):
            c_txt = td.get_text(" ", strip=True)
            m_ex = re.search(r"\b([67]\.[0-9]{2})\b", c_txt)
            if m_ex:
                found_ex = m_ex.group(1)
                break

        if not found_ex:
            text_block = tb.get_text(" ", strip=True)
            matches = re.findall(r"\b([67]\.[0-9]{2})\b", text_block)
            if matches:
                found_ex = matches[-1]

        exhibits[boat_no] = found_ex

    return exhibits


def parse_raceresult_sanrentan(html_text: str) -> str:
    if not html_text:
        return ""

    soup = BeautifulSoup(html_text, "html.parser")
    for sel in [
        "table.is-w495",
        "div.table1 table",
        "table",
    ]:
        for tbl in soup.select(sel):
            t_text = tbl.get_text(" ", strip=True)
            if "3連単" in t_text or "着" in t_text:
                m_dash = re.search(r"\b([1-6])\s*[-－–—=＝]\s*([1-6])\s*[-－–—=＝]\s*([1-6])\b", t_text)
                if m_dash:
                    b1, b2, b3 = m_dash.group(1), m_dash.group(2), m_dash.group(3)
                    if len({b1, b2, b3}) == 3:
                        norm = normalize_sanrentan(f"{b1}-{b2}-{b3}")
                        if norm:
                            return norm

    full_text = soup.get_text(" ", strip=True)
    m_full = re.search(r"3連単[^1-6]{0,30}([1-6])\s*[-－–—=＝]\s*([1-6])\s*[-－–—=＝]\s*([1-6])", full_text)
    if m_full:
        b1, b2, b3 = m_full.group(1), m_full.group(2), m_full.group(3)
        if len({b1, b2, b3}) == 3:
            norm = normalize_sanrentan(f"{b1}-{b2}-{b3}")
            if norm:
                return norm

    return ""


def fetch_all_12r_bulk_fast(
    venue: str,
    race_date: str,
    guest_id: Optional[str] = None,
    push_github_on_finish: bool = False,
) -> Tuple[int, int, List[str]]:
    """
    全12Rの「全国勝率・ランク・モーター2連率」と「確定済みの3連単結果」を一括取得する。
    高速化のためループ内のドラフト保存・GitHub同期は廃止し、完了後に1回だけ保存する。
    """
    r_cache = _ensure_venue_rank_cache(venue)
    m_cache, _ = _ensure_venue_motor_exhibit_cache(venue)  # モーター2連率を m_cache に格納
    w_cache = _ensure_venue_winrate_cache(venue)
    res_cache = _ensure_race_results_cache(venue)

    racelist_ok = 0
    result_ok = 0
    logs: List[str] = []

    prog = st.progress(0.0, text=f"{venue}（{race_date}）全12Rデータを一括取得中...")

    with requests.Session() as sess:
        for r_no in range(1, 13):
            html_list, diag_list = _fetch_official_html_with_diag(
                "racelist", venue, race_date, r_no, session=sess, timeout_sec=4.0
            )
            got_list = False
            if html_list:
                p_wr, p_rk, p_m2 = parse_racelist_winrate_rank_and_motor2ren(html_list)
                for b_no in range(1, 7):
                    if p_rk.get(b_no):
                        r_cache[r_no][b_no] = p_rk[b_no]
                        st.session_state[rank_pick_key(venue, r_no, b_no)] = p_rk[b_no]
                        st.session_state[light_rank_pick_key(venue, r_no, b_no)] = p_rk[b_no]
                        got_list = True
                    if p_wr.get(b_no):
                        w_cache[r_no][b_no] = p_wr[b_no]
                        st.session_state[winrate_num_key(venue, r_no, b_no)] = p_wr[b_no]
                        got_list = True
                    if p_m2.get(b_no):
                        m_cache[r_no][b_no] = p_m2[b_no]
                        st.session_state[motor_num_key(venue, r_no, b_no)] = p_m2[b_no]
                        got_list = True

            if got_list:
                racelist_ok += 1

            # 確定結果の確認（raceresult）
            html_res, _ = _fetch_official_html_with_diag(
                "raceresult", venue, race_date, r_no, session=sess, timeout_sec=3.5
            )
            sanrentan_val = parse_raceresult_sanrentan(html_res) if html_res else ""
            col_name = COLUMNS[r_no - 1]
            if sanrentan_val:
                res_cache[col_name] = sanrentan_val
                st.session_state[f"race_{col_name}"] = sanrentan_val
                st.session_state[f"result_page_input_{venue}_{r_no}"] = sanrentan_val
                result_ok += 1
                logs.append(f"{r_no}R:出走{'OK' if got_list else diag_list}/結果({sanrentan_val})")
            else:
                logs.append(f"{r_no}R:出走{'OK' if got_list else diag_list}/結果なし")

            prog.progress(r_no / 12.0, text=f"{venue} 全12R取得中（{r_no}/12R完了）")

    st.session_state["bulk_ranks_text"] = cache_to_draft_bulk_text(venue)
    cur_r = int(st.session_state.get("target_race_no", 1))
    _sync_race_keys_from_cache(venue, cur_r)

    # ループ内保存を廃止し、全12R終了後にまとめて1回だけ保存
    sync_all_draft_and_meta_to_github(
        venue=venue,
        race_date=race_date,
        target_race_no=cur_r,
        push_github=push_github_on_finish and (racelist_ok > 0 or result_ok > 0),
        guest_id=guest_id,
    )

    return racelist_ok, result_ok, logs


def fetch_available_exhibits_fast(
    venue: str,
    race_date: str,
    guest_id: Optional[str] = None,
    push_github_on_finish: bool = False,
) -> Tuple[int, List[str]]:
    """
    展示タイムが取得できる状態になっているレースのみを抽出し、
    ループ内保存を廃止して完了後に1回だけ保存する。
    """
    _, e_cache = _ensure_venue_motor_exhibit_cache(venue)
    ex_ok = 0
    logs: List[str] = []
    prog = st.progress(0.0, text=f"{venue}（{race_date}）公開中の展示タイムを確認中...")

    with requests.Session() as sess:
        for r_no in range(1, 13):
            html_before, diag_b = _fetch_official_html_with_diag(
                "beforeinfo", venue, race_date, r_no, session=sess, timeout_sec=3.5
            )
            p_ex = parse_beforeinfo_exhibits(html_before) if html_before else {}
            got_ex = False
            for b_no in range(1, 7):
                if p_ex.get(b_no):
                    e_cache[r_no][b_no] = p_ex[b_no]
                    st.session_state[exhibit_pick_key(venue, r_no, b_no)] = p_ex[b_no]
                    got_ex = True

            if got_ex:
                ex_ok += 1
                logs.append(f"{r_no}R:展示反映")
            else:
                logs.append(f"{r_no}R:未発表/対象外({diag_b})")

            prog.progress(r_no / 12.0, text=f"{venue} 展示タイム確認中（{r_no}/12R）")

    cur_r = int(st.session_state.get("target_race_no", 1))
    _sync_race_keys_from_cache(venue, cur_r)

    if ex_ok > 0:
        sync_all_draft_and_meta_to_github(
            venue=venue,
            race_date=race_date,
            target_race_no=cur_r,
            push_github=push_github_on_finish,
            guest_id=guest_id,
        )

    return ex_ok, logs


def fetch_and_apply_official_result_only(
    venue: str,
    race_date: str,
    race_no: int,
    guest_id: Optional[str] = None,
    push_github: bool = False,
) -> Tuple[bool, str]:
    safe_r = max(1, min(12, int(race_no)))
    html_result = _fetch_official_html("raceresult", venue, race_date, safe_r, timeout_sec=4.5)
    if not html_result:
        return False, f"公式サイトから {venue} {safe_r}R（{race_date}）の結果ページを取得できませんでした。"

    sanrentan_val = parse_raceresult_sanrentan(html_result)
    if not sanrentan_val:
        return False, f"{venue} {safe_r}R（{race_date}）の確定3連単が見つかりませんでした（未確定・未公開の可能性）。"

    res_cache = _ensure_race_results_cache(venue)
    col_name = COLUMNS[safe_r - 1]
    res_cache[col_name] = sanrentan_val
    st.session_state[f"race_{col_name}"] = sanrentan_val
    st.session_state[f"result_page_input_{venue}_{safe_r}"] = sanrentan_val

    ok_auto, msg_auto, _ = auto_save_race_result_to_past(
        venue=venue,
        race_date=race_date,
        race_no=safe_r,
        raw_result=sanrentan_val,
        guest_id=guest_id,
        push_github=push_github,
    )
    sync_all_draft_and_meta_to_github(
        venue=venue,
        race_date=race_date,
        target_race_no=safe_r,
        push_github=push_github,
        guest_id=guest_id,
    )

    detail = msg_auto or f"{safe_r}R（{sanrentan_val}）を反映しました。"
    return ok_auto, f"公式結果（{sanrentan_val}）を取得して反映しました。{detail}"


def _empty_12x6_map() -> Dict[str, Dict[str, str]]:
    return {
        str(r_no): {str(b_no): "" for b_no in range(1, 7)}
        for r_no in range(1, 13)
    }


def _normalize_12x6_map(raw_map: object) -> Dict[str, Dict[str, str]]:
    base = _empty_12x6_map()
    if not isinstance(raw_map, dict):
        return base
    for r_no in range(1, 13):
        r_key = str(r_no)
        raw_boats = raw_map.get(r_key) if isinstance(raw_map.get(r_key), dict) else raw_map.get(r_no)
        if isinstance(raw_boats, dict):
            for b_no in range(1, 7):
                b_key = str(b_no)
                val = raw_boats.get(b_key) if b_key in raw_boats else raw_boats.get(b_no, "")
                base[r_key][b_key] = str(val or "").strip()
    return base


def _empty_single_draft(default_date: str) -> Dict[str, object]:
    return {
        "date": default_date,
        "bulk_ranks": "",
        "races": {col: "" for col in COLUMNS},
        "motors": _empty_12x6_map(),
        "exhibits": _empty_12x6_map(),
        "winrates": _empty_12x6_map(),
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
    base["motors"] = _normalize_12x6_map(raw_obj.get("motors"))
    base["exhibits"] = _normalize_12x6_map(raw_obj.get("exhibits"))
    base["winrates"] = _normalize_12x6_map(raw_obj.get("winrates"))
    return base


def _load_all_drafts_store(
    pull_github: bool = True,
    guest_id: Optional[str] = None,
) -> Dict[str, Dict[str, object]]:
    local_draft_path, rel_draft_path = get_draft_paths(guest_id)
    raw_text = ""
    if pull_github:
        remote_text, _ = fetch_github_file_with_sha(rel_draft_path)
        if remote_text:
            raw_text = remote_text
            local_draft_path.parent.mkdir(parents=True, exist_ok=True)
            local_draft_path.write_text(raw_text, encoding="utf-8")

    if not raw_text and local_draft_path.exists():
        try:
            raw_text = local_draft_path.read_text(encoding="utf-8")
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


def load_venue_draft(
    venue: str,
    default_date: str,
    pull_github: bool = True,
    guest_id: Optional[str] = None,
) -> Dict[str, object]:
    store = _load_all_drafts_store(pull_github=pull_github, guest_id=guest_id)
    if venue in store:
        return _normalize_single_draft(store[venue], default_date)
    return _empty_single_draft(default_date)


def rank_pick_key(venue: str, race_no: int, boat_no: int) -> str:
    return f"rank_pick_{venue}_{race_no}R_{boat_no}号艇"


def light_rank_pick_key(venue: str, race_no: int, boat_no: int) -> str:
    return f"light_rank_{venue}_{race_no}R_{boat_no}艇"


def motor_num_key(venue: str, race_no: int, boat_no: int) -> str:
    return f"motor_no_{venue}_{race_no}R_{boat_no}号艇"


def exhibit_pick_key(venue: str, race_no: int, boat_no: int) -> str:
    return f"exhibit_time_{venue}_{race_no}R_{boat_no}号艇"


def winrate_num_key(venue: str, race_no: int, boat_no: int) -> str:
    return f"win_rate_{venue}_{race_no}R_{boat_no}号艇"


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


def _ensure_venue_motor_exhibit_cache(
    venue: str,
) -> Tuple[Dict[int, Dict[int, str]], Dict[int, Dict[int, str]]]:
    if "_motors_cache" not in st.session_state:
        st.session_state["_motors_cache"] = {}
    if "_exhibits_cache" not in st.session_state:
        st.session_state["_exhibits_cache"] = {}

    m_all: Dict[str, Dict[int, Dict[int, str]]] = st.session_state["_motors_cache"]
    e_all: Dict[str, Dict[int, Dict[int, str]]] = st.session_state["_exhibits_cache"]

    if venue not in m_all:
        m_all[venue] = {r_no: {b_no: "" for b_no in range(1, 7)} for r_no in range(1, 13)}
    if venue not in e_all:
        e_all[venue] = {r_no: {b_no: "" for b_no in range(1, 7)} for r_no in range(1, 13)}

    return m_all[venue], e_all[venue]


def _ensure_venue_winrate_cache(venue: str) -> Dict[int, Dict[int, str]]:
    if "_winrates_cache" not in st.session_state:
        st.session_state["_winrates_cache"] = {}
    w_all: Dict[str, Dict[int, Dict[int, str]]] = st.session_state["_winrates_cache"]
    if venue not in w_all:
        w_all[venue] = {r_no: {b_no: "" for b_no in range(1, 7)} for r_no in range(1, 13)}
    return w_all[venue]


def _sync_race_keys_from_cache(venue: str, race_no: int) -> None:
    v_cache = _ensure_venue_rank_cache(venue)
    r_map = v_cache.get(race_no, {b_no: "" for b_no in range(1, 7)})
    for b_no in range(1, 7):
        val = str(r_map.get(b_no, "")).strip().upper()
        if val not in RANK_CHOICES:
            val = ""
        st.session_state[rank_pick_key(venue, race_no, b_no)] = val
        st.session_state[light_rank_pick_key(venue, race_no, b_no)] = val

    m_cache, e_cache = _ensure_venue_motor_exhibit_cache(venue)
    w_cache = _ensure_venue_winrate_cache(venue)
    for b_no in range(1, 7):
        st.session_state[motor_num_key(venue, race_no, b_no)] = str(m_cache[race_no].get(b_no, ""))
        st.session_state[exhibit_pick_key(venue, race_no, b_no)] = str(e_cache[race_no].get(b_no, ""))
        st.session_state[winrate_num_key(venue, race_no, b_no)] = str(w_cache[race_no].get(b_no, ""))


def _cache_to_serialized_12x6(
    cache_12x6: Dict[int, Dict[int, str]],
) -> Dict[str, Dict[str, str]]:
    out: Dict[str, Dict[str, str]] = {}
    for r_no in range(1, 13):
        r_map = cache_12x6.get(r_no, {})
        out[str(r_no)] = {
            str(b_no): str(r_map.get(b_no, "")).strip()
            for b_no in range(1, 7)
        }
    return out


def _apply_serialized_12x6_to_cache(
    cache_12x6: Dict[int, Dict[int, str]],
    raw_map: Dict[str, Dict[str, str]],
) -> None:
    for r_no in range(1, 13):
        r_boats = raw_map.get(str(r_no), {})
        for b_no in range(1, 7):
            cache_12x6[r_no][b_no] = str(r_boats.get(str(b_no), "")).strip()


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
# ==================== [2/4 END] ====================


# ==================== [3/4 START] ====================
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


def _parse_float_or_none(val: object) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip().replace("％", "").replace("%", "").replace("秒", "")
    if not s:
        return None
    try:
        num = float(s)
        return None if pd.isna(num) else num
    except Exception:
        return None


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
    race_motor2ren: Optional[Dict[str, Optional[float]]] = None,
    race_exhibits: Optional[Dict[str, Optional[float]]] = None,
    race_winrates: Optional[Dict[str, Optional[float]]] = None,
    w_winrate: float = 3.0,
    w_rank: float = 2.0,
    w_lane: float = 2.0,
    w_motor2ren: float = 1.0,
    w_exhibit: float = 1.0,
    w_flow: float = 1.0,
) -> Tuple[List[Dict[str, object]], List[Dict[str, object]], List[Dict[str, object]]]:
    # 枠順（割合 2 / 全体10）
    lane_norm_map: Dict[str, float] = {
        "1": 1.00,
        "2": 0.72,
        "3": 0.55,
        "4": 0.42,
        "5": 0.28,
        "6": 0.18,
    }

    # 全国勝率（割合 3 / 全体10）
    win_norm_map: Dict[str, float] = {str(b): 0.30 for b in range(1, 7)}
    if race_winrates:
        valid_wrs = [v for v in race_winrates.values() if v is not None and 0.5 <= v <= 10.0]
        if valid_wrs:
            min_wr = min(valid_wrs)
            max_wr = max(valid_wrs)
            span_wr = max_wr - min_wr
            for b_str, wr in race_winrates.items():
                if wr is not None and 0.5 <= wr <= 10.0:
                    if span_wr > 0.05:
                        win_norm_map[b_str] = max(0.05, min(1.0, (wr - min_wr) / span_wr))
                    else:
                        win_norm_map[b_str] = max(0.05, min(1.0, (wr - 2.0) / 6.5))

    # ランク（割合 2 / 全体10）
    rank_norm_map: Dict[str, float] = {str(b): 0.30 for b in range(1, 7)}
    race_ranks = get_race_rank_map(parsed_race_ranks or [], target_race_idx)
    rank_val_map = {"A1": 1.0, "A2": 0.68, "B1": 0.36, "B2": 0.10}
    for b_str, rk_code in race_ranks.items():
        if rk_code in rank_val_map:
            rank_norm_map[b_str] = rank_val_map[rk_code]

    # モーター2連率（割合 1 / 全体10）
    motor_norm_map: Dict[str, float] = {str(b): 0.30 for b in range(1, 7)}
    if race_motor2ren:
        valid_m2 = [v for v in race_motor2ren.values() if v is not None and 0.0 <= v <= 100.0]
        if valid_m2:
            min_m2 = min(valid_m2)
            max_m2 = max(valid_m2)
            span_m2 = max_m2 - min_m2
            for b_str, m2_val in race_motor2ren.items():
                if m2_val is not None and 0.0 <= m2_val <= 100.0:
                    if span_m2 > 0.5:
                        motor_norm_map[b_str] = max(0.05, min(1.0, (m2_val - min_m2) / span_m2))
                    else:
                        motor_norm_map[b_str] = max(0.05, min(1.0, m2_val / 70.0))

    # 展示タイム（割合 1 / 全体10）
    exhibit_norm_map: Dict[str, float] = {str(b): 0.30 for b in range(1, 7)}
    if race_exhibits:
        valid_ex = [v for v in race_exhibits.values() if v is not None and 6.0 <= v <= 7.5]
        if valid_ex:
            best_ex = min(valid_ex)
            for b_str, e_val in race_exhibits.items():
                if e_val is not None and 6.0 <= e_val <= 7.5:
                    gap = max(0.0, e_val - best_ex)
                    exhibit_norm_map[b_str] = max(0.05, min(1.0, 1.0 - (gap / 0.20)))

    # これまでのレースの流れ（割合 1 / 全体10）
    flow_raw_map: Dict[str, float] = {str(b): 0.0 for b in range(1, 7)}
    rate3_map: Dict[str, float] = {}
    for _, r in stats_df.iterrows():
        b_num = int(str(r["艇番"]).replace("号艇", ""))
        b_key = str(b_num)
        flow_raw_map[b_key] += float(r["1着"]) * 3.0 + float(r["2着"]) * 1.8 + float(r["3着"]) * 1.0
        rate3_map[b_key] = float(r.get("3連率(%)", 0.0))

    for raw in race_inputs:
        c = normalize_sanrentan(raw)
        if c:
            b1, b2, b3 = c.split("-")
            flow_raw_map[b1] += 2.0
            flow_raw_map[b2] += 1.2
            flow_raw_map[b3] += 0.6

    max_flow = max(flow_raw_map.values()) if flow_raw_map else 0.0
    flow_norm_map: Dict[str, float] = {
        b_key: (val / max_flow) if max_flow > 0 else 0.30
        for b_key, val in flow_raw_map.items()
    }

    score_map: Dict[str, float] = {}
    for b_num in range(1, 7):
        b_key = str(b_num)
        total_10 = (
            win_norm_map[b_key] * w_winrate
            + rank_norm_map[b_key] * w_rank
            + lane_norm_map[b_key] * w_lane
            + motor_norm_map[b_key] * w_motor2ren
            + exhibit_norm_map[b_key] * w_exhibit
            + flow_norm_map[b_key] * w_flow
        )
        score_map[b_key] = max(0.1, round(total_10, 4))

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
                fav_score = round(prob_score + past_hits * 1.2, 2)

                ranks_3 = [
                    race_ranks.get(b1, ""),
                    race_ranks.get(b2, ""),
                    race_ranks.get(b3, ""),
                ]
                b_cnt = sum(1 for rk in ranks_3 if rk in ("B1", "B2"))
                a_cnt = sum(1 for rk in ranks_3 if rk in ("A1", "A2"))
                outer_cnt = sum(1 for b_x in (b1, b2, b3) if b_x in ("4", "5", "6"))

                mid_bonus = (
                    max(0.0, 3.0 - abs(past_hits - 1) * 1.0)
                    + (a_cnt * 0.5)
                    + (b_cnt * 0.7)
                    + (outer_cnt * 0.5)
                )
                mid_score = round(prob_score * 0.7 + mid_bonus, 2)

                hole_bonus = (
                    max(0.0, 6.5 - past_hits * 1.8)
                    + b_cnt * 1.6
                    + outer_cnt * 1.4
                )
                hole_score = round(prob_score * 0.4 + hole_bonus, 2)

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
                    "中穴スコア": mid_score,
                    "穴スコア": hole_score,
                    "平均3連率(%)": avg_rate3,
                })

    fav_sorted = sorted(candidates, key=lambda x: x["本命スコア"], reverse=True)
    fav_picked = fav_sorted[:3]
    fav_combos = {item["3連単"] for item in fav_picked}
    favorites = [
        {
            "順位": i + 1,
            "3連単": item["3連単"],
            "ランク": item["ランク"],
            "平均3連率(%)": item["平均3連率(%)"],
        }
        for i, item in enumerate(fav_picked)
    ]

    mid_pool = [item for item in fav_sorted[3:24] if item["3連単"] not in fav_combos]
    mid_sorted = sorted(mid_pool, key=lambda x: x["中穴スコア"], reverse=True)
    mid_picked = mid_sorted[:3]
    mid_combos = {item["3連単"] for item in mid_picked}
    mid_horses = [
        {
            "候補": i + 1,
            "3連単": item["3連単"],
            "ランク": item["ランク"],
            "平均3連率(%)": item["平均3連率(%)"],
        }
        for i, item in enumerate(mid_picked)
    ]

    hole_pool = [
        item for item in fav_sorted[3:60]
        if item["3連単"] not in fav_combos and item["3連単"] not in mid_combos
    ]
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
    return favorites, mid_horses, dark_horses


def judge_race_hit(
    actual_raw: str,
    favorites: List[Dict[str, object]],
    mid_horses: List[Dict[str, object]],
    dark_horses: List[Dict[str, object]],
) -> Dict[str, object]:
    actual_combo = normalize_sanrentan(actual_raw)
    if not actual_combo:
        return {
            "status": "pending",
            "actual": "",
            "fav_exact": [],
            "mid_exact": [],
            "hole_exact": [],
            "fav_trio": [],
            "mid_trio": [],
            "hole_trio": [],
        }

    actual_set = set(actual_combo.split("-"))

    fav_exact = [str(row["3連単"]) for row in favorites if str(row.get("3連単", "")) == actual_combo]
    mid_exact = [str(row["3連単"]) for row in mid_horses if str(row.get("3連単", "")) == actual_combo]
    hole_exact = [str(row["3連単"]) for row in dark_horses if str(row.get("3連単", "")) == actual_combo]

    fav_trio = [
        str(row["3連単"]) for row in favorites
        if str(row.get("3連単", "")) != actual_combo and set(str(row.get("3連単", "")).split("-")) == actual_set
    ]
    mid_trio = [
        str(row["3連単"]) for row in mid_horses
        if str(row.get("3連単", "")) != actual_combo and set(str(row.get("3連単", "")).split("-")) == actual_set
    ]
    hole_trio = [
        str(row["3連単"]) for row in dark_horses
        if str(row.get("3連単", "")) != actual_combo and set(str(row.get("3連単", "")).split("-")) == actual_set
    ]

    return {
        "status": "judged",
        "actual": actual_combo,
        "fav_exact": fav_exact,
        "mid_exact": mid_exact,
        "hole_exact": hole_exact,
        "fav_trio": fav_trio,
        "mid_trio": mid_trio,
        "hole_trio": hole_trio,
    }


def _get_race_motor2ren_dict(venue: str, race_no: int) -> Dict[str, Optional[float]]:
    m_cache, _ = _ensure_venue_motor_exhibit_cache(venue)
    r_map = m_cache.get(race_no, {})
    return {str(b_no): _parse_float_or_none(r_map.get(b_no, "")) for b_no in range(1, 7)}


def _get_race_exhibits_dict(venue: str, race_no: int) -> Dict[str, Optional[float]]:
    _, e_cache = _ensure_venue_motor_exhibit_cache(venue)
    r_map = e_cache.get(race_no, {})
    return {str(b_no): _parse_float_or_none(r_map.get(b_no, "")) for b_no in range(1, 7)}


def _get_race_winrates_dict(venue: str, race_no: int) -> Dict[str, Optional[float]]:
    w_cache = _ensure_venue_winrate_cache(venue)
    r_map = w_cache.get(race_no, {})
    return {str(b_no): _parse_float_or_none(r_map.get(b_no, "")) for b_no in range(1, 7)}


def build_hit_summary_df(
    venue: str,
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

        r_no = r_idx + 1
        fav_r, mid_r, hole_r = predict_sanrentan(
            stats_df=stats_df,
            combo_cnt=combo_cnt,
            race_inputs=race_inputs,
            parsed_race_ranks=parsed_race_ranks,
            target_race_idx=r_idx,
            race_motor2ren=_get_race_motor2ren_dict(venue, r_no),
            race_exhibits=_get_race_exhibits_dict(venue, r_no),
            race_winrates=_get_race_winrates_dict(venue, r_no),
        )
        hit = judge_race_hit(norm_actual, fav_r, mid_r, hole_r)

        fav_ex = hit["fav_exact"]  # type: ignore[assignment]
        mid_ex = hit["mid_exact"]  # type: ignore[assignment]
        hole_ex = hit["hole_exact"]  # type: ignore[assignment]
        fav_tr = hit["fav_trio"]  # type: ignore[assignment]
        mid_tr = hit["mid_trio"]  # type: ignore[assignment]
        hole_tr = hit["hole_trio"]  # type: ignore[assignment]

        if fav_ex or mid_ex or hole_ex:
            tags = []
            if fav_ex:
                tags.append(f"本命({', '.join(fav_ex)})")
            if mid_ex:
                tags.append(f"中穴({', '.join(mid_ex)})")
            if hole_ex:
                tags.append(f"大穴({', '.join(hole_ex)})")
            verdict = "🎉 3連単的中：" + " / ".join(tags)
        elif fav_tr or mid_tr or hole_tr:
            trio_tags = []
            if fav_tr:
                trio_tags.append(f"本命({', '.join(fav_tr)})")
            if mid_tr:
                trio_tags.append(f"中穴({', '.join(mid_tr)})")
            if hole_tr:
                trio_tags.append(f"大穴({', '.join(hole_tr)})")
            verdict = "✨ 同3艇あり：" + " / ".join(trio_tags)
        else:
            verdict = "❌ 不的中"

        summary_rows.append({
            "レース": f"{r_no}R",
            "結果": norm_actual,
            "判定": verdict,
        })

    if not summary_rows:
        return pd.DataFrame(columns=["レース", "結果", "判定"])
    return pd.DataFrame(summary_rows)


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

    @media (max-width: 640px) {
        div[data-testid="stHorizontalBlock"] {
            flex-direction: row !important;
            flex-wrap: nowrap !important;
            gap: 6px !important;
            align-items: stretch !important;
        }
        div[data-testid="stHorizontalBlock"] > div[data-testid="stColumn"],
        div[data-testid="stHorizontalBlock"] > div[data-testid="column"] {
            flex: 1 1 0% !important;
            width: 0 !important;
            min-width: 0 !important;
        }

        div[data-testid="stHorizontalBlock"]:has(> div:nth-child(4):last-child) {
            flex-wrap: wrap !important;
            gap: 6px !important;
        }
        div[data-testid="stHorizontalBlock"]:has(> div:nth-child(4):last-child) > div[data-testid="stColumn"],
        div[data-testid="stHorizontalBlock"]:has(> div:nth-child(4):last-child) > div[data-testid="column"] {
            flex: 0 0 calc(50% - 3px) !important;
            width: calc(50% - 3px) !important;
            min-width: calc(50% - 3px) !important;
        }

        div[data-testid="stHorizontalBlock"] button[kind="secondary"],
        div[data-testid="stHorizontalBlock"] button[kind="primary"] {
            padding: 6px 4px !important;
            font-size: 0.78rem !important;
            min-height: 40px !important;
            white-space: nowrap !important;
            overflow: hidden !important;
            text-overflow: ellipsis !important;
        }
        div[data-testid="stHorizontalBlock"] [data-baseweb="select"] > div {
            padding-left: 6px !important;
            padding-right: 4px !important;
            font-size: 0.85rem !important;
        }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

components.html(
    """
    <script>
    (function() {
        const doc = window.parent && window.parent.document ? window.parent.document : document;

        function applyNumericInputMode() {
            const inputs = doc.querySelectorAll('input[type="text"]');
            inputs.forEach((inp) => {
                const ph = (inp.getAttribute("placeholder") || "").trim();
                const aria = (inp.getAttribute("aria-label") || "").trim();

                const isRaceResult =
                    ph.includes("1-2-3") ||
                    ph.includes("2-4-1") ||
                    /^R(1[0-2]|[1-9])$/i.test(aria) ||
                    aria.includes("確定結果（3連単）");

                const isNumericField =
                    aria.includes("2連率") ||
                    aria.includes("展示") ||
                    aria.includes("勝率") ||
                    ph.includes("6.72") ||
                    ph.includes("42.50");

                if (isRaceResult || isNumericField) {
                    if (inp.getAttribute("inputmode") !== "decimal") {
                        inp.setAttribute("inputmode", "decimal");
                    }
                }
            });
        }

        applyNumericInputMode();

        const observer = new MutationObserver(() => {
            applyNumericInputMode();
        });
        observer.observe(doc.body, { childList: true, subtree: true });
    })();
    </script>
    """,
    height=0,
)

default_today = pd.Timestamp.today().strftime("%Y-%m-%d")


def get_query_guest_id() -> str:
    try:
        raw = st.query_params.get("guest", "")
        if isinstance(raw, list):
            raw = raw[0] if raw else ""
        return sanitize_guest_id(str(raw or ""))
    except Exception:
        return ""


def set_query_guest_id(guest_id: str) -> None:
    gid = sanitize_guest_id(guest_id)
    try:
        if gid:
            st.query_params["guest"] = gid
        elif "guest" in st.query_params:
            del st.query_params["guest"]
    except Exception:
        pass


if "_guest_init_done" not in st.session_state:
    st.session_state["_guest_init_done"] = True
    url_gid = get_query_guest_id()
    default_gid = url_gid if url_gid else "yoko"
    st.session_state["guest_id"] = default_gid
    set_query_guest_id(default_gid)
    st.session_state["github_write_enabled"] = False
    st.session_state["auto_github_push"] = False


def is_guest_mode() -> bool:
    return not bool(st.session_state.get("github_write_enabled", False))


def can_write_github_target() -> bool:
    if not is_guest_mode():
        return True
    return bool(get_active_guest_id())


def is_auto_github_push_enabled() -> bool:
    return bool(st.session_state.get("auto_github_push", False)) and can_write_github_target()


if "selected_venue" not in st.session_state:
    st.session_state["selected_venue"] = "常滑"
if "race_date" not in st.session_state:
    st.session_state["race_date"] = default_today
if "target_race_no" not in st.session_state:
    st.session_state["target_race_no"] = 1
if "bulk_ranks_text" not in st.session_state:
    st.session_state["bulk_ranks_text"] = ""
if "active_page" not in st.session_state:
    st.session_state["active_page"] = PAGE_OPTIONS[0]


def _ensure_race_results_cache(venue: str) -> Dict[str, str]:
    if "_race_results_cache" not in st.session_state:
        st.session_state["_race_results_cache"] = {}
    all_res: Dict[str, Dict[str, str]] = st.session_state["_race_results_cache"]
    if venue not in all_res:
        all_res[venue] = {col: "" for col in COLUMNS}
    else:
        for col in COLUMNS:
            if col not in all_res[venue]:
                all_res[venue][col] = ""
    return all_res[venue]


def _get_current_race_inputs(venue: str) -> List[str]:
    res_map = _ensure_race_results_cache(venue)
    out: List[str] = []
    for col in COLUMNS:
        w_key = f"race_{col}"
        if w_key in st.session_state:
            val = str(st.session_state[w_key] or "")
            res_map[col] = val
        else:
            val = str(res_map.get(col, "") or "")
            st.session_state[w_key] = val
        out.append(val)
    return out


def load_session_meta_state(
    pull_github: bool = True,
    guest_id: Optional[str] = None,
) -> Tuple[str, str, int]:
    default_v = "常滑"
    default_d = pd.Timestamp.today().strftime("%Y-%m-%d")
    default_r = 1

    local_draft_path, rel_draft_path = get_draft_paths(guest_id)
    local_last_path = get_last_state_path(guest_id)

    sources: List[dict] = []
    if pull_github:
        remote_text, _ = fetch_github_file_with_sha(rel_draft_path)
        if remote_text:
            try:
                parsed_r = json.loads(remote_text)
                if isinstance(parsed_r, dict):
                    sources.append(parsed_r)
            except Exception:
                pass

    if local_last_path.exists():
        try:
            parsed_l = json.loads(local_last_path.read_text(encoding="utf-8"))
            if isinstance(parsed_l, dict):
                sources.append(parsed_l)
        except Exception:
            pass

    if local_draft_path.exists():
        try:
            parsed_d = json.loads(local_draft_path.read_text(encoding="utf-8"))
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


def _build_venue_draft_payload(
    venue: str,
    race_date: str,
    bulk_ranks: str,
    race_inputs: List[str],
) -> Dict[str, object]:
    m_cache, e_cache = _ensure_venue_motor_exhibit_cache(venue)
    w_cache = _ensure_venue_winrate_cache(venue)
    return {
        "date": race_date,
        "bulk_ranks": bulk_ranks,
        "races": {
            COLUMNS[i]: (race_inputs[i] if i < len(race_inputs) else "")
            for i in range(len(COLUMNS))
        },
        "motors": _cache_to_serialized_12x6(m_cache),
        "exhibits": _cache_to_serialized_12x6(e_cache),
        "winrates": _cache_to_serialized_12x6(w_cache),
    }


def save_venue_draft(
    venue: str,
    race_date: str,
    bulk_ranks: str,
    race_inputs: List[str],
    push_github: bool = False,
    guest_id: Optional[str] = None,
) -> Tuple[bool, str]:
    local_draft_path, rel_draft_path = get_draft_paths(guest_id)
    store = _load_all_drafts_store(pull_github=push_github, guest_id=guest_id)
    store[venue] = _build_venue_draft_payload(
        venue=venue,
        race_date=race_date,
        bulk_ranks=bulk_ranks,
        race_inputs=race_inputs,
    )
    json_str = json.dumps({"venues": store}, ensure_ascii=False, indent=2)

    local_draft_path.parent.mkdir(parents=True, exist_ok=True)
    local_draft_path.write_text(json_str, encoding="utf-8")

    if push_github:
        return put_github_file_safe(
            rel_path=rel_draft_path,
            text_content=json_str,
            commit_msg=f"Update {rel_draft_path} ({venue})",
        )
    return True, f"ローカル（{local_draft_path}）を更新しました。"


def sync_all_draft_and_meta_to_github(
    venue: str,
    race_date: str,
    target_race_no: int,
    push_github: bool = False,
    guest_id: Optional[str] = None,
) -> Tuple[bool, str]:
    safe_venue = venue if venue in VENUES else "常滑"
    safe_date = str(race_date).strip() or pd.Timestamp.today().strftime("%Y-%m-%d")
    safe_race = max(1, min(12, int(target_race_no)))

    cur_ranks = cache_to_draft_bulk_text(safe_venue)
    st.session_state["bulk_ranks_text"] = cur_ranks
    cur_races = _get_current_race_inputs(safe_venue)

    local_draft_path, rel_draft_path = get_draft_paths(guest_id)
    local_last_path = get_last_state_path(guest_id)

    store = _load_all_drafts_store(pull_github=push_github, guest_id=guest_id)
    store[safe_venue] = _build_venue_draft_payload(
        venue=safe_venue,
        race_date=safe_date,
        bulk_ranks=cur_ranks,
        race_inputs=cur_races,
    )

    meta_obj = {
        "last_venue": safe_venue,
        "last_race_date": safe_date,
        "last_target_race_no": safe_race,
    }
    local_last_path.parent.mkdir(parents=True, exist_ok=True)
    local_last_path.write_text(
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
    local_draft_path.parent.mkdir(parents=True, exist_ok=True)
    local_draft_path.write_text(json_str, encoding="utf-8")

    if push_github:
        return put_github_file_safe(
            rel_path=rel_draft_path,
            text_content=json_str,
            commit_msg=f"Auto-save {rel_draft_path} ({safe_venue} {safe_race}R {safe_date})",
        )
    return True, "ローカルに保存しました。"


def clear_venue_draft_and_inputs(
    venue: str,
    race_date: str,
    target_race_no: int = 1,
    push_github: bool = False,
    guest_id: Optional[str] = None,
) -> Tuple[bool, str]:
    safe_venue = venue if venue in VENUES else "常滑"
    safe_date = str(race_date).strip() or pd.Timestamp.today().strftime("%Y-%m-%d")
    safe_race = max(1, min(12, int(target_race_no)))

    v_cache = _ensure_venue_rank_cache(safe_venue)
    m_cache, e_cache = _ensure_venue_motor_exhibit_cache(safe_venue)
    w_cache = _ensure_venue_winrate_cache(safe_venue)
    res_cache = _ensure_race_results_cache(safe_venue)

    for r_no in range(1, 13):
        for b_no in range(1, 7):
            v_cache[r_no][b_no] = ""
            m_cache[r_no][b_no] = ""
            e_cache[r_no][b_no] = ""
            w_cache[r_no][b_no] = ""

            for key_fn in (rank_pick_key, light_rank_pick_key, motor_num_key, exhibit_pick_key, winrate_num_key):
                k_name = key_fn(safe_venue, r_no, b_no)
                if k_name in st.session_state:
                    st.session_state[k_name] = ""

    st.session_state["bulk_ranks_text"] = ""

    empty_races = ["" for _ in COLUMNS]
    for col in COLUMNS:
        res_cache[col] = ""
        st.session_state[f"race_{col}"] = ""

    ok_d, msg_d = save_venue_draft(
        venue=safe_venue,
        race_date=safe_date,
        bulk_ranks="",
        race_inputs=empty_races,
        push_github=push_github,
        guest_id=guest_id,
    )
    sync_all_draft_and_meta_to_github(
        venue=safe_venue,
        race_date=safe_date,
        target_race_no=safe_race,
        push_github=False,
        guest_id=guest_id,
    )
    return ok_d, msg_d


def merge_results_to_past_csv_and_clear_draft(
    venue: str,
    race_date: str,
    race_inputs: List[str],
    target_race_no: int = 1,
    guest_id: Optional[str] = None,
    push_github: bool = False,
) -> Tuple[bool, str, int, int]:
    safe_venue = venue if venue in VENUES else "常滑"
    safe_date = str(race_date).strip() or pd.Timestamp.today().strftime("%Y-%m-%d")

    past_df = load_past_df(safe_venue, guest_id=guest_id).copy()
    existing_keys = set()
    for _, row in past_df.iterrows():
        d_v = str(row.get("date", "")).strip()
        r_v = str(row.get("race_no", "")).strip()
        c_v = normalize_sanrentan(row.get("sanrentan", ""))
        if d_v and r_v and c_v:
            existing_keys.add((d_v, r_v, c_v))

    new_rows: List[Dict[str, str]] = []
    skipped_dup = 0

    for idx, raw_val in enumerate(race_inputs):
        norm = normalize_sanrentan(raw_val)
        if not norm:
            continue
        r_label = f"{idx + 1}R"
        key = (safe_date, r_label, norm)
        if key in existing_keys:
            skipped_dup += 1
            continue
        existing_keys.add(key)
        new_rows.append({
            "date": safe_date,
            "race_no": r_label,
            "sanrentan": norm,
            "raw_input": str(raw_val).strip(),
        })

    if not new_rows:
        return False, "新規で反映できる有効な3連単データがありません（未入力または反映済み）。", 0, skipped_dup

    updated_df = pd.concat([past_df, pd.DataFrame(new_rows)], ignore_index=True)
    ok_csv, msg_csv = save_past_df(
        safe_venue,
        updated_df,
        guest_id=guest_id,
        push_github=push_github,
    )
    ok_clr, msg_clr = clear_venue_draft_and_inputs(
        venue=safe_venue,
        race_date=safe_date,
        target_race_no=target_race_no,
        push_github=push_github,
        guest_id=guest_id,
    )
    dup_note = f"（重複スキップ: {skipped_dup}件）" if skipped_dup > 0 else ""
    return (
        ok_csv and ok_clr,
        f"{msg_csv}{dup_note} / ドラフト初期化：{msg_clr}",
        len(new_rows),
        skipped_dup,
    )


def apply_venue_to_widgets(
    venue: str,
    fallback_date: str,
    pull_github: bool = False,
    guest_id: Optional[str] = None,
) -> None:
    draft = load_venue_draft(venue, fallback_date, pull_github=pull_github, guest_id=guest_id)
    d_str = str(draft["date"] or fallback_date)
    b_ranks = str(draft["bulk_ranks"])
    st.session_state["race_date"] = d_str
    st.session_state["bulk_ranks_text"] = b_ranks

    m_cache, e_cache = _ensure_venue_motor_exhibit_cache(venue)
    w_cache = _ensure_venue_winrate_cache(venue)
    _apply_serialized_12x6_to_cache(m_cache, draft.get("motors", {}))  # type: ignore[arg-type]
    _apply_serialized_12x6_to_cache(e_cache, draft.get("exhibits", {}))  # type: ignore[arg-type]
    _apply_serialized_12x6_to_cache(w_cache, draft.get("winrates", {}))  # type: ignore[arg-type]

    apply_draft_bulk_text_to_cache(venue, b_ranks)
    cur_r = int(st.session_state.get("target_race_no", 1))
    _sync_race_keys_from_cache(venue, cur_r)

    races_map: Dict[str, str] = draft["races"]  # type: ignore[assignment]
    res_cache = _ensure_race_results_cache(venue)
    for col in COLUMNS:
        r_val = str(races_map.get(col, ""))
        res_cache[col] = r_val
        st.session_state[f"race_{col}"] = r_val


if "_draft_initialized" not in st.session_state:
    st.session_state["_draft_initialized"] = True
    init_gid = get_active_guest_id()
    can_pull = (not is_guest_mode()) or bool(init_gid)
    init_v, init_d, init_r = load_session_meta_state(pull_github=can_pull, guest_id=init_gid)
    st.session_state["selected_venue"] = init_v
    st.session_state["race_date"] = init_d
    st.session_state["target_race_no"] = init_r
    apply_venue_to_widgets(init_v, init_d, pull_github=can_pull, guest_id=init_gid)
    _sync_race_keys_from_cache(init_v, init_r)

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

if "_pending_page_switch" in st.session_state:
    pending_p = st.session_state.pop("_pending_page_switch")
    if pending_p in PAGE_OPTIONS:
        st.session_state["active_page"] = pending_p
# ==================== [3/4 END] ====================


# ==================== [4/4 START] ====================
def _set_target_race(race_num: int, next_page: Optional[str] = None) -> None:
    new_r = max(1, min(12, int(race_num)))
    st.session_state["target_race_no"] = new_r
    if next_page in PAGE_OPTIONS:
        st.session_state["_pending_page_switch"] = next_page
    cur_v = st.session_state.get("selected_venue", "常滑")
    cur_d = st.session_state.get("race_date", default_today)
    _sync_race_keys_from_cache(cur_v, new_r)
    ok_m, msg_m = sync_all_draft_and_meta_to_github(
        cur_v,
        cur_d,
        new_r,
        push_github=is_auto_github_push_enabled(),
        guest_id=get_active_guest_id(),
    )
    st.session_state["last_draft_sync_status"] = (ok_m, msg_m)


def _collect_current_inputs() -> Tuple[str, str, List[str]]:
    cur_venue = st.session_state.get("selected_venue", "常滑")
    cur_date = st.session_state.get("race_date", default_today)
    cur_ranks = cache_to_draft_bulk_text(cur_venue)
    st.session_state["bulk_ranks_text"] = cur_ranks
    cur_races = _get_current_race_inputs(cur_venue)
    return cur_date, cur_ranks, cur_races


def switch_venue(next_venue: str) -> None:
    cur_venue = st.session_state.get("selected_venue", next_venue)
    if cur_venue == next_venue:
        return
    cur_date = st.session_state.get("race_date", default_today)
    cur_race = int(st.session_state.get("target_race_no", 1))
    gid = get_active_guest_id()
    push_gh = is_auto_github_push_enabled()
    ok_d, msg_d = sync_all_draft_and_meta_to_github(
        cur_venue, cur_date, cur_race, push_github=push_gh, guest_id=gid
    )
    st.session_state["last_draft_sync_status"] = (ok_d, f"[{cur_venue} 保存] {msg_d}")
    st.session_state["selected_venue"] = next_venue
    apply_venue_to_widgets(next_venue, cur_date, pull_github=False, guest_id=gid)
    sync_all_draft_and_meta_to_github(
        next_venue,
        st.session_state.get("race_date", cur_date),
        cur_race,
        push_github=push_gh,
        guest_id=gid,
    )
    st.rerun()


def reload_draft_from_github() -> Tuple[bool, str]:
    cur_venue = st.session_state.get("selected_venue", "常滑")
    cur_date = st.session_state.get("race_date", default_today)
    gid = get_active_guest_id()
    local_draft_path, rel_draft_path = get_draft_paths(gid)
    remote_text, _ = fetch_github_file_with_sha(rel_draft_path)
    if not remote_text:
        return False, f"GitHub 上に {rel_draft_path} が見つからないか、取得できませんでした。"

    try:
        parsed = json.loads(remote_text)
        venues_block = parsed.get("venues") if isinstance(parsed, dict) else parsed
        if not isinstance(venues_block, dict):
            return False, "_drafts.json の形式が不正です。"
    except Exception as e:
        return False, f"_drafts.json の解析に失敗しました: {e}"

    local_draft_path.parent.mkdir(parents=True, exist_ok=True)
    local_draft_path.write_text(remote_text, encoding="utf-8")
    apply_venue_to_widgets(cur_venue, cur_date, pull_github=False, guest_id=gid)
    return True, f"GitHub から最新ドラフトを再読込しました（{rel_draft_path}）。"


def render_page_grid_switcher(prefix: str) -> str:
    current = st.session_state.get("active_page", PAGE_OPTIONS[0])
    if current not in PAGE_OPTIONS:
        current = PAGE_OPTIONS[0]

    for row_start in (0, 2):
        cols = st.columns(2, gap="small")
        for idx_in_row in range(2):
            p_idx = row_start + idx_in_row
            page_name, short_label, hint = PAGE_META[p_idx]
            is_active = current == page_name
            lbl = f"▶ {short_label}" if is_active else short_label
            with cols[idx_in_row]:
                if st.button(
                    lbl,
                    key=f"page_grid_{prefix}_{p_idx}",
                    type="primary" if is_active else "secondary",
                    use_container_width=True,
                    help=hint,
                ):
                    if page_name != current:
                        st.session_state["_pending_page_switch"] = page_name
                        st.rerun()

    cur_info = next((m for m in PAGE_META if m[0] == current), PAGE_META[0])
    st.caption(f"現在表示：**{cur_info[0]}**（{cur_info[2]}）")
    return current


st.title("🚤 競艇当てるくん")

active_gid = get_active_guest_id()
if is_guest_mode() and active_gid:
    st.warning(
        f"👤 **ゲストモード中（ID: `{active_gid}`）**：データは専用フォルダ `venues/guests/{active_gid}/` に保存され、"
        "本データ（`venues/` 直下）は上書きされません。"
    )
elif is_guest_mode():
    st.warning(
        "👤 **ゲストモード中（ID未設定）**：GitHub へは書き込まず画面内のみで動作します。"
        "ブラウザを閉じても残したい場合は「☁️ データ・保存」でゲストIDを設定するか、CSVをダウンロードしてください。"
    )

selected_venue = st.session_state["selected_venue"]
race_date = str(st.session_state.get("race_date", default_today))

active_venues_today = get_active_venues_cached(race_date)
venue_choices_shown = active_venues_today if active_venues_today else list(VENUES)
if selected_venue not in venue_choices_shown:
    venue_choices_shown = [selected_venue] + [v for v in venue_choices_shown if v != selected_venue]

st.caption(f"🏟️ 開催中レース場選択（{race_date} ／ 現在：{selected_venue}）")
for row_start in range(0, len(venue_choices_shown), 3):
    btn_cols = st.columns(3)
    for idx, venue_name in enumerate(venue_choices_shown[row_start : row_start + 3]):
        with btn_cols[idx]:
            is_active = venue_name == selected_venue
            if st.button(
                venue_name,
                key=f"venue_btn_{venue_name}",
                type="primary" if is_active else "secondary",
                use_container_width=True,
            ):
                switch_venue(venue_name)

with st.expander("📋 全24場から開催場を選ぶ", expanded=False):
    for row_start in range(0, len(VENUES), 3):
        all_cols = st.columns(3)
        for idx, venue_name in enumerate(VENUES[row_start : row_start + 3]):
            with all_cols[idx]:
                if st.button(
                    venue_name,
                    key=f"all_venue_btn_{venue_name}",
                    type="primary" if venue_name == selected_venue else "secondary",
                    use_container_width=True,
                ):
                    switch_venue(venue_name)

selected_venue = st.session_state["selected_venue"]
past_df = load_past_df(selected_venue, guest_id=active_gid)
v_cache = _ensure_venue_rank_cache(selected_venue)
m_cache, e_cache = _ensure_venue_motor_exhibit_cache(selected_venue)
w_cache = _ensure_venue_winrate_cache(selected_venue)
race_inputs: List[str] = _get_current_race_inputs(selected_venue)

page_mode = render_page_grid_switcher("top")
st.divider()

if page_mode == "🎯 予想・入力":
    st.caption("対象レース選択（1R〜12R ／ ✅:ランク済 ⏱️:展示済 🏁:結果済）")
    for r_row_start in range(1, 13, 2):
        race_btn_cols = st.columns(2)
        for offset in range(2):
            r_num = r_row_start + offset
            with race_btn_cols[offset]:
                is_current = st.session_state["target_race_no"] == r_num

                r_rank_map = v_cache.get(r_num, {})
                has_rank = any(
                    str(r_rank_map.get(b_no, "")).strip().upper() in RANK_SCORE_MAP
                    for b_no in range(1, 7)
                )
                r_ex_map = e_cache.get(r_num, {})
                has_exhibit = any(
                    str(r_ex_map.get(b_no, "")).strip() != ""
                    for b_no in range(1, 7)
                )
                raw_res = str(race_inputs[r_num - 1] if r_num - 1 < len(race_inputs) else "").strip()
                has_result = bool(normalize_sanrentan(raw_res))

                badges = ""
                if has_rank:
                    badges += "✅"
                if has_exhibit:
                    badges += "⏱️"
                if has_result:
                    badges += "🏁"

                if st.button(
                    f"{r_num}R{badges}",
                    key=f"pick_race_{r_num}",
                    type="primary" if is_current else "secondary",
                    use_container_width=True,
                ):
                    _set_target_race(r_num)
                    st.rerun()

    target_race_no = int(st.session_state["target_race_no"])
    target_race_idx = target_race_no - 1

    prev_pred_date_str = str(st.session_state.get("race_date", default_today)).strip()
    try:
        prev_pred_date_obj = pd.to_datetime(prev_pred_date_str).date()
    except Exception:
        prev_pred_date_obj = pd.to_datetime(default_today).date()

    d_col_pick, d_col_today, d_col_tomorrow = st.columns([2, 1, 1], gap="small")
    with d_col_pick:
        picked_date_obj = st.date_input(
            "📅 対象日",
            value=prev_pred_date_obj,
            key=f"predict_race_date_picker_{selected_venue}",
        )
    today_date_obj = pd.Timestamp.today().date()
    tomorrow_date_obj = (pd.Timestamp.today() + pd.Timedelta(days=1)).date()

    with d_col_today:
        st.caption("当日")
        if st.button("📅 今日", key=f"set_today_btn_{selected_venue}", use_container_width=True):
            picked_date_obj = today_date_obj
    with d_col_tomorrow:
        st.caption("翌日準備")
        if st.button("📅 翌日", key=f"set_tomorrow_btn_{selected_venue}", use_container_width=True):
            picked_date_obj = tomorrow_date_obj

    if isinstance(picked_date_obj, (list, tuple)):
        picked_date_obj = picked_date_obj[0] if picked_date_obj else prev_pred_date_obj

    picked_date_str = pd.Timestamp(picked_date_obj).strftime("%Y-%m-%d")
    if picked_date_str != prev_pred_date_str:
        st.session_state["race_date"] = picked_date_str
        race_date = picked_date_str
        sync_all_draft_and_meta_to_github(
            venue=selected_venue,
            race_date=race_date,
            target_race_no=target_race_no,
            push_github=False,
            guest_id=active_gid,
        )
        st.rerun()
    else:
        race_date = picked_date_str

    st.markdown("#### ⚡ 全12R 一括取得（全国勝率・ランク・モーター2連率・確定結果）")
    if st.button(
        f"📥 {selected_venue}（{race_date}）全12Rデータを一括取得",
        key=f"fetch_all_12r_bulk_{selected_venue}",
        type="primary",
        use_container_width=True,
    ):
        rl_cnt, rs_cnt, bulk_logs = fetch_all_12r_bulk_fast(
            venue=selected_venue,
            race_date=race_date,
            guest_id=active_gid,
            push_github_on_finish=is_auto_github_push_enabled(),
        )
        st.session_state["last_official_fetch_msg"] = (
            rl_cnt > 0 or rs_cnt > 0,
            f"{selected_venue}（{race_date}）：出走表 {rl_cnt}/12R 取得・確定結果 {rs_cnt}/12R 取得しました。",
        )
        st.session_state["last_official_bulk_details"] = bulk_logs
        st.rerun()

    st.markdown("#### ⏱️ 直前展示タイム取得（取得できる状態になっているレースのみ）")
    if st.button(
        f"⏱️ {selected_venue}（{race_date}）公開中の展示タイムを一括取得",
        key=f"fetch_avail_exhibits_{selected_venue}",
        use_container_width=True,
    ):
        ex_cnt, ex_logs = fetch_available_exhibits_fast(
            venue=selected_venue,
            race_date=race_date,
            guest_id=active_gid,
            push_github_on_finish=is_auto_github_push_enabled(),
        )
        st.session_state["last_official_fetch_msg"] = (
            ex_cnt > 0,
            f"{selected_venue}（{race_date}）：展示タイム {ex_cnt}/12R を反映しました（未発表はスキップ）。",
        )
        st.session_state["last_official_bulk_details"] = ex_logs
        st.rerun()

    if "last_official_fetch_msg" in st.session_state:
        ok_f, msg_f = st.session_state["last_official_fetch_msg"]
        (st.success if ok_f else st.warning)(msg_f)

    if "last_official_bulk_details" in st.session_state and st.session_state["last_official_bulk_details"]:
        with st.expander("📋 取得結果・通信診断ログ", expanded=False):
            st.write(" / ".join(st.session_state["last_official_bulk_details"]))

    st.subheader(f"🏅 選手ランク選択（{target_race_no}R・1〜6号艇）")
    upper_changed = False
    for boat_row in ((1, 2, 3), (4, 5, 6)):
        r_cols = st.columns(3)
        for col_idx, boat_no in enumerate(boat_row):
            s_key = rank_pick_key(selected_venue, target_race_no, boat_no)
            l_key = light_rank_pick_key(selected_venue, target_race_no, boat_no)
            cached_val = str(v_cache[target_race_no].get(boat_no, "")).strip().upper()
            if cached_val not in RANK_CHOICES:
                cached_val = ""
            if s_key not in st.session_state:
                st.session_state[s_key] = cached_val

            with r_cols[col_idx]:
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
        sync_all_draft_and_meta_to_github(
            selected_venue, race_date, target_race_no, push_github=False, guest_id=active_gid
        )
        st.rerun()

    with st.expander("📋 レース別ランクをリスト選択（省スペース・軽量）", expanded=False):
        p_cols = st.columns(4)
        p_items = [("全A1", "A1"), ("全A2", "A2"), ("全B1", "B1"), ("クリア", "")]
        for idx, (lbl, val) in enumerate(p_items):
            with p_cols[idx]:
                if st.button(lbl, key=f"light_preset_{selected_venue}_{idx}", use_container_width=True):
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

        lower_changed = False
        for boat_row in ((1, 2, 3), (4, 5, 6)):
            l_cols = st.columns(3)
            for col_idx, b_no in enumerate(boat_row):
                l_key = light_rank_pick_key(selected_venue, edit_r_no, b_no)
                cached_val = str(v_cache[edit_r_no].get(b_no, "")).strip().upper()
                if cached_val not in RANK_CHOICES:
                    cached_val = ""
                if l_key not in st.session_state:
                    st.session_state[l_key] = cached_val

                with l_cols[col_idx]:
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
            sync_all_draft_and_meta_to_github(
                selected_venue, race_date, target_race_no, push_github=False, guest_id=active_gid
            )
            st.rerun()

    with st.expander(f"⚙️ 全国勝率・モーター2連率・展示タイム確認/入力（{target_race_no}R）", expanded=False):
        me_changed = False

        st.markdown("##### 全国勝率（1〜6号艇）")
        for boat_row in ((1, 2), (3, 4), (5, 6)):
            w_cols = st.columns(2)
            for col_idx, boat_no in enumerate(boat_row):
                wr_key = winrate_num_key(selected_venue, target_race_no, boat_no)
                cur_w_cached = str(w_cache[target_race_no].get(boat_no, "")).strip()
                if wr_key not in st.session_state:
                    st.session_state[wr_key] = cur_w_cached

                with w_cols[col_idx]:
                    wr_val = st.text_input(
                        f"{boat_no}号艇 全国勝率",
                        key=wr_key,
                        placeholder="例: 6.42",
                    ).strip()
                if wr_val != cur_w_cached:
                    w_cache[target_race_no][boat_no] = wr_val
                    me_changed = True

        st.markdown("##### モーター2連率（1〜6号艇・%）")
        for boat_row in ((1, 2), (3, 4), (5, 6)):
            m_cols = st.columns(2)
            for col_idx, boat_no in enumerate(boat_row):
                mn_key = motor_num_key(selected_venue, target_race_no, boat_no)
                cur_m_cached = str(m_cache[target_race_no].get(boat_no, "")).strip()
                if mn_key not in st.session_state:
                    st.session_state[mn_key] = cur_m_cached

                with m_cols[col_idx]:
                    no_val = st.text_input(
                        f"{boat_no}号艇 2連率",
                        key=mn_key,
                        placeholder="例: 42.50",
                    ).strip()
                if no_val != cur_m_cached:
                    m_cache[target_race_no][boat_no] = no_val
                    me_changed = True

        st.markdown("##### 展示タイム（1〜6号艇・秒）")
        for boat_row in ((1, 2), (3, 4), (5, 6)):
            e_cols = st.columns(2)
            for col_idx, boat_no in enumerate(boat_row):
                ex_key = exhibit_pick_key(selected_venue, target_race_no, boat_no)
                cur_e_cached = str(e_cache[target_race_no].get(boat_no, "")).strip()
                if ex_key not in st.session_state:
                    st.session_state[ex_key] = cur_e_cached

                with e_cols[col_idx]:
                    ex_val = st.text_input(
                        f"{boat_no}号艇 展示",
                        key=ex_key,
                        placeholder="例: 6.72",
                    ).strip()
                if ex_val != cur_e_cached:
                    e_cache[target_race_no][boat_no] = ex_val
                    me_changed = True

        if me_changed:
            sync_all_draft_and_meta_to_github(
                selected_venue, race_date, target_race_no, push_github=False, guest_id=active_gid
            )
            st.rerun()

    current_race_motor2ren: Dict[str, Optional[float]] = _get_race_motor2ren_dict(selected_venue, target_race_no)
    current_race_exhibits: Dict[str, Optional[float]] = _get_race_exhibits_dict(selected_venue, target_race_no)
    current_race_winrates: Dict[str, Optional[float]] = _get_race_winrates_dict(selected_venue, target_race_no)
    parsed_race_ranks = cache_to_matrix(selected_venue)
    st.session_state["bulk_ranks_text"] = cache_to_draft_bulk_text(selected_venue)
    stats_df, combo_cnt = compute_stats(past_df)

    favorites, mid_horses, dark_horses = predict_sanrentan(
        stats_df=stats_df,
        combo_cnt=combo_cnt,
        race_inputs=race_inputs,
        parsed_race_ranks=parsed_race_ranks,
        target_race_idx=target_race_idx,
        race_motor2ren=current_race_motor2ren,
        race_exhibits=current_race_exhibits,
        race_winrates=current_race_winrates,
    )

    st.subheader(f"🔎 予想プレビュー：{selected_venue} {target_race_no}R（勝率3:ランク2:枠2:2連率1:展示1:流れ1）")
    col_p1, col_p2, col_p3 = st.columns(3)
    with col_p1:
        st.markdown(f"#### 🎯 本命3点（{target_race_no}R）")
        if favorites:
            st.table(pd.DataFrame(favorites))
        else:
            st.info("過去データを追加すると予想候補が表示されます。")

    with col_p2:
        st.markdown(f"#### ⚡ 中穴3点（{target_race_no}R）")
        if mid_horses:
            st.table(pd.DataFrame(mid_horses))
        else:
            st.info("データが蓄積されると中穴候補が表示されます。")

    with col_p3:
        st.markdown(f"#### 💥 大穴3点（{target_race_no}R）")
        if dark_horses:
            st.table(pd.DataFrame(dark_horses))
        else:
            st.info("データが蓄積されると大穴候補が表示されます。")

    st.divider()
    if st.button(
        f"🏁 {target_race_no}R の「結果」ページへ進む（結果入力・的中判定）",
        key="go_to_result_page_btn",
        type="primary",
        use_container_width=True,
    ):
        sync_all_draft_and_meta_to_github(
            selected_venue,
            race_date,
            target_race_no,
            push_github=is_auto_github_push_enabled(),
            guest_id=active_gid,
        )
        st.session_state["_pending_page_switch"] = "🏁 結果・判定"
        st.rerun()

    render_page_grid_switcher("bottom_predict")

elif page_mode == "🏁 結果・判定":
    target_race_no = int(st.session_state["target_race_no"])
    target_race_idx = target_race_no - 1
    target_col = COLUMNS[target_race_idx]

    st.subheader(f"🏁 {selected_venue} {target_race_no}R 予想結果・着順入力・的中判定")

    st.toggle(
        "結果入力時に GitHub へも自動プッシュする（OFF時はローカルCSVへ即時保存のみ）",
        key="auto_github_push",
    )
    if is_auto_github_push_enabled():
        st.caption("保存モード：**ローカル即時保存 ＋ GitHub自動プッシュ ON**")
    elif bool(st.session_state.get("auto_github_push", False)) and not can_write_github_target():
        st.caption("保存モード：**ローカル即時保存のみ**（ゲストID未設定のためGitHub自動プッシュは抑止中）")
    else:
        st.caption("保存モード：**ローカル即時保存のみ（GitHub自動プッシュ OFF）**")

    current_race_motor2ren: Dict[str, Optional[float]] = _get_race_motor2ren_dict(selected_venue, target_race_no)
    current_race_exhibits: Dict[str, Optional[float]] = _get_race_exhibits_dict(selected_venue, target_race_no)
    current_race_winrates: Dict[str, Optional[float]] = _get_race_winrates_dict(selected_venue, target_race_no)
    parsed_race_ranks = cache_to_matrix(selected_venue)
    stats_df, combo_cnt = compute_stats(past_df)

    favorites, mid_horses, dark_horses = predict_sanrentan(
        stats_df=stats_df,
        combo_cnt=combo_cnt,
        race_inputs=race_inputs,
        parsed_race_ranks=parsed_race_ranks,
        target_race_idx=target_race_idx,
        race_motor2ren=current_race_motor2ren,
        race_exhibits=current_race_exhibits,
        race_winrates=current_race_winrates,
    )

    col_r1, col_r2, col_r3 = st.columns(3)
    with col_r1:
        st.markdown(f"#### 🎯 本命3点（{target_race_no}R）")
        if favorites:
            st.table(pd.DataFrame(favorites))
    with col_r2:
        st.markdown(f"#### ⚡ 中穴3点（{target_race_no}R）")
        if mid_horses:
            st.table(pd.DataFrame(mid_horses))
    with col_r3:
        st.markdown(f"#### 💥 大穴3点（{target_race_no}R）")
        if dark_horses:
            st.table(pd.DataFrame(dark_horses))

    st.divider()

    if st.button(
        f"🌐 公式から {selected_venue} {target_race_no}R の確定結果（3連単）を取得して判定",
        key=f"fetch_official_result_btn_{selected_venue}_{target_race_no}",
        type="secondary",
        use_container_width=True,
    ):
        with st.spinner("公式サイトから確定結果（3連単）を取得中..."):
            ok_res_off, msg_res_off = fetch_and_apply_official_result_only(
                venue=selected_venue,
                race_date=race_date,
                race_no=target_race_no,
                guest_id=active_gid,
                push_github=is_auto_github_push_enabled(),
            )
        st.session_state["last_official_result_msg"] = (ok_res_off, msg_res_off)
        st.rerun()

    if "last_official_result_msg" in st.session_state:
        ok_rf, msg_rf = st.session_state["last_official_result_msg"]
        (st.success if ok_rf else st.warning)(msg_rf)

    st.markdown(f"#### 📝 {target_race_no}R 実際の結果入力（ローカル即時保存）")
    res_cache = _ensure_race_results_cache(selected_venue)
    prev_val = str(res_cache.get(target_col, ""))
    entered_res = st.text_input(
        f"{target_race_no}R 確定結果（3連単・例: 1-2-3 または 123）",
        value=prev_val,
        key=f"result_page_input_{selected_venue}_{target_race_no}",
        placeholder="例: 1-2-3 または 123",
    )

    if entered_res != prev_val:
        res_cache[target_col] = entered_res
        st.session_state[f"race_{target_col}"] = entered_res
        race_inputs[target_race_idx] = entered_res

        push_gh = is_auto_github_push_enabled()
        sync_all_draft_and_meta_to_github(
            selected_venue,
            race_date,
            target_race_no,
            push_github=push_gh,
            guest_id=active_gid,
        )
        ok_auto, msg_auto, did_save = auto_save_race_result_to_past(
            venue=selected_venue,
            race_date=race_date,
            race_no=target_race_no,
            raw_result=entered_res,
            guest_id=active_gid,
            push_github=push_gh,
        )
        if did_save:
            st.session_state["last_auto_save_msg"] = (ok_auto, msg_auto)
            st.rerun()

    if "last_auto_save_msg" in st.session_state:
        ok_a, msg_a = st.session_state["last_auto_save_msg"]
        if msg_a:
            (st.success if ok_a else st.warning)(msg_a)

    current_race_raw = race_inputs[target_race_idx] if 0 <= target_race_idx < len(race_inputs) else ""
    hit_info = judge_race_hit(current_race_raw, favorites, mid_horses, dark_horses)

    st.markdown(f"#### 🎯 的中判定（{target_race_no}R）")
    if hit_info["status"] == "pending":
        st.caption(f"{target_race_no}R の確定結果を入力すると、自動で的中判定とローカル即時保存が行われます。")
    else:
        actual_str = str(hit_info["actual"])
        fav_ex = hit_info["fav_exact"]  # type: ignore[assignment]
        mid_ex = hit_info["mid_exact"]  # type: ignore[assignment]
        hole_ex = hit_info["hole_exact"]  # type: ignore[assignment]
        fav_tr = hit_info["fav_trio"]  # type: ignore[assignment]
        mid_tr = hit_info["mid_trio"]  # type: ignore[assignment]
        hole_tr = hit_info["hole_trio"]  # type: ignore[assignment]

        if fav_ex or mid_ex or hole_ex:
            hits_msg = []
            if fav_ex:
                hits_msg.append(f"本命3点で3連単的中（{', '.join(fav_ex)}）")
            if mid_ex:
                hits_msg.append(f"中穴3点で3連単的中（{', '.join(mid_ex)}）")
            if hole_ex:
                hits_msg.append(f"大穴3点で3連単的中（{', '.join(hole_ex)}）")
            st.success(f"🎉 **{target_race_no}R 結果：{actual_str}** → " + " / ".join(hits_msg))
        elif fav_tr or mid_tr or hole_tr:
            trio_msg = []
            if fav_tr:
                trio_msg.append(f"本命3点に同3艇あり（{', '.join(fav_tr)}）")
            if mid_tr:
                trio_msg.append(f"中穴3点に同3艇あり（{', '.join(mid_tr)}）")
            if hole_tr:
                trio_msg.append(f"大穴3点に同3艇あり（{', '.join(hole_tr)}）")
            st.info(f"✨ **{target_race_no}R 結果：{actual_str}** → 3連単は不的中ですが、" + " / ".join(trio_msg))
        else:
            st.warning(f"❌ **{target_race_no}R 結果：{actual_str}** → 今回の本命・中穴・大穴には該当なし（不的中）")

    st.divider()
    nav_cols = st.columns(2)
    with nav_cols[0]:
        if st.button(
            f"⬅️ {target_race_no}R の予想入力に戻る",
            key="back_to_predict_btn",
            use_container_width=True,
        ):
            st.session_state["_pending_page_switch"] = "🎯 予想・入力"
            st.rerun()

    with nav_cols[1]:
        if target_race_no < 12:
            next_r = target_race_no + 1
            if st.button(
                f"➡️ 次のレース（{next_r}R）へ進む",
                key="next_race_btn",
                type="primary",
                use_container_width=True,
            ):
                _set_target_race(next_r, next_page="🎯 予想・入力")
                st.rerun()
        else:
            st.info("12Rまで完了しました。別の開催場を選ぶか「☁️ データ・保存」をご確認ください。")

    st.markdown("#### 📋 1R〜12R 的中・不的中一覧（結果入力済み）")
    hit_summary_df = build_hit_summary_df(
        venue=selected_venue,
        stats_df=stats_df,
        combo_cnt=combo_cnt,
        race_inputs=race_inputs,
        parsed_race_ranks=parsed_race_ranks,
    )
    if not hit_summary_df.empty:
        st.dataframe(hit_summary_df, use_container_width=True, hide_index=True)
    else:
        st.caption("結果が入力されたレースの的中・不的中一覧がここに表示されます。")

    render_page_grid_switcher("bottom_result")

elif page_mode == "📊 成績・グラフ":
    stats_df, _ = compute_stats(past_df)
    st.subheader(f"📊 {selected_venue} 艇番別 過去成績集計＆グラフ（{len(past_df)}件）")
    st.dataframe(stats_df, use_container_width=True, hide_index=True)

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

    render_page_grid_switcher("bottom_stats")

else:
    st.subheader(f"☁️ {selected_venue} ドラフト同期・過去データ管理")

    _, active_draft_rel = get_draft_paths(active_gid)
    _, active_csv_rel = get_venue_csv_paths(selected_venue, active_gid)

    col_v1, col_v2 = st.columns([2, 3])
    with col_v1:
        st.info(
            f"現在の選択開催場：**{selected_venue}**（過去データ：{len(past_df)}件）\n\n"
            f"保存先CSV：`{active_csv_rel}` / ドラフト：`{active_draft_rel}`"
        )

        entered_gid = st.text_input(
            "ゲストID（英数字・_- 最大24文字）",
            value=active_gid,
            placeholder="例: yoko",
        )
        cleaned_gid = sanitize_guest_id(entered_gid)
        if cleaned_gid != active_gid:
            st.session_state["guest_id"] = cleaned_gid
            set_query_guest_id(cleaned_gid)
            can_pull_new = (not is_guest_mode()) or bool(cleaned_gid)
            apply_venue_to_widgets(
                selected_venue,
                st.session_state.get("race_date", default_today),
                pull_github=can_pull_new,
                guest_id=cleaned_gid,
            )
            st.rerun()

        st.toggle(
            "通常モード（本データ venues/ へ直接保存）",
            key="github_write_enabled",
        )
        st.toggle(
            "結果入力時に GitHub へ自動プッシュする",
            key="auto_github_push",
        )

        if is_guest_mode() and active_gid:
            st.caption(f"現在の状態：**👤 ゲストモード（`venues/guests/{active_gid}/` へ保存）**")
        elif is_guest_mode():
            st.caption("現在の状態：**👤 ゲストモード（ID未設定・画面内のみ）**")
        else:
            st.caption("現在の状態：**☁️ 通常モード（本データ `venues/` へ保存）**")

        prev_race_date_str = str(st.session_state.get("race_date", default_today)).strip()
        try:
            prev_race_date_obj = pd.to_datetime(prev_race_date_str).date()
        except Exception:
            prev_race_date_obj = pd.to_datetime(default_today).date()

        picked_data_date_obj = st.date_input(
            "📅 対象日",
            value=prev_race_date_obj,
            key=f"data_race_date_picker_{selected_venue}",
        )

        if isinstance(picked_data_date_obj, (list, tuple)):
            picked_data_date_obj = picked_data_date_obj[0] if picked_data_date_obj else prev_race_date_obj

        new_race_date = pd.Timestamp(picked_data_date_obj).strftime("%Y-%m-%d")
        if new_race_date != prev_race_date_str:
            st.session_state["race_date"] = new_race_date
            race_date = new_race_date
            sync_all_draft_and_meta_to_github(
                venue=selected_venue,
                race_date=race_date,
                target_race_no=int(st.session_state.get("target_race_no", 1)),
                push_github=False,
                guest_id=active_gid,
            )
            st.rerun()
        else:
            race_date = new_race_date

        btn_d1, btn_d2 = st.columns(2)
        with btn_d1:
            if st.button("☁️ ドラフト保存", key="save_draft_btn", use_container_width=True):
                cur_d, cur_rk, cur_rc = _collect_current_inputs()
                ok_d, msg_d = save_venue_draft(
                    venue=selected_venue,
                    race_date=cur_d,
                    bulk_ranks=cur_rk,
                    race_inputs=cur_rc,
                    push_github=can_write_github_target(),
                    guest_id=active_gid,
                )
                sync_all_draft_and_meta_to_github(
                    venue=selected_venue,
                    race_date=cur_d,
                    target_race_no=int(st.session_state.get("target_race_no", 1)),
                    push_github=False,
                    guest_id=active_gid,
                )
                st.session_state["last_draft_sync_status"] = (ok_d, msg_d)
                st.rerun()
        with btn_d2:
            if st.button("🔄 最新ドラフト再読込", key="reload_draft_btn", use_container_width=True):
                ok_r, msg_r = reload_draft_from_github()
                st.session_state["last_draft_sync_status"] = (ok_r, msg_r)
                st.rerun()

        if st.button("⬆️ 現在の過去CSVをGitHubへプッシュ", key="push_csv_now_btn", use_container_width=True):
            if not can_write_github_target():
                st.warning("ゲストID未設定のためGitHubへプッシュできません。ゲストIDを入力するか通常モードをONにしてください。")
            else:
                ok_p, msg_p = sync_csv_to_github(selected_venue, past_df, guest_id=active_gid)
                (st.success if ok_p else st.warning)(msg_p)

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
                    guest_id=active_gid,
                    push_github=can_write_github_target(),
                )
                past_df = load_past_df(selected_venue, guest_id=active_gid)
                (st.success if ok else st.warning)(msg)
            except Exception as e:
                st.error(f"CSV読み込みエラー: {e}")

    with st.expander(f"現在の過去データ（{selected_venue}：{len(past_df)}件）を表示", expanded=False):
        st.dataframe(past_df, use_container_width=True)

    st.divider()
    st.subheader("➕ r1〜r12 まとめ反映＆ドラフト初期化（重複防止つき）")
    ready_labels = [
        f"{idx + 1}R({normalize_sanrentan(val)})"
        for idx, val in enumerate(race_inputs)
        if normalize_sanrentan(val)
    ]
    if ready_labels:
        st.caption(f"反映対象（{len(ready_labels)}件）：" + " / ".join(ready_labels))
    else:
        st.caption("現在、有効な3連単結果（例: 1-2-3）が入力されているレースはありません。")

    if st.button(
        f"➕ 確定結果（{len(ready_labels)}件）を過去データにまとめて反映しドラフトをクリア",
        type="primary",
        disabled=(len(ready_labels) == 0),
        key="merge_clear_btn",
    ):
        ok_m, msg_m, added_n, _ = merge_results_to_past_csv_and_clear_draft(
            venue=selected_venue,
            race_date=race_date,
            race_inputs=race_inputs,
            target_race_no=int(st.session_state.get("target_race_no", 1)),
            guest_id=active_gid,
            push_github=can_write_github_target(),
        )
        st.session_state["last_save_status"] = (ok_m, msg_m, added_n)
        st.rerun()

    if "last_save_status" in st.session_state:
        ok, msg, added_cnt = st.session_state["last_save_status"]
        if ok:
            st.success(f"{added_cnt}件を過去データに反映し、ドラフトを空にしました。{msg}")
        else:
            st.warning(f"{msg}")

    render_page_grid_switcher("bottom_data")
# ==================== [4/4 END] ====================
