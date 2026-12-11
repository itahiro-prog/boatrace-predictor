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
        label1 = "● 予測・データ取得" if st.session_state["active_view"] == "predict" else "予測・データ取得"
        if st.button(label1, use_container_width=True, key="nav_predict"):
            st.session_state["active_view"] = "predict"
            st.rerun()
    with r1c2:
        label2 = "● 結果・的中率" if st.session_state["active_view"] == "results" else "結果・的中率"
        if st.button(label2, use_container_width=True, key="nav_results"):
            st.session_state["active_view"] = "results"
            st.rerun()

    r2c1, r2c2 = st.columns(2)
    with r2c1:
        label3 = "● グラフ" if st.session_state["active_view"] == "chart" else "グラフ"
        if st.button(label3, use_container_width=True, key="nav_chart"):
            st.session_state["active_view"] = "chart"
            st.rerun()
    with r2c2:
        label4 = "● データ保存" if st.session_state["active_view"] == "save" else "データ保存"
        if st.button(label4, use_container_width=True, key="nav_save"):
            st.session_state["active_view"] = "save"
            st.rerun()


def render_3col_race_picker():
    if "selected_rno" not in st.session_state:
        st.session_state["selected_rno"] = 1

    # 1R〜12R を iPhone 向けに 3列 × 4行 のボタン配列で配置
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

    if "race_store" not in st.session_state:
        st.session_state["race_store"] = {}

    render_2x2_nav()
    view = st.session_state["active_view"]

    # 開催日・競艇場・自動保存を 3列 で配置
    top1, top2, top3 = st.columns(3)
    with top1:
        selected_date = st.date_input("開催日", value=date(2026, 12, 12))
    with top2:
        selected_jcd = st.selectbox(
            "競艇場",
            options=list(VENUES.keys()),
            index=1,
            format_func=lambda k: f"{k} {VENUES[k]}",
        )
    with top3:
        auto_save = st.checkbox("自動GitHub保存", value=True)

    # レース選択（1R〜12R）を 3列ボタン で配置
    selected_rno = render_3col_race_picker()

    hd_str = selected_date.strftime("%Y%m%d")
    venue_name = VENUES.get(selected_jcd, selected_jcd)
    current = st.session_state["race_store"].get(f"{hd_str}_{selected_jcd}_{selected_rno}")
    day_df = collect_day_results(hd_str, selected_jcd)

    st.divider()

    if view == "predict":
        # 取得操作ボタンも iPhone 向けに 3列 で配置
        b1, b2, b3 = st.columns(3)
        with b1:
            if st.button("出走表取得", use_container_width=True):
                with st.spinner("出走表を取得中..."):
                    bundle = fetch_race_bundle(selected_date, selected_jcd, selected_rno, fetch_entry=True, fetch_result=False)
                    upsert_race_store(hd_str, selected_jcd, selected_rno, bundle)
                    if auto_save:
                        ok, msg = save_day_to_github(hd_str, selected_jcd, "drafts")
                        (st.success if ok else st.warning)(msg)
        with b2:
            if st.button("結果取得", use_container_width=True):
                with st.spinner("結果を取得中..."):
                    bundle = fetch_race_bundle(selected_date, selected_jcd, selected_rno, fetch_entry=False, fetch_result=True)
                    upsert_race_store(hd_str, selected_jcd, selected_rno, bundle)
                    if auto_save:
                        ok, msg = save_day_to_github(hd_str, selected_jcd, "results")
                        (st.success if ok else st.warning)(msg)
        with b3:
            if st.button("全12R取得", use_container_width=True):
                ok_entry = 0
                ok_res = 0
                with st.spinner("1R〜12Rを取得中..."):
                    for r in range(1, 13):
                        bundle = fetch_race_bundle(selected_date, selected_jcd, r, fetch_entry=True, fetch_result=True)
                        upsert_race_store(hd_str, selected_jcd, r, bundle)
                        if bundle["boats"]:
                            ok_entry += 1
                        if bundle["trifecta"]:
                            ok_res += 1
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

        st.caption(f"3連単結果：{current.get('trifecta') or '未取得'}")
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
        st.subheader("データ保存（GitHub / ダウンロード）")
        cfg = get_github_config()
        if cfg:
            st.success(f"GitHub 連携有効：{cfg['owner']}/{cfg['repo']}（{cfg['branch']} / {cfg['base_dir']}）")
        else:
            st.warning("GitHub 設定（[github] の token / owner / repo）が secrets に見つかりません。")

        day_items = [
            v for k, v in st.session_state["race_store"].items()
            if k.startswith(f"{hd_str}_{selected_jcd}_")
        ]
        st.write(f"保持中の対象日レース数（{venue_name} {selected_date}）：{len(day_items)} / 12R")

        s1, s2, s3 = st.columns(3)
        with s1:
            if st.button("GitHub保存", use_container_width=True):
                ok, msg = save_day_to_github(hd_str, selected_jcd, "drafts")
                (st.success if ok else st.warning)(msg)
        with s2:
            csv_data = build_day_csv(hd_str, selected_jcd)
            st.download_button(
                "CSV保存",
                data=csv_data.encode("utf-8-sig"),
                file_name=f"{hd_str}_{selected_jcd}.csv",
                mime="text/csv",
                disabled=not bool(csv_data),
                use_container_width=True,
            )
        with s3:
            json_data = json.dumps(day_items, ensure_ascii=False, indent=2) if day_items else ""
            st.download_button(
                "JSON保存",
                data=json_data.encode("utf-8"),
                file_name=f"{hd_str}_{selected_jcd}.json",
                mime="application/json",
                disabled=not bool(json_data),
                use_container_width=True,
            )


if __name__ == "__main__":
    render_app()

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

    if "race_store" not in st.session_state:
        st.session_state["race_store"] = {}
    if "history_auto_loaded" not in st.session_state:
        st.session_state["history_auto_loaded"] = True
        github_load_json_folder("drafts")

    render_2x2_nav()
    view = st.session_state["active_view"]

    top1, top2, top3 = st.columns(3)
    with top1:
        selected_date = st.date_input("開催日", value=date(2026, 12, 12))
    with top2:
        selected_jcd = st.selectbox(
            "競艇場",
            options=list(VENUES.keys()),
            index=1,
            format_func=lambda k: f"{k} {VENUES[k]}",
        )
    with top3:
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
    
