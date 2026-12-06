with st.expander("⚠️ 過去データ更新を開く（未反映レースを足し算）", expanded=False):
    applied_text = ", ".join(f"{r}R" for r in sorted(applied_races)) if applied_races else "なし"
    st.caption(f"過去データ対象: `{past_path}` ／ 加算済みレース: {applied_text}")
    confirm_past_action = st.checkbox(
        f"{selected_venue} の過去データに未反映レースを足し算することに同意する",
        value=False,
        key=f"confirm_past_action_{selected_venue}",
    )
    if st.button(
        "➕ 過去データに足し算（未反映レースのみ）",
        type="primary",
        use_container_width=True,
        disabled=not confirm_past_action,
    ):
        if dup_races:
            st.error(f"重複艇番があるため加算を中止しました: {', '.join(dup_races)}")
        else:
            unapplied_tally, newly_added = tally_unapplied_races(normalized_race_df, applied_races)
            if not newly_added:
                st.info("新しく足し算できる未反映レースがありません。")
            else:
                updated_past = past_df.copy()
                for col in ["1着回数", "2着回数", "3着回数", "出走回数"]:
                    updated_past[col] = (
                        pd.to_numeric(updated_past[col], errors="coerce").fillna(0).astype(int)
                        + pd.to_numeric(unapplied_tally[col], errors="coerce").fillna(0).astype(int)
                    )
                st.session_state[past_state_key] = updated_past
                save_past_df(updated_past, past_path)
                applied_races.update(newly_added)
                st.session_state[applied_races_key] = applied_races
                st.success(f"{selected_venue} の過去データに **{', '.join(f'{r}R' for r in newly_added)}** を加算しました。")
                st.rerun()
