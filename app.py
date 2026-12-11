import base64
import io
import json
import re
from datetime import date

import pandas as pd
import requests
import streamlit as st
from bs4 import BeautifulSoup

APP_TITLE = "競艇当てるくん"

VENUES = {
    "01": "桐生", "02": "戸田", "03": "江戸川", "04": "平和島", "05": "多摩川", "06": "浜名湖",
    "07": "蒲郡", "08": "常滑", "09": "津", "10": "三国", "11": "びわこ", "12": "住之江",
    "13": "尼崎", "14": "鳴門", "15": "丸亀", "16": "児島", "17": "宮島", "18": "徳山",
    "19": "下関", "20": "若松", "21": "芦屋", "22": "福岡", "23": "唐津", "24": "大村",
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
}

WEIGHTS = {
    "win_rate": 30.0,
    "rank": 20.0,
    "lane": 10.0,
    "motor_2ren": 10.0,
    "exhibition": 10.0,
    "history": 10.0,
    "venue": 10.0,
}

RANK_RATIO = {"A1": 1.00, "A2": 0.75, "B1": 0.45, "B2": 0.20, "-": 0.50}
BASE_LANE_RATIO = {1: 1.00, 2: 0.62, 3: 0.52, 4: 0.42, 5: 0.26, 6: 0.14}

VENUE_PROFILES = {
    "02": {
        "lane_mult": {1: 0.85, 2: 0.95, 3: 1.15, 4: 1.20, 5: 1.10, 6: 1.00},
        "hole_boost": 1.15,
    },
    "03": {
        "lane_mult": {1: 0.90, 2: 1.05, 3: 1.10, 4: 1.05, 5: 0.95, 6: 0.90},
        "hole_boost": 1.10,
    },
    "24": {
        "lane_mult": {1: 1.20, 2: 1.00, 3: 0.90, 4: 0.85, 5: 0.75, 6: 0.65},
        "hole_boost": 0.90,
    },
}


def get_github_config():
    gh = st.secrets.get("github") if hasattr(st, "secrets") else None
    if not gh:
        return None
    token = str(gh.get("token", "")).strip()
    owner = str(gh.get("owner", "")).strip()
    repo = str(gh.get("repo", "")).strip()
    branch = str(gh.get("branch", "main")).strip() or "main"
    base_dir = str(gh.get("base_dir", "data/boatrace")).strip().strip("/")
    if not token or not owner or not repo:
        return None
    return {
        "token": token,
        "owner": owner,
        "repo": repo,
        "branch": branch,
        "base_dir": base_dir,
    }


def _gh_headers(token: str):
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }


def github_put_file(rel_path: str, content_text: str, message: str):
    cfg = get_github_config()
    if not cfg:
        return False, "GitHub 未設定のため保存はスキップされました"

    full_path = f"{cfg['base_dir']}/{rel_path.lstrip('/')}" if cfg["base_dir"] else rel_path.lstrip("/")
    url = f"https://api.github.com/repos/{cfg['owner']}/{cfg['repo']}/contents/{full_path}"
    api_headers = _gh_headers(cfg["token"])

    sha = None
    get_res = requests.get(url, headers=api_headers, params={"ref": cfg["branch"]}, timeout=15)
    if get_res.status_code == 200:
        sha = get_res.json().get("sha")

    payload = {
        "message": message,
        "content": base64.b64encode(content_text.encode("utf-8")).decode("ascii"),
        "branch": cfg["branch"],
    }
    if sha:
        payload["sha"] = sha

    put_res = requests.put(url, headers=api_headers, json=payload, timeout=20)
    if put_res.status_code in (200, 201):
        return True, f"GitHub 保存完了: {full_path}"
    return False, f"GitHub API エラー ({put_res.status_code}): {put_res.text[:200]}"


def github_load_json_folder(folder: str = "drafts"):
    cfg = get_github_config()
    if not cfg:
        return 0, "GitHub 未設定のため過去データを読み込めません"

    dir_path = f"{cfg['base_dir']}/{folder.strip('/')}" if cfg["base_dir"] else folder.strip("/")
    url = f"https://api.github.com/repos/{cfg['owner']}/{cfg['repo']}/contents/{dir_path}"
    res = requests.get(url, headers=_gh_headers(cfg["token"]), params={"ref": cfg["branch"]}, timeout=15)
    if res.status_code != 200:
        return 0, f"過去データフォルダ未作成または取得不可 ({res.status_code})"

    items = res.json()
    if not isinstance(items, list):
        return 0, "過去データ一覧の形式が想定外です"

    loaded_count = 0
    for entry in items:
        name = entry.get("name", "")
        dl_url = entry.get("download_url")
        if not name.endswith(".json") or not dl_url:
            continue
        raw_res = requests.get(dl_url, headers=HEADERS, timeout=15)
        if raw_res.status_code != 200:
            continue
        try:
            race_list = json.loads(raw_res.text)
            if isinstance(race_list, list):
                for r_item in race_list:
                    hd = str(r_item.get("date", ""))
                    jcd = str(r_item.get("jcd", ""))
                    rno = r_item.get("rno")
                    if hd and jcd and rno:
                        st.session_state["race_store"][f"{hd}_{jcd}_{rno}"] = r_item
                        loaded_count += 1
        except Exception:
            continue

    return loaded_count, f"GitHub から {loaded_count} レース分の過去データを読み込みました"


def fetch_soup(url: str):
    res = requests.get(url, headers=HEADERS, timeout=15)
    res.raise_for_status()
    res.encoding = res.apparent_encoding or "utf-8"
    return BeautifulSoup(res.text, "html.parser")


def _extract_racer_name(tbody):
    for sel in [
        "a[href*='racersearch']",
        "div.is-fs14 a",
        "td.is-fs14 a",
        "span.is-fs14",
        "td.is-fs14",
    ]:
        el = tbody.select_one(sel)
        if el:
            txt = " ".join(el.get_text(" ", strip=True).split())
            txt = re.sub(r"\d{4}\s*/\s*(A1|A2|B1|B2)", "", txt).strip()
            if txt and not re.fullmatch(r"[A-B][1-2]", txt):
                return txt
    return ""


def _extract_rank(text_all: str):
    m = re.search(r"(?:^|[\s/])(A1|A2|B1|B2)(?:$|[\s/])", text_all)
    if m:
        return m.group(1)
    m2 = re.search(r"\b(A1|A2|B1|B2)\b", text_all)
    return m2.group(1) if m2 else "-"


def _extract_win_and_motor2(text_all: str):
    win_rate = None
    motor_2ren = None
    for m in re.finditer(r"\b(\d{1,2}\.\d{2})\b", text_all):
        val = float(m.group(1))
        after = text_all[m.end():m.end() + 4]
        if "%" in after or "％" in after:
            if 10.0 <= val <= 95.0 and motor_2ren is None:
                motor_2ren = val
            continue
        if 2.00 <= val <= 9.50 and win_rate is None:
            win_rate = val
        elif 10.00 <= val <= 95.00 and motor_2ren is None:
            motor_2ren = val
    return win_rate, motor_2ren


def _extract_motor_no(text_all: str, win_rate, motor_2ren):
    motor_pat = re.search(r"(?:モーター|モータ)?\s*(\d{1,3})\s+\d{1,2}\.\d{2}", text_all)
    if motor_pat:
        num = int(motor_pat.group(1))
        if 1 <= num <= 150:
            return str(num)

    excluded = set()
    if isinstance(win_rate, float):
        excluded.add(str(int(win_rate)))
    if isinstance(motor_2ren, float):
        excluded.add(str(int(motor_2ren)))

    candidates = []
    for m in re.finditer(r"(?<![.\d])(\d{1,3})(?![.\d])", text_all):
        val = int(m.group(1))
        if 1 <= val <= 120 and str(val) not in excluded:
            candidates.append(str(val))
    return candidates[-1] if candidates else "-"


def parse_racelist_boats(soup: BeautifulSoup):
    boats = []
    tbodies = soup.select("div.table1 table tbody")
    if not tbodies:
        tbodies = soup.select("table tbody")

    for idx, tbody in enumerate(tbodies[:6], start=1):
        text_all = " ".join(tbody.get_text(" ", strip=True).split())
        if not text_all:
            continue

        lane_match = re.search(r"\b([1-6])\b", text_all)
        lane = int(lane_match.group(1)) if lane_match else idx

        rank = _extract_rank(text_all)
        win_rate, motor_2ren = _extract_win_and_motor2(text_all)
        motor_no = _extract_motor_no(text_all, win_rate, motor_2ren)
        racer_name = _extract_racer_name(tbody) or f"選手{lane}"

        boats.append({
            "艇番": lane,
            "選手名": racer_name,
            "ランク": rank,
            "勝率": win_rate,
            "モーター": motor_no,
            "モーター2連率": motor_2ren,
            "展示タイム": None,
        })
    return boats


def fetch_race_bundle(target_date: date, jcd: str, rno: int, fetch_entry=True, fetch_result=True):
    hd = target_date.strftime("%Y%m%d")
    race_url = f"https://www.boatrace.jp/owpc/pc/race/racelist?rno={rno}&jcd={jcd}&hd={hd}"
    before_url = f"https://www.boatrace.jp/owpc/pc/race/beforeinfo?rno={rno}&jcd={jcd}&hd={hd}"
    result_url = f"https://www.boatrace.jp/owpc/pc/race/raceresult?rno={rno}&jcd={jcd}&hd={hd}"

    boats = []
    if fetch_entry:
        race_soup = fetch_soup(race_url)
        boats = parse_racelist_boats(race_soup)
        try:
            before_soup = fetch_soup(before_url)
            b_tbodies = before_soup.select("div.table1 table tbody")
            for idx, b_tbody in enumerate(b_tbodies[:6]):
                b_text = " ".join(b_tbody.get_text(" ", strip=True).split())
                ex_match = re.search(r"\b(6\.\d{2}|7\.\d{2})\b", b_text)
                if ex_match and idx < len(boats):
                    boats[idx]["展示タイム"] = float(ex_match.group(1))
        except Exception:
            pass

    trifecta = ""
    if fetch_result:
        try:
            res_soup = fetch_soup(result_url)
            trifecta_els = res_soup.select("div.numberSet1 span.numberSet1_number")
            digits = [el.get_text(strip=True) for el in trifecta_els if el.get_text(strip=True).isdigit()]
            if len(digits) >= 3:
                trifecta = f"{digits[0]}-{digits[1]}-{digits[2]}"
        except Exception:
            pass

    return {
        "date": hd,
        "jcd": jcd,
        "venue": VENUES.get(jcd, jcd),
        "rno": rno,
        "boats": boats,
        "trifecta": trifecta,
    }


def calc_history_ratio(racer_name: str, lane: int, jcd: str) -> float:
    store = st.session_state.get("race_store", {})
    matched = 0
    top2_hits = 0
    for item in store.values():
        if item.get("jcd") != jcd:
            continue
        trifecta = item.get("trifecta", "")
        if not trifecta:
            continue
        parts = trifecta.split("-")
        for b in item.get("boats", []):
            if b.get("選手名") == racer_name or b.get("艇番") == lane:
                matched += 1
                if str(b.get("艇番")) in parts[:2]:
                    top2_hits += 1
    if matched == 0:
        return 0.50
    return min(1.0, max(0.1, (top2_hits / matched) * 0.8 + 0.2))


def calc_venue_ratio(lane: int, rank: str, motor_2ren, jcd: str) -> float:
    profile = VENUE_PROFILES.get(jcd, {"lane_mult": {}, "hole_boost": 1.0})
    mult = profile.get("lane_mult", {}).get(lane, 1.0)
    motor_bonus = 0.15 if (isinstance(motor_2ren, (int, float)) and motor_2ren >= 40.0) else 0.0
    rank_bonus = 0.15 if rank in ("A1", "A2") else 0.0
    raw = (0.45 + motor_bonus + rank_bonus) * mult
    return min(1.0, max(0.05, raw))


def build_predictions(boats, jcd: str = "02"):
    if not boats:
        return {"本命": "-", "中穴": "-", "大穴": "-", "table": pd.DataFrame()}

    valid_ex = [b["展示タイム"] for b in boats if isinstance(b.get("展示タイム"), (int, float))]
    min_ex = min(valid_ex) if valid_ex else None

    scored = []
    for b in boats:
        lane = int(b["艇番"])
        rank = b.get("ランク", "-")

        win_rate = b.get("勝率")
        if isinstance(win_rate, (int, float)):
            win_ratio = min(1.0, max(0.05, (win_rate - 3.0) / 5.0))
        else:
            win_ratio = RANK_RATIO.get(rank, 0.50)
        pt_win = round(WEIGHTS["win_rate"] * win_ratio, 2)

        rank_ratio = RANK_RATIO.get(rank, 0.50)
        pt_rank = round(WEIGHTS["rank"] * rank_ratio, 2)

        venue_mult = VENUE_PROFILES.get(jcd, {}).get("lane_mult", {}).get(lane, 1.0)
        lane_ratio = min(1.0, max(0.05, BASE_LANE_RATIO.get(lane, 0.3) * venue_mult))
        pt_lane = round(WEIGHTS["lane"] * lane_ratio, 2)

        m2 = b.get("モーター2連率")
        if isinstance(m2, (int, float)):
            motor_ratio = min(1.0, max(0.05, (m2 - 15.0) / 45.0))
        else:
            m_num = int(b["モーター"]) if str(b.get("モーター", "")).isdigit() else 0
            motor_ratio = ((m_num % 10) + 1) / 10.0
        pt_motor = round(WEIGHTS["motor_2ren"] * motor_ratio, 2)

        ex = b.get("展示タイム")
        if isinstance(ex, (int, float)) and min_ex is not None:
            ex_ratio = min(1.0, max(0.05, 1.0 - (ex - min_ex) * 8.0))
        else:
            ex_ratio = 0.50
        pt_ex = round(WEIGHTS["exhibition"] * ex_ratio, 2)

        hist_ratio = calc_history_ratio(b.get("選手名", ""), lane, jcd)
        pt_hist = round(WEIGHTS["history"] * hist_ratio, 2)

        venue_ratio = calc_venue_ratio(lane, rank, m2, jcd)
        pt_venue = round(WEIGHTS["venue"] * venue_ratio, 2)

        total = round(pt_win + pt_rank + pt_lane + pt_motor + pt_ex + pt_hist + pt_venue, 2)

        scored.append({
            "艇番": lane,
            "選手名": b["選手名"],
            "ランク": rank,
            "勝率": f"{win_rate:.2f}" if isinstance(win_rate, (int, float)) else "-",
            "モーター": b["モーター"],
            "2連率": f"{m2:.1f}%" if isinstance(m2, (int, float)) else "-",
            "展示": f"{ex:.2f}" if isinstance(ex, (int, float)) else "-",
            "合計点": total,
        })

    df = pd.DataFrame(scored).sort_values("合計点", ascending=False).reset_index(drop=True)
    top_lanes = [int(x) for x in df["艇番"].tolist()]
    honmei = f"{top_lanes[0]}-{top_lanes[1]}-{top_lanes[2]}" if len(top_lanes) >= 3 else "-"

    hole_boost = VENUE_PROFILES.get(jcd, {}).get("hole_boost", 1.0)
    mid_candidates = [x for x in top_lanes if x != 1]
    if hole_boost >= 1.1 and len(mid_candidates) >= 2:
        chuuana = f"{mid_candidates[0]}-{mid_candidates[1]}-{top_lanes[0]}"
    elif len(mid_candidates) >= 2:
        chuuana = f"{mid_candidates[0]}-{top_lanes[0]}-{mid_candidates[1]}"
    else:
        chuuana = honmei

    outer_order = [4, 5, 6, 3, 2, 1] if hole_boost >= 1.1 else [5, 6, 4, 3, 2, 1]
    outer_pool = [x for x in outer_order if x in top_lanes]
    ooana = f"{outer_pool[0]}-{outer_pool[1]}-{outer_pool[2]}" if len(outer_pool) >= 3 else honmei

    return {"本命": honmei, "中穴": chuuana, "大穴": ooana, "table": df}


def upsert_race_store(hd_str: str, jcd: str, rno: int, bundle: dict):
    key = f"{hd_str}_{jcd}_{rno}"
    prev = st.session_state["race_store"].get(key, {})
    merged_boats = bundle["boats"] if bundle["boats"] else prev.get("boats", [])
    merged_trifecta = bundle["trifecta"] if bundle["trifecta"] else prev.get("trifecta", "")
    st.session_state["race_store"][key] = {
        "date": hd_str,
        "jcd": jcd,
        "venue": VENUES.get(jcd, jcd),
        "rno": rno,
        "boats": merged_boats,
        "trifecta": merged_trifecta,
    }


def collect_day_results(hd_str: str, jcd: str):
    rows = []
    for r in range(1, 13):
        item = st.session_state["race_store"].get(f"{hd_str}_{jcd}_{r}")
        if item and item.get("boats"):
            pred = build_predictions(item["boats"], jcd)
            trifecta = item.get("trifecta", "")
            hit = (trifecta == pred["本命"]) if trifecta else None
            rows.append({
                "R": f"{r}R",
                "本命予想": pred["本命"],
                "中穴予想": pred["中穴"],
                "大穴予想": pred["大穴"],
                "結果": trifecta or "未取得",
                "本命的中": ("○" if hit else "×") if hit is not None else "-",
                "的中フラグ": 1 if hit else 0,
                "結果あり": 1 if trifecta else 0,
            })
    return pd.DataFrame(rows)


def build_day_csv(hd_str: str, jcd: str):
    venue_name = VENUES.get(jcd, jcd)
    records = []
    for r in range(1, 13):
        item = st.session_state["race_store"].get(f"{hd_str}_{jcd}_{r}")
        if item and item.get("boats"):
            pred = build_predictions(item["boats"], jcd)
            trifecta = item.get("trifecta", "")
            for b in item["boats"]:
                records.append({
                    "日付": hd_str,
                    "場コード": jcd,
                    "競艇場": venue_name,
                    "レース": f"{r}R",
                    "艇番": b["艇番"],
                    "選手名": b["選手名"],
                    "ランク": b["ランク"],
                    "勝率": b.get("勝率"),
                    "モーター": b["モーター"],
                    "モーター2連率": b.get("モーター2連率"),
                    "展示タイム": b["展示タイム"],
                    "本命予想": pred["本命"],
                    "中穴予想": pred["中穴"],
                    "大穴予想": pred["大穴"],
                    "3連単結果": trifecta,
                })
    if not records:
        return ""
    buf = io.StringIO()
    pd.DataFrame(records).to_csv(buf, index=False, encoding="utf-8-sig")
    return buf.getvalue()


def save_day_to_github(hd_str: str, jcd: str, folder: str = "drafts"):
    venue_name = VENUES.get(jcd, jcd)
    day_items = [
        v for k, v in st.session_state["race_store"].items()
        if k.startswith(f"{hd_str}_{jcd}_")
    ]
    json_ok, json_msg = github_put_file(
        f"{folder}/{hd_str}_{jcd}.json",
        json.dumps(day_items, ensure_ascii=False, indent=2),
        f"chore: save {folder} json {hd_str} {venue_name}",
    )
    csv_text = build_day_csv(hd_str, jcd)
    if csv_text:
        csv_ok, csv_msg = github_put_file(
            f"{folder}/{hd_str}_{jcd}.csv",
            csv_text,
            f"chore: save {folder} csv {hd_str} {venue_name}",
        )
        return json_ok and csv_ok, f"{json_msg} / {csv_msg}"
    return json_ok, json_msg


def render_2x2_nav():
    if "active_view" not in st.session_state:
        st.session_state["active_view"] = "predict"

    r1c1, r1c2 = st.columns(2)
    with r1c1:
        lbl1 = "● 予測・データ取得" if st.session_state["active_view"] == "predict" else "予測・データ取得"
        if st.button(lbl1, use_container_width=True, key="nav_predict"):
            st.session_state["active_view"] = "predict"
            st.rerun()
    with r1c2:
        lbl2 = "● 結果・的中率" if st.session_state["active_view"] == "results" else "結果・的中率"
        if st.button(lbl2, use_container_width=True, key="nav_results"):
            st.session_state["active_view"] = "results"
            st.rerun()

    r2c1, r2c2 = st.columns(2)
    with r2c1:
        lbl3 = "● グラフ" if st.session_state["active_view"] == "chart" else "グラフ"
        if st.button(lbl3, use_container_width=True, key="nav_chart"):
            st.session_state["active_view"] = "chart"
            st.rerun()
    with r2c2:
        lbl4 = "● データ保存" if st.session_state["active_view"] == "save" else "データ保存"
        if st.button(lbl4, use_container_width=True, key="nav_save"):
            st.session_state["active_view"] = "save"
            st.rerun()


def render_3col_race_picker():
    if "selected_rno" not in st.session_state:
        st.session_state["selected_rno"] = 1

    for row_start in range(1, 13, 3):
        cols = st.columns(3)
        for offset, col in enumerate(cols):
            rno = row_start + offset
            is_active = (st.session_state["selected_rno"] == rno)
            btn_label = f"【{rno}R】" if is_active else f"{rno}R"
            with col:
                if st.button(btn_label, use_container_width=True, key=f"rno_btn_{rno}"):
                    st.session_state["selected_rno"] = rno
                    st.rerun()
    return st.session_state["selected_rno"]


def render_app():
    st.set_page_config(page_title=APP_TITLE, layout="wide")
    st.title(APP_TITLE)

    today = date.today()
    if "app_initialized" not in st.session_state:
        st.session_state["app_initialized"] = True
        st.session_state["selected_date"] = today
        st.session_state["race_store"] = {}
        github_load_json_folder("drafts")

    if "selected_date" not in st.session_state:
        st.session_state["selected_date"] = today

    selected_date = st.date_input("開催日", key="selected_date")

    render_2x2_nav()
    view = st.session_state["active_view"]

    top1, top2 = st.columns(2)
    with top1:
        selected_jcd = st.selectbox(
            "競艇場",
            options=list(VENUES.keys()),
            index=1,
            format_func=lambda k: f"{k} {VENUES[k]}",
        )
    with top2:
        auto_save = st.checkbox("自動GitHub保存", value=True)

    selected_rno = render_3col_race_picker()

    hd_str = selected_date.strftime("%Y%m%d")
    venue_name = VENUES.get(selected_jcd, selected_jcd)
    current = st.session_state["race_store"].get(f"{hd_str}_{selected_jcd}_{selected_rno}")
    day_df = collect_day_results(hd_str, selected_jcd)

    st.divider()

    if view == "predict":
        b1, b2, b3 = st.columns(3)
        with b1:
            if st.button("出走表取得", use_container_width=True):
                with st.spinner("出走表を取得中..."):
                    try:
                        bundle = fetch_race_bundle(selected_date, selected_jcd, selected_rno, fetch_entry=True, fetch_result=False)
                        upsert_race_store(hd_str, selected_jcd, selected_rno, bundle)
                        if auto_save:
                            ok, msg = save_day_to_github(hd_str, selected_jcd, "drafts")
                            (st.success if ok else st.warning)(msg)
                    except Exception as e:
                        st.error(f"出走表取得エラー: {e}")
        with b2:
            if st.button("結果取得", use_container_width=True):
                with st.spinner("結果を取得中..."):
                    try:
                        bundle = fetch_race_bundle(selected_date, selected_jcd, selected_rno, fetch_entry=False, fetch_result=True)
                        upsert_race_store(hd_str, selected_jcd, selected_rno, bundle)
                        if auto_save:
                            ok, msg = save_day_to_github(hd_str, selected_jcd, "drafts")
                            (st.success if ok else st.warning)(msg)
                    except Exception as e:
                        st.error(f"結果取得エラー: {e}")
        with b3:
            if st.button("全12R取得", use_container_width=True):
                ok_entry = 0
                ok_res = 0
                with st.spinner("1R〜12Rを取得中..."):
                    for r in range(1, 13):
                        try:
                            bundle = fetch_race_bundle(selected_date, selected_jcd, r, fetch_entry=True, fetch_result=True)
                            upsert_race_store(hd_str, selected_jcd, r, bundle)
                            if bundle["boats"]:
                                ok_entry += 1
                            if bundle["trifecta"]:
                                ok_res += 1
                        except Exception:
                            continue
                st.success(f"{venue_name}（{selected_date}）完了：出走 {ok_entry}/12R、結果 {ok_res}/12R")
                if auto_save:
                    ok, msg = save_day_to_github(hd_str, selected_jcd, "drafts")
                    (st.success if ok else st.warning)(msg)

        if not current or not current.get("boats"):
            st.info("出走表データがまだありません。「出走表取得」または「全12R取得」を押してください。")
            return

        pred = build_predictions(current["boats"], selected_jcd)
        p1, p2, p3 = st.columns(3)
        p1.metric("本命", pred["本命"])
        p2.metric("中穴", pred["中穴"])
        p3.metric("大穴", pred["大穴"])

        st.caption(f"3連単結果：{current.get('trifecta') or '未取得'} ｜ 蓄積レース数：{len(st.session_state['race_store'])}件")
        st.subheader(f"{venue_name} {selected_rno}R 出走表")
        st.dataframe(pred["table"], use_container_width=True, hide_index=True)

    elif view == "results":
        st.subheader(f"{venue_name}（{selected_date}）結果・的中率")
        if day_df.empty:
            st.info("まだデータがありません。「予測・データ取得」から取得を実行してください。")
            return
        done_df = day_df[day_df["結果あり"] == 1]
        if not done_df.empty:
            rate = done_df["的中フラグ"].mean() * 100
            st.metric("本命的中率（結果取得済みR）", f"{rate:.1f}%（{done_df['的中フラグ'].sum()}/{len(done_df)}R）")
        else:
            st.caption("結果（3連単）が取得されると的中率が計算されます。")
        st.dataframe(day_df[["R", "本命予想", "中穴予想", "大穴予想", "結果", "本命的中"]], use_container_width=True, hide_index=True)

    elif view == "chart":
        st.subheader(f"{venue_name}（{selected_date}）的中グラフ")
        done_df = day_df[day_df["結果あり"] == 1] if not day_df.empty else pd.DataFrame()
        if done_df.empty:
            st.info("グラフ表示に必要な結果データがまだありません。")
            return
        st.bar_chart(done_df.set_index("R")[["的中フラグ"]])

    elif view == "save":
        st.subheader("データ保存・過去データ読込")
        cfg = get_github_config()
        if cfg:
            st.success(f"GitHub 連携有効：{cfg['owner']}/{cfg['repo']}（{cfg['branch']} / {cfg['base_dir']}）")
        else:
            st.warning("GitHub 設定（[github] の token / owner / repo）が secrets に見つかりません。")

        day_items = [
            v for k, v in st.session_state["race_store"].items()
            if k.startswith(f"{hd_str}_{selected_jcd}_")
        ]
        st.write(f"保持中の対象日レース数（{venue_name} {selected_date}）：{len(day_items)} / 12R（全体蓄積：{len(st.session_state['race_store'])}R）")

        s1, s2, s3 = st.columns(3)
        with s1:
            if st.button("GitHub保存", use_container_width=True):
                ok, msg = save_day_to_github(hd_str, selected_jcd, "drafts")
                (st.success if ok else st.warning)(msg)
        with s2:
            if st.button("過去データ読込", use_container_width=True):
                with st.spinner("GitHub から過去データを読み込み中..."):
                    _, msg = github_load_json_folder("drafts")
                    st.info(msg)
                    st.rerun()
        with s3:
            csv_data = build_day_csv(hd_str, selected_jcd)
            st.download_button(
                "CSV保存",
                data=csv_data.encode("utf-8-sig"),
                file_name=f"{hd_str}_{selected_jcd}.csv",
                mime="text/csv",
                disabled=not bool(csv_data),
                use_container_width=True,
            )


if __name__ == "__main__":
    render_app()
    
