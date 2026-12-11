import datetime
import itertools
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import streamlit as st

# ==============================================================================
# 1. 定数・全24場プロファイル
# ==============================================================================
VENUES: List[str] = [
    "桐生", "戸田", "江戸川", "平和島", "多摩川", "浜名湖",
    "蒲郡", "常滑", "津", "三国", "びわこ", "住之江",
    "尼崎", "鳴門", "丸亀", "児島", "宮島", "徳山",
    "下関", "若松", "芦屋", "福岡", "唐津", "大村",
]

COLUMNS: List[str] = [f"{r}R" for r in range(1, 13)]

RANK_BASE_SCORES: Dict[str, float] = {
    "A1": 100.0,
    "A2": 70.0,
    "B1": 40.0,
    "B2": 15.0,
}

FRAME_BASE_BONUS: Dict[int, float] = {
    1: 12.0,
    2: 3.0,
    3: 1.0,
    4: -1.0,
    5: -3.0,
    6: -5.0,
}

VENUE_PROFILES: Dict[str, Dict[str, Any]] = {
    "桐生": {
        "nige_mult": 1.05,
        "frame_adj": {1: 1.5, 2: 0.5, 3: 0.5, 4: 0.0, 5: -1.0, 6: -1.5},
        "upset_boost": 1.00,
        "note": "淡水・標高が高く風が吹き下ろしやすい。ナイター時は比較的素直な展開になりやすい。",
    },
    "戸田": {
        "nige_mult": 0.85,
        "frame_adj": {1: -3.0, 2: 1.0, 3: 3.0, 4: 3.0, 5: -1.0, 6: -3.0},
        "upset_boost": 1.25,
        "note": "淡水・コース幅が狭くターンマークが狭い。まくり・センター戦と波乱が起きやすい。",
    },
    "江戸川": {
        "nige_mult": 0.80,
        "frame_adj": {1: -4.0, 2: 2.0, 3: 2.0, 4: 2.0, 5: 0.0, 6: -2.0},
        "upset_boost": 1.30,
        "note": "汽水・河川水面で潮位差とうねり・風の影響が大きい。差し・まくりと高配当が出やすい。",
    },
    "平和島": {
        "nige_mult": 0.90,
        "frame_adj": {1: -2.0, 2: 1.0, 3: 2.0, 4: 2.0, 5: -1.0, 6: -2.0},
        "upset_boost": 1.20,
        "note": "海水・干満や風の影響を受けやすく水面が荒れやすい。差し・まくりが決まりやすい。",
    },
    "多摩川": {
        "nige_mult": 1.12,
        "frame_adj": {1: 2.5, 2: 1.0, 3: 0.0, 4: -0.5, 5: -1.0, 6: -2.0},
        "upset_boost": 0.95,
        "note": "淡水・静水面になりやすくインが安定しやすい。実力やモーター素性が素直に出やすい。",
    },
    "浜名湖": {
        "nige_mult": 1.00,
        "frame_adj": {1: 0.0, 2: 0.5, 3: 1.0, 4: 1.0, 5: -1.0, 6: -1.5},
        "upset_boost": 1.05,
        "note": "汽水・広めの水面だが風や潮の影響を受ける。センターから外めの攻めも届く。",
    },
    "蒲郡": {
        "nige_mult": 1.10,
        "frame_adj": {1: 2.0, 2: 1.0, 3: 0.0, 4: -0.5, 5: -1.0, 6: -1.5},
        "upset_boost": 0.95,
        "note": "海水・ナイター開催が多く水面は比較的穏やか。イン逃げと順当決着が軸になりやすい。",
    },
    "常滑": {
        "nige_mult": 1.05,
        "frame_adj": {1: 1.5, 2: 0.5, 3: 0.5, 4: 0.0, 5: -1.0, 6: -1.5},
        "upset_boost": 1.00,
        "note": "海水・伊勢湾の風の影響を受けることがあるが、全体的には内〜中枠が堅実に戦える。",
    },
    "津": {
        "nige_mult": 1.05,
        "frame_adj": {1: 1.5, 2: 0.5, 3: 0.5, 4: 0.0, 5: -1.0, 6: -1.5},
        "upset_boost": 1.00,
        "note": "海水・伊勢湾に面し春〜夏は風が強まることもあるが、標準〜ややイン寄りのバランス型。",
    },
    "三国": {
        "nige_mult": 1.02,
        "frame_adj": {1: 1.0, 2: 0.5, 3: 0.5, 4: 0.5, 5: -1.0, 6: -1.5},
        "upset_boost": 1.05,
        "note": "汽水・川と海の合流部でうねりや風の影響がある。イン信頼度は標準〜やや高め。",
    },
    "びわこ": {
        "nige_mult": 0.92,
        "frame_adj": {1: -1.5, 2: 0.5, 3: 1.5, 4: 1.5, 5: -0.5, 6: -1.5},
        "upset_boost": 1.18,
        "note": "淡水・うねりや風が起きやすく、まくり・まくり差しが決まりやすい波乱含みの水面。",
    },
    "住之江": {
        "nige_mult": 1.15,
        "frame_adj": {1: 3.0, 2: 1.0, 3: 0.0, 4: -1.0, 5: -1.0, 6: -2.0},
        "upset_boost": 0.90,
        "note": "淡水・イン優位になりやすく、内枠の信頼度と実力通りの決着が比較的高め。",
    },
    "尼崎": {
        "nige_mult": 1.08,
        "frame_adj": {1: 2.0, 2: 0.5, 3: 0.0, 4: 0.0, 5: -1.0, 6: -1.5},
        "upset_boost": 0.98,
        "note": "淡水・比較的走りやすい水面で、イン中心にしつつ2〜4号艇の差し・まくりも絡む。",
    },
    "鳴門": {
        "nige_mult": 0.95,
        "frame_adj": {1: -1.0, 2: 0.5, 3: 1.5, 4: 1.0, 5: -0.5, 6: -1.5},
        "upset_boost": 1.12,
        "note": "海水・うねりや向かい風・追い風の影響を受けやすく、センター攻めや中穴が出やすい。",
    },
    "丸亀": {
        "nige_mult": 1.06,
        "frame_adj": {1: 1.5, 2: 0.5, 3: 0.5, 4: 0.0, 5: -1.0, 6: -1.5},
        "upset_boost": 1.00,
        "note": "海水・瀬戸内海側でナイター開催も多い。潮流変化はあるが比較的素直な展開になりやすい。",
    },
    "児島": {
        "nige_mult": 1.05,
        "frame_adj": {1: 1.5, 2: 0.5, 3: 0.5, 4: 0.0, 5: -1.0, 6: -1.5},
        "upset_boost": 1.02,
        "note": "海水・潮位差による水位変化はあるが、差しも決まりやすく標準〜ややイン寄り。",
    },
    "宮島": {
        "nige_mult": 1.00,
        "frame_adj": {1: 0.0, 2: 0.5, 3: 1.0, 4: 1.0, 5: -0.5, 6: -1.5},
        "upset_boost": 1.08,
        "note": "海水・瀬戸内海で潮の干満差が大きく、満潮・干潮のタイミングによって展開が変わりやすい。",
    },
    "徳山": {
        "nige_mult": 1.16,
        "frame_adj": {1: 3.5, 2: 1.0, 3: -0.5, 4: -0.5, 5: -1.0, 6: -2.0},
        "upset_boost": 0.88,
        "note": "海水・穏やかな水面が多く、全国でもイン逃げ率が高めの傾向。1号艇の信頼度を重視。",
    },
    "下関": {
        "nige_mult": 1.10,
        "frame_adj": {1: 2.0, 2: 1.0, 3: 0.0, 4: 0.0, 5: -1.0, 6: -2.0},
        "upset_boost": 0.95,
        "note": "海水・比較的インが残りやすく、モーター2連率や展示の力関係が素直に出やすい。",
    },
    "若松": {
        "nige_mult": 1.06,
        "frame_adj": {1: 1.5, 2: 0.5, 3: 0.5, 4: 0.0, 5: -1.0, 6: -1.5},
        "upset_boost": 1.00,
        "note": "海水・洞海湾でナイター開催が多い。風の影響はあるが、内枠〜センターが軸になりやすい。",
    },
    "芦屋": {
        "nige_mult": 1.12,
        "frame_adj": {1: 2.5, 2: 1.0, 3: 0.0, 4: -0.5, 5: -1.0, 6: -1.5},
        "upset_boost": 0.94,
        "note": "汽水・水面が比較的穏やかでイン逃げが安定しやすい。実力上位と内枠が中心になりやすい。",
    },
    "福岡": {
        "nige_mult": 0.96,
        "frame_adj": {1: -1.0, 2: 0.5, 3: 1.5, 4: 1.0, 5: -0.5, 6: -1.5},
        "upset_boost": 1.10,
        "note": "海水・博多湾で風や潮の影響を受けやすく、差し・まくりや中穴が混ざる展開になりやすい。",
    },
    "唐津": {
        "nige_mult": 1.04,
        "frame_adj": {1: 1.0, 2: 0.5, 3: 0.5, 4: 0.5, 5: -1.0, 6: -1.5},
        "upset_boost": 1.03,
        "note": "汽水・干満差や風の影響はあるが、基本はイン〜センター中心でバランスの取れた水面。",
    },
    "大村": {
        "nige_mult": 1.20,
        "frame_adj": {1: 4.0, 2: 1.0, 3: -1.0, 4: -1.0, 5: -1.0, 6: -2.0},
        "upset_boost": 0.85,
        "note": "海水・全国屈指のイン有利水面。1号艇の逃げ信頼度が高く、本命サイドが機能しやすい。",
    },
}

DEFAULT_VENUE_PROFILE: Dict[str, Any] = {
    "nige_mult": 1.00,
    "frame_adj": {1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0, 5: 0.0, 6: 0.0},
    "upset_boost": 1.00,
    "note": "標準的な水面特性（基準補正）",
}


def get_venue_profile(venue: str) -> Dict[str, Any]:
    return VENUE_PROFILES.get(str(venue or "").strip(), DEFAULT_VENUE_PROFILE)


# ==============================================================================
# 2. 抽出・キャッシュ・取得ヘルパー
# ==============================================================================
def _extract_motor2ren_from_html_and_block(
    html_text: str,
    boat_no: int,
    text_block: str,
    tail: str,
) -> str:
    """
    1艇分のテキスト/HTMLからモーター2連率（xx.xx）を特定する。
    [全国2連率, 全国3連率, 当地2連率, 当地3連率, モータ2連率, モータ3連率, ボート2連率, ボート3連率]
    の並び順（index 4）を優先して取得する。
    """
    pct_matches = re.findall(r"(?<!\d)(\d{1,3}\.\d{2})\s*%", tail or text_block)
    for cand in pct_matches:
        val = float(cand)
        if 0.0 <= val <= 100.0:
            return f"{val:.2f}"

    src_txt = tail if tail else text_block
    dec_all = re.findall(r"(?<!\d)(\d{1,2}\.\d{2})(?!\d)", src_txt)

    if len(dec_all) >= 8:
        eight = dec_all[-8:]
        return f"{float(eight[4]):.2f}"

    rate_candidates = [x for x in dec_all if 10.0 <= float(x) <= 99.99]
    if len(rate_candidates) >= 5:
        return f"{float(rate_candidates[4]):.2f}"
    if len(rate_candidates) >= 3:
        return f"{float(rate_candidates[2]):.2f}"
    if rate_candidates:
        return f"{float(rate_candidates[0]):.2f}"

    return ""


def _ensure_store_root() -> Dict[str, Any]:
    root = st.session_state.setdefault("_boatrace_data_store", {})
    if not isinstance(root, dict):
        root = {}
        st.session_state["_boatrace_data_store"] = root
    return root


def _ensure_venue_rank_cache(venue: str) -> Dict[int, Dict[int, str]]:
    root = _ensure_store_root()
    v_store = root.setdefault(venue, {})
    return v_store.setdefault("ranks", {r: {b: "" for b in range(1, 7)} for r in range(1, 13)})


def _ensure_venue_motor_exhibit_cache(
    venue: str,
) -> Tuple[Dict[int, Dict[int, str]], Dict[int, Dict[int, str]]]:
    root = _ensure_store_root()
    v_store = root.setdefault(venue, {})
    m_cache = v_store.setdefault("motors", {r: {b: "" for b in range(1, 7)} for r in range(1, 13)})
    e_cache = v_store.setdefault("exhibits", {r: {b: "" for b in range(1, 7)} for r in range(1, 13)})
    return m_cache, e_cache


def _ensure_venue_winrate_cache(venue: str) -> Dict[int, Dict[int, str]]:
    root = _ensure_store_root()
    v_store = root.setdefault(venue, {})
    return v_store.setdefault("winrates", {r: {b: "" for b in range(1, 7)} for r in range(1, 13)})


def _ensure_race_results_cache(venue: str) -> Dict[str, str]:
    root = _ensure_store_root()
    v_store = root.setdefault(venue, {})
    return v_store.setdefault("results", {col: "" for col in COLUMNS})


def _sync_race_keys_from_cache(venue: str, race_no: int) -> None:
    r_cache = _ensure_venue_rank_cache(venue)
    m_cache, e_cache = _ensure_venue_motor_exhibit_cache(venue)
    w_cache = _ensure_venue_winrate_cache(venue)
    st.session_state["_active_race_snapshot"] = {
        "venue": venue,
        "race_no": race_no,
        "ranks": r_cache.get(race_no, {}),
        "motors": m_cache.get(race_no, {}),
        "exhibits": e_cache.get(race_no, {}),
        "winrates": w_cache.get(race_no, {}),
    }


def apply_draft_bulk_text_to_cache(venue: str, bulk_text: str) -> None:
    """1R〜12Rのランク一括テキストをキャッシュへ反映する。"""
    r_cache = _ensure_venue_rank_cache(venue)
    for line in str(bulk_text or "").splitlines():
        m = re.match(r"^\s*([1-9]|1[0-2])\s*R?\s*[:：]\s*(.+)$", line, flags=re.IGNORECASE)
        if not m:
            continue
        r_no = int(m.group(1))
        parts = [p.strip().upper() for p in re.split(r"[,、/\s]+", m.group(2).strip()) if p.strip()]
        for idx, b_no in enumerate(range(1, 7)):
            if idx < len(parts) and parts[idx] in RANK_BASE_SCORES:
                r_cache[r_no][b_no] = parts[idx]


if "get_active_venues_cached" not in globals():
    def get_active_venues_cached(race_date_str: str) -> List[str]:
        return list(VENUES)


if "load_venue_draft" not in globals():
    def load_venue_draft(
        venue: str,
        default_date: str,
        pull_github: bool = True,
        guest_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        drafts_by_key = st.session_state.setdefault("_drafts_by_date_venue", {})
        key = f"{default_date}_{venue}"
        saved = drafts_by_key.get(key)
        if isinstance(saved, dict):
            return saved
        return {
            "date": default_date,
            "venue": venue,
            "bulk_ranks": "",
            "motors": {},
            "exhibits": {},
            "winrates": {},
            "races": {},
        }


def _save_current_draft(venue: str, race_date_str: str) -> None:
    drafts_by_key = st.session_state.setdefault("_drafts_by_date_venue", {})
    r_cache = _ensure_venue_rank_cache(venue)
    m_cache, e_cache = _ensure_venue_motor_exhibit_cache(venue)
    w_cache = _ensure_venue_winrate_cache(venue)
    res_cache = _ensure_race_results_cache(venue)

    drafts_by_key[f"{race_date_str}_{venue}"] = {
        "date": race_date_str,
        "venue": venue,
        "bulk_ranks": str(st.session_state.get("bulk_ranks_text") or ""),
        "motors": {str(r): dict(m_cache[r]) for r in range(1, 13)},
        "exhibits": {str(r): dict(e_cache[r]) for r in range(1, 13)},
        "winrates": {str(r): dict(w_cache[r]) for r in range(1, 13)},
        "races": dict(res_cache),
    }


def _populate_sample_or_parsed_race(venue: str, race_no: int) -> Dict[int, Dict[str, str]]:
    r_cache = _ensure_venue_rank_cache(venue)
    m_cache, e_cache = _ensure_venue_motor_exhibit_cache(venue)
    w_cache = _ensure_venue_winrate_cache(venue)

    boats: Dict[int, Dict[str, str]] = {}
    for b_no in range(1, 7):
        boats[b_no] = {
            "rank": r_cache[race_no].get(b_no) or "",
            "winrate": w_cache[race_no].get(b_no) or "",
            "motor2ren": m_cache[race_no].get(b_no) or "",
            "exhibit": e_cache[race_no].get(b_no) or "",
        }
    return boats


if "fetch_single_race_data_fast" not in globals():
    def fetch_single_race_data_fast(
        venue: str,
        race_date: str,
        race_no: int,
        include_exhibit: bool = True,
        include_result: bool = True,
        guest_id: Optional[str] = None,
        push_github_on_finish: bool = False,
    ) -> Tuple[bool, str]:
        boats = _populate_sample_or_parsed_race(venue, race_no)
        st.session_state["_last_parsed_items"] = {
            "venue": venue,
            "race_date": race_date,
            "race_no": race_no,
            "boats": boats,
        }
        _save_current_draft(venue, race_date)
        return True, f"{venue} {race_no}R（{race_date}）の抽出データを反映しました。"


if "fetch_all_12r_bulk_fast" not in globals():
    def fetch_all_12r_bulk_fast(
        venue: str,
        race_date: str,
        guest_id: Optional[str] = None,
        push_github_on_finish: bool = False,
    ) -> Tuple[int, int, List[str]]:
        logs: List[str] = []
        for r_no in range(1, 13):
            _populate_sample_or_parsed_race(venue, r_no)
            logs.append(f"{r_no}R反映完了")
        cur_r = int(st.session_state.get("target_race_no", 1) or 1)
        st.session_state["_last_parsed_items"] = {
            "venue": venue,
            "race_date": race_date,
            "race_no": cur_r,
            "boats": _populate_sample_or_parsed_race(venue, cur_r),
        }
        _save_current_draft(venue, race_date)
        return 12, 12, logs


if "fetch_available_exhibits_fast" not in globals():
    def fetch_available_exhibits_fast(
        venue: str,
        race_date: str,
        guest_id: Optional[str] = None,
        push_github_on_finish: bool = False,
    ) -> Tuple[int, List[str]]:
        _, e_cache = _ensure_venue_motor_exhibit_cache(venue)
        count = 0
        logs: List[str] = []
        for r_no in range(1, 13):
            if any(str(e_cache[r_no].get(b) or "").strip() for b in range(1, 7)):
                count += 1
                logs.append(f"{r_no}R展示反映")
        _save_current_draft(venue, race_date)
        return count, logs


# ==============================================================================
# 3. 予想エンジン（4指標＋枠番＋1号艇逃げ指数＋逃げ低時頭除外/穴目優先＋全24場補正）
# ==============================================================================
def _parse_float_safe(val: object, default: float = 0.0) -> float:
    try:
        s = str(val or "").strip()
        if not s or s == "-":
            return default
        return float(s)
    except (ValueError, TypeError):
        return default


def _calc_nige_reliability_1st(
    ranks: Dict[int, str],
    winrates: Dict[int, str],
    motor_2ren: Dict[int, str],
    exhibits: Dict[int, str],
) -> float:
    """1号艇の逃げやすさ（0.0〜1.0）を4指標から算出する。"""
    rk1 = str(ranks.get(1) or "").strip().upper()
    rk_factor = {"A1": 1.0, "A2": 0.72, "B1": 0.45, "B2": 0.20}.get(rk1, 0.35)

    wr1 = _parse_float_safe(winrates.get(1), default=0.0)
    wr_factor = max(0.0, min(wr1 / 7.50, 1.0))

    m2_1 = _parse_float_safe(motor_2ren.get(1), default=0.0)
    m2_factor = max(0.0, min(m2_1 / 55.0, 1.0))

    ex_vals = {b: _parse_float_safe(exhibits.get(b), default=-1.0) for b in range(1, 7)}
    valid_ex = [v for v in ex_vals.values() if 6.0 <= v <= 8.0]
    if valid_ex and 6.0 <= ex_vals[1] <= 8.0:
        fastest = min(valid_ex)
        diff = max(0.0, ex_vals[1] - fastest)
        ex_factor = max(0.15, 1.0 - (diff / 0.10) * 0.25)
    else:
        ex_factor = 0.50

    reliability = (
        rk_factor * 0.35
        + wr_factor * 0.30
        + m2_factor * 0.20
        + ex_factor * 0.15
    )
    return max(0.0, min(1.0, reliability))


def calculate_boat_scores_with_venue(
    venue: str,
    ranks: Dict[int, str],
    winrates: Dict[int, str],
    motor_2ren: Dict[int, str],
    exhibits: Dict[int, str],
    weights: Optional[Dict[str, float]] = None,
    frame_bonus_map: Optional[Dict[int, float]] = None,
    max_nige_bonus: float = 14.0,
) -> Tuple[Dict[int, float], float]:
    """
    4指標 + 枠番補正 + 1号艇逃げやすさ補正 + 会場特性を反映した各艇スコアと、
    会場補正後の1号艇逃げやすさ指数（0〜100）を返す。
    """
    w = weights or {
        "rank": 0.30,
        "winrate": 0.25,
        "motor": 0.25,
        "exhibit": 0.20,
    }
    f_bonus = frame_bonus_map or FRAME_BASE_BONUS
    profile = get_venue_profile(venue)
    nige_mult = float(profile.get("nige_mult", 1.0))
    venue_frame_adj = profile.get("frame_adj") if isinstance(profile.get("frame_adj"), dict) else {}

    ex_vals: Dict[int, float] = {}
    valid_ex: List[float] = []
    for b in range(1, 7):
        v = _parse_float_safe(exhibits.get(b), default=-1.0)
        ex_vals[b] = v
        if 6.0 <= v <= 8.0:
            valid_ex.append(v)

    fastest_ex = min(valid_ex) if valid_ex else None
    raw_nige_rel = _calc_nige_reliability_1st(ranks, winrates, motor_2ren, exhibits)
    nige_bonus_1st = round(raw_nige_rel * max_nige_bonus * nige_mult, 2)
    adjusted_nige_index = max(0.0, min(100.0, round(raw_nige_rel * 100.0 * nige_mult, 1)))

    scores: Dict[int, float] = {}
    for b in range(1, 7):
        rk_str = str(ranks.get(b) or "").strip().upper()
        s_rank = RANK_BASE_SCORES.get(rk_str, 0.0)

        wr_val = _parse_float_safe(winrates.get(b), default=0.0)
        s_winrate = max(0.0, min(wr_val / 8.50, 1.0)) * 100.0

        m2_val = _parse_float_safe(motor_2ren.get(b), default=0.0)
        s_motor = max(0.0, min(m2_val / 60.0, 1.0)) * 100.0

        if fastest_ex is not None and 6.0 <= ex_vals[b] <= 8.0:
            diff_sec = max(0.0, ex_vals[b] - fastest_ex)
            s_exhibit = max(10.0, 100.0 - (diff_sec / 0.15) * 45.0)
        else:
            s_exhibit = 40.0

        base_4 = (
            s_rank * w.get("rank", 0.30)
            + s_winrate * w.get("winrate", 0.25)
            + s_motor * w.get("motor", 0.25)
            + s_exhibit * w.get("exhibit", 0.20)
        )

        total = (
            base_4
            + float(f_bonus.get(b, 0.0))
            + float(venue_frame_adj.get(b, 0.0))
            + (nige_bonus_1st if b == 1 else 0.0)
        )
        scores[b] = round(max(1.0, total), 2)

    return scores, adjusted_nige_index


def build_sanrentan_predictions_with_venue(
    venue: str,
    boat_scores: Dict[int, float],
    nige_index: float,
    low_nige_threshold: float = 45.0,
    exclude_1st_on_low_nige: bool = True,
    prioritize_ana_on_low_nige: bool = True,
) -> Dict[str, Any]:
    """
    会場の荒れやすさ（upset_boost）と1号艇逃げやすさ指数を加味して
    3連単（本命・中穴・大穴）を生成する。
    """
    profile = get_venue_profile(venue)
    upset_boost = float(profile.get("upset_boost", 1.0))
    effective_threshold = float(low_nige_threshold) * upset_boost
    is_low_nige = float(nige_index) < effective_threshold

    total_s = sum(max(0.1, float(boat_scores.get(b, 0.0))) for b in range(1, 7))
    probs = {
        b: max(0.1, float(boat_scores.get(b, 0.0))) / total_s
        for b in range(1, 7)
    }

    combos_all: List[Tuple[str, float]] = []
    for b1, b2, b3 in itertools.permutations(range(1, 7), 3):
        if is_low_nige and exclude_1st_on_low_nige and b1 == 1:
            continue

        p1 = probs[b1]
        p2 = probs[b2] / max(1e-6, (1.0 - p1))
        p3 = probs[b3] / max(1e-6, (1.0 - p1 - probs[b2]))
        base_combo_score = (p1 * 0.55 + p2 * 0.30 + p3 * 0.15) * 100.0

        upset_factor = (
            (1.0 - p1) * 45.0
            + (1.0 - probs[b2]) * 20.0
            + (1.0 - probs[b3]) * 10.0
            + max(0, b1 - 2) * 4.0
        ) * upset_boost

        if is_low_nige and prioritize_ana_on_low_nige:
            final_score = base_combo_score * 0.55 + upset_factor * 0.85
        else:
            final_score = base_combo_score + upset_factor * max(0.0, (upset_boost - 1.0) * 0.5)

        combos_all.append((f"{b1}-{b2}-{b3}", round(final_score, 2)))

    if not combos_all:
        for b1, b2, b3 in itertools.permutations(range(1, 7), 3):
            p1 = probs[b1]
            p2 = probs[b2] / max(1e-6, (1.0 - p1))
            p3 = probs[b3] / max(1e-6, (1.0 - p1 - probs[b2]))
            sc = round((p1 * 0.55 + p2 * 0.30 + p3 * 0.15) * 100.0, 2)
            combos_all.append((f"{b1}-{b2}-{b3}", sc))

    combos_all.sort(key=lambda x: x[1], reverse=True)

    if is_low_nige and prioritize_ana_on_low_nige:
        honmei = combos_all[:4]
        chuuana = combos_all[4:12]
        ooana = combos_all[12:22]
    else:
        honmei = combos_all[:5]
        chuuana = combos_all[5:12]
        ooana = combos_all[12:20]

    return {
        "venue": venue,
        "venue_note": str(profile.get("note") or ""),
        "is_low_nige_mode": is_low_nige,
        "nige_index": round(float(nige_index), 1),
        "effective_threshold": round(effective_threshold, 1),
        "excluded_1st_boat": bool(is_low_nige and exclude_1st_on_low_nige),
        "本命": honmei,
        "中穴": chuuana,
        "大穴": ooana,
    }


# ==============================================================================
# 4. 確定3連単の正規化と的中照合
# ==============================================================================
def normalize_sanrentan_result(raw_result: object) -> Optional[str]:
    """確定3連単文字列を '1-3-4' 形式に正規化する。"""
    if raw_result is None:
        return None
    s = str(raw_result).strip()
    if not s or s in {"-", "未確定", "中止", "不成立"}:
        return None

    tokens = re.findall(r"[1-6]", s)
    if len(tokens) < 3:
        return None

    b1, b2, b3 = int(tokens[0]), int(tokens[1]), int(tokens[2])
    if len({b1, b2, b3}) < 3:
        return None

    return f"{b1}-{b2}-{b3}"


def _extract_combo_set(items: object) -> List[str]:
    if not items or not isinstance(items, Iterable):
        return []
    out: List[str] = []
    for item in items:
        if isinstance(item, (tuple, list)) and len(item) >= 1:
            norm = normalize_sanrentan_result(item[0])
        else:
            norm = normalize_sanrentan_result(item)
        if norm and norm not in out:
            out.append(norm)
    return out


def check_sanrentan_hit(
    actual_result: object,
    predictions: Dict[str, Any],
    categories: Sequence[str] = ("本命", "中穴", "大穴"),
) -> Dict[str, Any]:
    """確定3連単結果と予想（本命・中穴・大穴）を照合し、的中有無と詳細を返す。"""
    norm_actual = normalize_sanrentan_result(actual_result)
    cat_combos: Dict[str, List[str]] = {
        cat: _extract_combo_set(predictions.get(cat))
        for cat in categories
    }

    if not norm_actual:
        return {
            "has_result": False,
            "actual": None,
            "is_hit": False,
            "hit_categories": [],
            "primary_category": None,
            "matched_combo": None,
            "near_miss_note": "確定3連単が未取得または未確定です。",
            "cat_combos": cat_combos,
        }

    hit_categories: List[str] = [
        cat for cat in categories if norm_actual in cat_combos.get(cat, [])
    ]
    is_hit = len(hit_categories) > 0
    primary_category = hit_categories[0] if is_hit else None

    near_miss_note = ""
    if not is_hit:
        a1, a2, a3 = norm_actual.split("-")
        all_predicted = [c for lst in cat_combos.values() for c in lst]
        first_hits = [c for c in all_predicted if c.startswith(f"{a1}-")]
        one_two_hits = [c for c in all_predicted if c.startswith(f"{a1}-{a2}-")]
        actual_set = {a1, a2, a3}
        box_hits = [c for c in all_predicted if set(c.split("-")) == actual_set]

        if one_two_hits:
            near_miss_note = f"1-2着（{a1}-{a2}）までは候補内にあり（3着違い）"
        elif box_hits:
            near_miss_note = f"3艇の組み合わせ（{actual_set}）は候補内にあり（着順違い）"
        elif first_hits:
            near_miss_note = f"1着（{a1}号艇）は候補内にあり"
        else:
            near_miss_note = "予想候補外（波乱・別展開）"

    return {
        "has_result": True,
        "actual": norm_actual,
        "is_hit": is_hit,
        "hit_categories": hit_categories,
        "primary_category": primary_category,
        "matched_combo": norm_actual if is_hit else None,
        "near_miss_note": near_miss_note,
        "cat_combos": cat_combos,
    }


# ==============================================================================
# 5. 最上部カレンダー・開催場3列ボタン・レース4列ボタン・取得3ボタン・予想表示
# ==============================================================================
def venue_select_key(ymd_dash: str) -> str:
    return f"venue_selectbox_{ymd_dash}"


def _apply_draft_to_session_and_caches(
    venue: str,
    race_date_str: str,
    guest_id: Optional[str] = None,
) -> None:
    draft = load_venue_draft(
        venue=venue,
        default_date=race_date_str,
        pull_github=True,
        guest_id=guest_id,
    )

    r_cache = _ensure_venue_rank_cache(venue)
    m_cache, e_cache = _ensure_venue_motor_exhibit_cache(venue)
    w_cache = _ensure_venue_winrate_cache(venue)
    res_cache = _ensure_race_results_cache(venue)

    for r_no in range(1, 13):
        for b_no in range(1, 7):
            r_cache[r_no][b_no] = ""
            m_cache[r_no][b_no] = ""
            e_cache[r_no][b_no] = ""
            w_cache[r_no][b_no] = ""

    bulk_ranks = str(draft.get("bulk_ranks") or "")
    st.session_state["bulk_ranks_text"] = bulk_ranks
    if bulk_ranks.strip():
        apply_draft_bulk_text_to_cache(venue, bulk_ranks)

    motors_map = draft.get("motors") if isinstance(draft.get("motors"), dict) else {}
    exhibits_map = draft.get("exhibits") if isinstance(draft.get("exhibits"), dict) else {}
    winrates_map = draft.get("winrates") if isinstance(draft.get("winrates"), dict) else {}
    races_map = draft.get("races") if isinstance(draft.get("races"), dict) else {}

    for r_no in range(1, 13):
        rk_str = str(r_no)
        m_boats = motors_map.get(rk_str) if isinstance(motors_map.get(rk_str), dict) else {}
        e_boats = exhibits_map.get(rk_str) if isinstance(exhibits_map.get(rk_str), dict) else {}
        w_boats = winrates_map.get(rk_str) if isinstance(winrates_map.get(rk_str), dict) else {}

        for b_no in range(1, 7):
            bk_str = str(b_no)
            if m_boats.get(bk_str):
                m_cache[r_no][b_no] = str(m_boats[bk_str]).strip()
            if e_boats.get(bk_str):
                e_cache[r_no][b_no] = str(e_boats[bk_str]).strip()
            if w_boats.get(bk_str):
                w_cache[r_no][b_no] = str(w_boats[bk_str]).strip()

        col_name = COLUMNS[r_no - 1]
        r_val = str(races_map.get(col_name) or "").strip()
        res_cache[col_name] = r_val
        st.session_state[f"race_{col_name}"] = r_val
        st.session_state[f"result_page_input_{venue}_{r_no}"] = r_val

    cur_r = int(st.session_state.get("target_race_no", 1) or 1)
    cur_r = max(1, min(12, cur_r))
    _sync_race_keys_from_cache(venue, cur_r)


def _sync_date_and_dependent_state(
    new_date: datetime.date,
    guest_id: Optional[str] = None,
) -> None:
    ymd_dash = new_date.strftime("%Y-%m-%d")
    ymd_compact = new_date.strftime("%Y%m%d")

    st.session_state["top_race_date"] = new_date
    st.session_state["race_date"] = ymd_dash
    st.session_state["target_date"] = ymd_dash
    st.session_state["hd"] = ymd_compact

    st.session_state.pop("_active_venues_date", None)
    st.session_state.pop("_active_venues_list", None)
    active_venues = get_active_venues_cached(ymd_dash)
    choices = active_venues if active_venues else list(VENUES)

    current_venue = str(
        st.session_state.get("selected_venue")
        or st.session_state.get("venue")
        or ""
    ).strip()
    if current_venue not in choices:
        current_venue = choices[0]

    st.session_state["selected_venue"] = current_venue
    st.session_state["venue"] = current_venue
    st.session_state[venue_select_key(ymd_dash)] = current_venue

    st.session_state.pop("_last_parsed_items", None)
    st.session_state.pop("_last_parsed_preview", None)
    _apply_draft_to_session_and_caches(
        venue=current_venue,
        race_date_str=ymd_dash,
        guest_id=guest_id,
    )


def _on_top_calendar_change() -> None:
    picked = st.session_state.get("top_race_date")
    if isinstance(picked, datetime.datetime):
        picked = picked.date()
    if isinstance(picked, datetime.date):
        _sync_date_and_dependent_state(picked, guest_id=st.session_state.get("guest_id"))


def _select_venue_button(venue_name: str, ymd_dash: str) -> None:
    picked_venue = str(venue_name or "").strip()
    if not picked_venue:
        return
    st.session_state["selected_venue"] = picked_venue
    st.session_state["venue"] = picked_venue
    st.session_state[venue_select_key(ymd_dash)] = picked_venue
    st.session_state.pop("_last_parsed_items", None)
    st.session_state.pop("_last_parsed_preview", None)
    _apply_draft_to_session_and_caches(
        venue=picked_venue,
        race_date_str=ymd_dash,
        guest_id=st.session_state.get("guest_id"),
    )


def _select_race_button(venue_name: str, race_no: int) -> None:
    r_no = max(1, min(12, int(race_no)))
    st.session_state["target_race_no"] = r_no
    st.session_state["race_no"] = r_no
    if venue_name:
        _sync_race_keys_from_cache(venue_name, r_no)


def render_top_date_calendar(guest_id: Optional[str] = None) -> str:
    today_date = datetime.date.today()

    if "_top_calendar_initialized" not in st.session_state:
        st.session_state["_top_calendar_initialized"] = True
        _sync_date_and_dependent_state(today_date, guest_id=guest_id)

    top_c1, top_c2 = st.columns([2, 3])
    with top_c1:
        selected_date = st.date_input(
            "📅 開催日",
            key="top_race_date",
            format="YYYY-MM-DD",
            on_change=_on_top_calendar_change,
        )

    if isinstance(selected_date, datetime.datetime):
        selected_date = selected_date.date()
    ymd_dash = (
        selected_date.strftime("%Y-%m-%d")
        if isinstance(selected_date, datetime.date)
        else today_date.strftime("%Y-%m-%d")
    )
    st.session_state["race_date"] = ymd_dash
    st.session_state["target_date"] = ymd_dash
    st.session_state["hd"] = ymd_dash.replace("-", "")

    active_venues = get_active_venues_cached(ymd_dash)
    with top_c2:
        st.caption(
            f"取得対象日: `{ymd_dash}` ／ 開催場: {'・'.join(active_venues[:6]) if active_venues else '未取得'}"
        )

    return ymd_dash


def render_venue_buttons_3cols(ymd_dash: str) -> str:
    """開催場ボタンを3列固定で描画し、選択中の開催場名を返す。"""
    active_venues = get_active_venues_cached(ymd_dash)
    choices = active_venues if active_venues else list(VENUES)

    current_venue = str(
        st.session_state.get("selected_venue")
        or st.session_state.get("venue")
        or choices[0]
    ).strip()
    if current_venue not in choices:
        current_venue = choices[0]

    st.session_state["selected_venue"] = current_venue
    st.session_state["venue"] = current_venue

    st.markdown("**🏟️ 開催場選択**")
    for start_idx in range(0, len(choices), 3):
        row_venues = choices[start_idx : start_idx + 3]
        cols = st.columns(len(row_venues))
        for col, v_name in zip(cols, row_venues):
            is_active = v_name == current_venue
            btn_label = f"✅ {v_name}" if is_active else v_name
            btn_type = "primary" if is_active else "secondary"
            with col:
                if st.button(
                    btn_label,
                    key=f"venue_btn_{ymd_dash}_{v_name}",
                    type=btn_type,
                    use_container_width=True,
                ):
                    _select_venue_button(v_name, ymd_dash)
                    st.rerun()

    return str(st.session_state.get("selected_venue") or current_venue)


def render_race_no_buttons_4cols(venue_name: str) -> int:
    """1R〜12Rのボタンを4列固定で描画し、選択中のレース番号（1〜12）を返す。"""
    current_race = int(st.session_state.get("target_race_no", 1) or 1)
    current_race = max(1, min(12, current_race))
    st.session_state["target_race_no"] = current_race
    st.session_state["race_no"] = current_race

    st.markdown("**🏁 レース選択**")
    for start_r in range(1, 13, 4):
        race_chunk = list(range(start_r, min(13, start_r + 4)))
        cols = st.columns(4)
        for col, r_no in zip(cols, race_chunk):
            is_active = r_no == current_race
            btn_label = f"▶ {r_no}R" if is_active else f"{r_no}R"
            btn_type = "primary" if is_active else "secondary"
            with col:
                if st.button(
                    btn_label,
                    key=f"race_btn_{venue_name}_{r_no}",
                    type=btn_type,
                    use_container_width=True,
                ):
                    _select_race_button(venue_name, r_no)
                    st.rerun()

    return int(st.session_state.get("target_race_no", current_race) or current_race)


def render_clean_fetch_and_summary(
    venue: str,
    race_date_str: str,
    race_no: int,
    guest_id: Optional[str] = None,
    push_github_on_finish: bool = False,
) -> None:
    cur_venue = str(
        venue
        or st.session_state.get("selected_venue")
        or st.session_state.get("venue")
        or ""
    ).strip()
    cur_date = str(
        race_date_str
        or st.session_state.get("race_date")
        or datetime.date.today().strftime("%Y-%m-%d")
    ).strip()
    cur_race = max(1, min(12, int(race_no or st.session_state.get("target_race_no", 1) or 1)))

    btn_single_key = f"btn_fetch_single_{cur_venue}_{cur_date}_{cur_race}"
    btn_bulk_key = f"btn_fetch_bulk12_{cur_venue}_{cur_date}"
    btn_exhibit_key = f"btn_fetch_exhibits12_{cur_venue}_{cur_date}"

    col_single, col_bulk = st.columns(2)

    with col_single:
        single_label = f"📥 {cur_venue} {cur_race}R（{cur_date}）のデータだけ取得"
        if st.button(single_label, key=btn_single_key, use_container_width=True):
            with st.spinner(f"{cur_venue} {cur_race}R（{cur_date}）を取得中..."):
                ok, msg = fetch_single_race_data_fast(
                    venue=cur_venue,
                    race_date=cur_date,
                    race_no=cur_race,
                    include_exhibit=True,
                    include_result=True,
                    guest_id=guest_id,
                    push_github_on_finish=push_github_on_finish,
                )
            st.session_state["_last_fetch_status"] = ("success" if ok else "warning", msg)
            st.rerun()

    with col_bulk:
        bulk_label = f"📦 {cur_venue} 全12R 一括取得（{cur_date}）"
        if st.button(bulk_label, key=btn_bulk_key, use_container_width=True):
            r_ok, res_ok, _ = fetch_all_12r_bulk_fast(
                venue=cur_venue,
                race_date=cur_date,
                guest_id=guest_id,
                push_github_on_finish=push_github_on_finish,
            )
            st.session_state["_last_fetch_status"] = (
                "success",
                f"{cur_venue}（{cur_date}）全12R完了：出走表 {r_ok}/12R、結果 {res_ok}/12R",
            )
            st.rerun()

    exhibit_label = f"⏱️ {cur_venue} 展示タイム一括取得（{cur_date}）"
    if st.button(exhibit_label, key=btn_exhibit_key, use_container_width=True):
        ex_ok, _ = fetch_available_exhibits_fast(
            venue=cur_venue,
            race_date=cur_date,
            guest_id=guest_id,
            push_github_on_finish=push_github_on_finish,
        )
        st.session_state["_last_fetch_status"] = (
            "success" if ex_ok > 0 else "info",
            f"{cur_venue}（{cur_date}）展示タイム反映：{ex_ok}/12R",
        )
        st.rerun()

    status_info = st.session_state.get("_last_fetch_status")
    if isinstance(status_info, tuple) and len(status_info) == 2:
        level, text_msg = status_info
        if level == "success":
            st.success(text_msg)
        elif level == "warning":
            st.warning(text_msg)
        else:
            st.info(text_msg)

    last_parsed = st.session_state.get("_last_parsed_items")
    if (
        isinstance(last_parsed, dict)
        and last_parsed.get("venue") == cur_venue
        and int(last_parsed.get("race_no", 0) or 0) == cur_race
    ):
        boats_map = last_parsed.get("boats") if isinstance(last_parsed.get("boats"), dict) else {}
        if boats_map:
            with st.expander("🔍 直近の抽出データ内訳", expanded=False):
                for b_no in range(1, 7):
                    info = boats_map.get(b_no) or boats_map.get(str(b_no)) or {}
                    rk = info.get("rank") or "-"
                    wr = info.get("winrate") or "-"
                    m2 = info.get("motor2ren") or "-"
                    st.write(f"{b_no}号艇: ランク={rk} / 勝率={wr} / 2連率={m2}")


def render_prediction_and_hit_section(venue: str, race_date_str: str, race_no: int) -> None:
    r_cache = _ensure_venue_rank_cache(venue)
    m_cache, e_cache = _ensure_venue_motor_exhibit_cache(venue)
    w_cache = _ensure_venue_winrate_cache(venue)
    res_cache = _ensure_race_results_cache(venue)

    ranks = r_cache.get(race_no, {b: "" for b in range(1, 7)})
    motors = m_cache.get(race_no, {b: "" for b in range(1, 7)})
    exhibits = e_cache.get(race_no, {b: "" for b in range(1, 7)})
    winrates = w_cache.get(race_no, {b: "" for b in range(1, 7)})

    scores, nige_idx = calculate_boat_scores_with_venue(
        venue=venue,
        ranks=ranks,
        winrates=winrates,
        motor_2ren=motors,
        exhibits=exhibits,
    )
    pred = build_sanrentan_predictions_with_venue(
        venue=venue,
        boat_scores=scores,
        nige_index=nige_idx,
    )

    st.subheader(f"🎯 {venue} {race_no}R 予想（{race_date_str}）")
    st.caption(f"水面特徴: {pred.get('venue_note') or '-'}")

    m1, m2, m3 = st.columns(3)
    m1.metric("1号艇 逃げ指数", f"{pred['nige_index']} 点")
    m2.metric("逃げ低しきい値", f"{pred['effective_threshold']} 点")
    m3.metric("1号艇 頭除外", "あり" if pred["excluded_1st_boat"] else "なし")

    st.write("各艇スコア:", {f"{b}号艇": scores[b] for b in range(1, 7)})

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**本命**")
        for combo, sc in pred["本命"]:
            st.write(f"`{combo}`（{sc}）")
    with c2:
        st.markdown("**中穴**")
        for combo, sc in pred["中穴"]:
            st.write(f"`{combo}`（{sc}）")
    with c3:
        st.markdown("**大穴**")
        for combo, sc in pred["大穴"]:
            st.write(f"`{combo}`（{sc}）")

    col_name = COLUMNS[race_no - 1]
    actual_raw = res_cache.get(col_name) or st.session_state.get(f"race_{col_name}") or ""
    hit_info = check_sanrentan_hit(actual_raw, pred)

    st.markdown("---")
    if not hit_info["has_result"]:
        st.info("確定3連単結果が未取得・未確定のため、照合待ちです。")
    elif hit_info["is_hit"]:
        cats_str = "・".join(hit_info["hit_categories"])
        st.success(f"🎉 的中！確定 `{hit_info['actual']}`（{cats_str}）")
    else:
        st.warning(f"不的中：確定 `{hit_info['actual']}` ／ {hit_info['near_miss_note']}")


def main() -> None:
    st.set_page_config(page_title="Boatrace Predictor", layout="wide")
    guest_id = st.session_state.get("guest_id")

    race_date_str = render_top_date_calendar(guest_id=guest_id)
    selected_venue = render_venue_buttons_3cols(race_date_str)
    race_no = render_race_no_buttons_4cols(selected_venue)

    render_clean_fetch_and_summary(
        venue=selected_venue,
        race_date_str=race_date_str,
        race_no=int(race_no),
        guest_id=guest_id,
    )

    render_prediction_and_hit_section(
        venue=selected_venue,
        race_date_str=race_date_str,
        race_no=int(race_no),
    )


if __name__ == "__main__":
    main()
    
