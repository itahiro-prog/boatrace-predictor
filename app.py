import base64
import json
import re
from datetime import date
import pandas as pd
import requests
import streamlit as st
from bs4 import BeautifulSoup

PAGE_OPTIONS = ["予想", "結果・的中率", "グラフ", "データ保存"]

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
    )
}

RANK_SCORE = {"A1": 28.0, "A2": 20.0, "B1": 12.0, "B2": 6.0, "-": 10.0}
LANE_BONUS = {1: 22.0, 2: 12.0, 3: 10.0, 4: 8.0, 5: 5.0, 6: 3.0}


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


def github_put_file(rel_path: str, content_text: str, message: str):
    cfg = get_github_config()
    if not cfg:
        return False, "GitHub 未設定のため自動保存はスキップされました"

    full_path = f"{cfg['base_dir']}/{rel_path.lstrip('/')}" if cfg["base_dir"] else rel_path.lstrip("/")
    url = f"https://api.github.com/repos/{cfg['owner']}/{cfg['repo']}/contents/{full_path}"
    api_headers = {
        "Authorization": f"Bearer {cfg['token']}",
        "Accept": "application/vnd.github+json",
    }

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


def fetch_soup(url: str):
    res = requests.get(url, headers=HEADERS, timeout=15)
    res.raise_for_status()
    res.encoding = res.apparent_encoding or "utf-8"
    return BeautifulSoup(res.text, "html.parser")


def parse_racelist_boats(soup: BeautifulSoup):
    boats = []
    tbodies = soup.select("div.table1 table tbody")
    for idx, tbody in enumerate(tbodies[:6], start=1):
        text_all = " ".join(tbody.get_text(" ", strip=True).split())
        lane_match = re.search(r"\b([1-6])\b", text_all)
        lane = int(lane_match.group(1)) if lane_match else idx

        rank_match = re.search(r"\b(A1|A2|B1|B2)\b", text_all)
        rank = rank_match.group(1) if rank_match else "-"

        motor_no = "-"
        motor_match = re.search(r"(?:モーター|モータ)?\s*(\d{1,3})\s+\d+\.\d{2}%", text_all)
        if motor_match:
            motor_no = motor_match.group(1)
        else:
            nums = re.findall(r"\b(\d{1,3})\b", text_all)
            for cand in reversed(nums):
                if 1 <= int(cand) <= 150:
                    motor_no = cand
                    break

        racer_el = tbody.select_one("a[href*='racersearch']") or tbody.select_one("td.is-fs14")
        racer_name = racer_el.get_text(" ", strip=True) if racer_el else f"選手{lane}"

        boats.append({
            "艇番": lane,
            "選手名": racer_name,
            "ランク": rank,
            "モーター": motor_no,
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
                b_text = b_tbody.get_text(" ", strip=True)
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

def build_predictions(boats):
    if not boats:
        return {"本命": "-", "中穴": "-", "大穴": "-", "table": pd.DataFrame()}

    valid_ex = [b["展示タイム"] for b in boats if isinstance(b.get("展示タイム"), (int, float))]
    min_ex = min(valid_ex) if valid_ex else None

    scored = []
    for b in boats:
        lane = b["艇番"]
        rank_pt = RANK_SCORE.get(b.get("ランク", "-"), 10.0)
        lane_pt = LANE_BONUS.get(lane, 5.0)
        ex = b.get("展示タイム")
        ex_pt = max(0.0, 25.0 - (ex - min_ex) * 120.0) if (ex is not None and min_ex is not None) else 10.0
        motor_num = int(b["モーター"]) if str(b.get("モーター", "")).isdigit() else 0
        motor_pt = (motor_num % 15) * 0.6

        total = round(rank_pt + lane_pt + ex_pt + motor_pt, 2)
        scored.append({
            "艇番": lane,
            "選手名": b["選手名"],
            "ランク": b["ランク"],
            "モーター": b["モーター"],
            "展示タイム": ex if ex is not None else "-",
            "スコア": total,
        })

    df = pd.DataFrame(scored).sort_values("スコア", ascending=False).reset_index(drop=True)
    top_lanes = [int(x) for x in df["艇番"].tolist()]
    honmei = f"{top_lanes[0]}-{top_lanes[1]}-{top_lanes[2]}" if len(top_lanes) >= 3 else "-"

    mid_pool = [x for x in top_lanes if x != 1]
    chuuana = f"{mid_pool[0]}-{top_lanes[0]}-{mid_pool[1]}" if len(mid_pool) >= 2 else honmei

    outer_pool = [x for x in [4, 5, 6, 3, 2, 1] if x in top_lanes]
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


def save_day_to_github(hd_str: str, jcd: str, suffix: str = "draft"):
    venue_name = VENUES.get(jcd, jcd)
    day_items = [
        v for k, v in st.session_state["race_store"].items()
        if k.startswith(f"{hd_str}_{jcd}_")
    ]
    rel_path = f"{suffix}/{hd_str}_{jcd}.json"
    return github_put_file(
        rel_path,
        json.dumps(day_items, ensure_ascii=False, indent=2),
        f"chore: save {suffix} {hd_str} {venue_name}",
    )


def collect_day_results(hd_str: str, jcd: str):
    rows = []
    for r in range(1, 13):
        item = st.session_state["race_store"].get(f"{hd_str}_{jcd}_{r}")
        if item and item.get("boats"):
            pred = build_predictions(item["boats"])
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


def render_app():
    st.set_page_config(page_title="Boatrace Predictor", layout="wide")
    st.title("Boatrace Predictor")

    if "race_store" not in st.session_state:
        st.session_state["race_store"] = {}
    if "active_page" not in st.session_state:
        st.session_state["active_page"] = PAGE_OPTIONS[0]

    page = st.radio("表示ページ", options=PAGE_OPTIONS, horizontal=True, key="active_page")

    col1, col2, col3 = st.columns(3)
    with col1:
        selected_date = st.date_input("開催日", value=date(2026, 12, 12))
    with col2:
        selected_jcd = st.selectbox(
            "競艇場",
            options=list(VENUES.keys()),
            index=1,
            format_func=lambda k: f"{k} {VENUES[k]}",
        )
    with col3:
        selected_rno = st.selectbox("レース", options=list(range(1, 13)), index=0, format_func=lambda r: f"{r}R")

    hd_str = selected_date.strftime("%Y%m%d")
    venue_name = VENUES.get(selected_jcd, selected_jcd)
    auto_save = st.checkbox("取得後に GitHub へ自動保存する", value=True)

    b1, b2, b3, b4 = st.columns(4)
    with b1:
        if st.button("出走表を取得（このR）", use_container_width=True):
            with st.spinner("出走表を取得中..."):
                bundle = fetch_race_bundle(selected_date, selected_jcd, selected_rno, fetch_entry=True, fetch_result=False)
                upsert_race_store(hd_str, selected_jcd, selected_rno, bundle)
                if auto_save:
                    ok, msg = save_day_to_github(hd_str, selected_jcd, "drafts")
                    (st.success if ok else st.warning)(msg)

    with b2:
        if st.button("結果を取得（このR）", use_container_width=True):
            with st.spinner("結果を取得中..."):
                bundle = fetch_race_bundle(selected_date, selected_jcd, selected_rno, fetch_entry=False, fetch_result=True)
                upsert_race_store(hd_str, selected_jcd, selected_rno, bundle)
                if auto_save:
                    ok, msg = save_day_to_github(hd_str, selected_jcd, "results")
                    (st.success if ok else st.warning)(msg)

    with b3:
        if st.button("全12R一括取得", use_container_width=True):
            ok_entry = 0
            ok_res = 0
            with st.spinner("1R〜12Rの出走表・結果を取得中..."):
                for r in range(1, 13):
                    bundle = fetch_race_bundle(selected_date, selected_jcd, r, fetch_entry=True, fetch_result=True)
                    upsert_race_store(hd_str, selected_jcd, r, bundle)
                    if bundle["boats"]:
                        ok_entry += 1
                    if bundle["trifecta"]:
                        ok_res += 1
            st.success(f"{venue_name}（{selected_date}）全12R完了：出走表 {ok_entry}/12R、結果 {ok_res}/12R")
            if auto_save:
                ok, msg = save_day_to_github(hd_str, selected_jcd, "drafts")
                (st.success if ok else st.warning)(msg)

    with b4:
        if st.button("手動でGitHub保存", use_container_width=True):
            ok, msg = save_day_to_github(hd_str, selected_jcd, "drafts")
            (st.success if ok else st.warning)(msg)

    st.divider()
    current = st.session_state["race_store"].get(f"{hd_str}_{selected_jcd}_{selected_rno}")
    day_df = collect_day_results(hd_str, selected_jcd)

    if page == "予想":
        if not current or not current.get("boats"):
            st.info("出走表データがまだありません。「出走表を取得（このR）」または「全12R一括取得」を押してください。")
            return
        pred = build_predictions(current["boats"])
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("本命", pred["本命"])
        m2.metric("中穴", pred["中穴"])
        m3.metric("大穴", pred["大穴"])
        m4.metric("結果（3連単）", current.get("trifecta") or "未取得")
        st.subheader(f"{venue_name} {selected_rno}R 出走表")
        st.dataframe(pred["table"], use_container_width=True, hide_index=True)

    elif page == "結果・的中率":
        st.subheader(f"{venue_name}（{selected_date}）結果・的中率")
        if day_df.empty:
            st.info("まだレースデータがありません。「全12R一括取得」または「結果を取得（このR）」を実行してください。")
            return
        done_df = day_df[day_df["結果あり"] == 1]
        if not done_df.empty:
            rate = done_df["的中フラグ"].mean() * 100
            st.metric("本命的中率（結果取得済みR）", f"{rate:.1f}%（{done_df['的中フラグ'].sum()}/{len(done_df)}R）")
        else:
            st.caption("結果（3連単）が取得されると的中率が計算されます。")
        st.dataframe(day_df[["R", "本命予想", "中穴予想", "大穴予想", "結果", "本命的中"]], use_container_width=True, hide_index=True)

    elif page == "グラフ":
        st.subheader(f"{venue_name}（{selected_date}）成績グラフ")
        done_df = day_df[day_df["結果あり"] == 1] if not day_df.empty else pd.DataFrame()
        if done_df.empty:
            st.info("グラフ表示に必要な結果データがまだありません。結果を取得してからご確認ください。")
            return
        chart_df = done_df.set_index("R")[["的中フラグ"]]
        st.bar_chart(chart_df)

    elif page == "データ保存":
        st.subheader("GitHub 保存・セッション状態")
        cfg = get_github_config()
        if cfg:
            st.success(f"GitHub 設定有効：{cfg['owner']}/{cfg['repo']}（branch: {cfg['branch']}, dir: {cfg['base_dir']}）")
        else:
            st.warning("GitHub 設定（[github] の token / owner / repo）が secrets に見つかりません。")

        day_items = [
            v for k, v in st.session_state["race_store"].items()
            if k.startswith(f"{hd_str}_{selected_jcd}_")
        ]
        st.write(f"現在のセッション内レース数（{venue_name} {selected_date}）：{len(day_items)} / 12R")
        if st.button("現在の対象日データを GitHub へ保存する", key="save_page_btn"):
            ok, msg = save_day_to_github(hd_str, selected_jcd, "drafts")
            (st.success if ok else st.warning)(msg)


if __name__ == "__main__":
    render_app()
    
