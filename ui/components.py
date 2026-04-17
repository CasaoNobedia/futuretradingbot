from __future__ import annotations

import pandas as pd
import streamlit as st


def render_kpi_cards(summary: pd.DataFrame) -> None:
    if summary.empty:
        st.info("Keine Summary-Daten fuer diesen Test vorhanden.")
        return

    overall = summary.loc[summary["symbol"] == "ALL"]
    if overall.empty:
        overall = summary.head(1)
    row = overall.iloc[0]

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Trades", f"{int(row['trades'])}")
    col2.metric("Netto PnL", f"{row['total_net_pnl_usdt']:.2f} USDT")
    col3.metric("Gesamte Fees", f"{row['total_fees_usdt']:.2f} USDT")
    col4.metric("Winrate", f"{row['win_rate'] * 100:.2f}%")

    col5, col6, col7, col8 = st.columns(4)
    col5.metric("Liquidationsrate", f"{row['liquidation_rate'] * 100:.2f}%")
    col6.metric("Profit Factor", f"{row['profit_factor']:.3f}")
    col7.metric("Max Drawdown", f"{row['max_drawdown_usdt']:.2f} USDT")
    col8.metric("Durchschnitt/Trade", f"{row['avg_net_pnl_usdt']:.4f} USDT")


def render_metadata(metadata: dict) -> None:
    config = metadata.get("config", {})
    rows = [{"key": key, "value": value} for key, value in config.items()]
    if rows:
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
