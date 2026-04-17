from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

import ui.charts as charts
from backtest.report import compute_isolated_capital_requirements

from ui.components import render_kpi_cards, render_metadata
from ui.data_access import discover_runs, filter_trades, load_run_bundle

make_equity_chart = charts.make_equity_chart
make_fees_chart = charts.make_fees_chart
make_symbol_pnl_chart = charts.make_symbol_pnl_chart
make_trade_histogram = charts.make_trade_histogram
make_trade_pnl_chart = charts.make_trade_pnl_chart
make_benchmark_comparison_chart = getattr(charts, "make_benchmark_comparison_chart", None)
make_bankroll_vs_benchmark_chart = getattr(charts, "make_bankroll_vs_benchmark_chart", None)


def _parse_leverage_from_metadata(metadata: dict[str, Any]) -> float:
    cfg = metadata.get("config")
    if not isinstance(cfg, dict):
        return float("nan")
    raw = cfg.get("leverage", "")
    try:
        return float(raw)
    except (TypeError, ValueError):
        return float("nan")


def _derive_benchmark_summary_from_equity(
    benchmark_equity: pd.DataFrame,
    metadata: dict[str, Any],
) -> dict[str, Any] | None:
    """Falls metadata kein benchmark_summary hat, Kennzahlen aus benchmark_equity.csv ableiten."""
    if not isinstance(benchmark_equity, pd.DataFrame) or benchmark_equity.empty:
        return None
    cols = set(benchmark_equity.columns)
    if not {"timestamp", "strategy_equity_usdt"}.issubset(cols):
        return None
    d = benchmark_equity.sort_values("timestamp").dropna(subset=["timestamp"])
    if d.empty:
        return None
    start_capital = float(d["strategy_equity_usdt"].iloc[0])
    strategy_end = float(d["strategy_equity_usdt"].iloc[-1])
    sr = (strategy_end - start_capital) / start_capital if start_capital > 0 else 0.0

    if "passive_1x_equity_usdt" in cols and "passive_10x_liquidation_equity_usdt" in cols:
        p1_end = float(d["passive_1x_equity_usdt"].iloc[-1])
        p10_end = float(d["passive_10x_liquidation_equity_usdt"].iloc[-1])
        r1 = (p1_end - start_capital) / start_capital if start_capital > 0 else 0.0
        r10 = (p10_end - start_capital) / start_capital if start_capital > 0 else 0.0
        mm = float("nan")
        if isinstance(metadata, dict):
            cfg = metadata.get("config")
            if isinstance(cfg, dict):
                try:
                    mm = float(cfg.get("maintenance_margin_rate", "0.005"))
                except (TypeError, ValueError):
                    mm = 0.005
        if mm != mm:
            mm = 0.005
        return {
            "start_capital_usdt": start_capital,
            "strategy_end_value_usdt": strategy_end,
            "strategy_return_pct": float(sr * 100.0),
            "benchmark_mode": "passive_1x_and_10x_isolated_liquidation",
            "maintenance_margin_rate": mm,
            "leverage_passive_10x": 10.0,
            "passive_1x": {
                "end_value_usdt": p1_end,
                "return_pct": float(r1 * 100.0),
                "outperformance_usdt": float(strategy_end - p1_end),
                "outperformance_pct": float((sr - r1) * 100.0),
            },
            "passive_10x_liquidation": {
                "end_value_usdt": p10_end,
                "return_pct": float(r10 * 100.0),
                "outperformance_usdt": float(strategy_end - p10_end),
                "outperformance_pct": float((sr - r10) * 100.0),
            },
            "benchmark_end_value_usdt": p1_end,
            "benchmark_return_pct": float(r1 * 100.0),
            "outperformance_pct": float((sr - r1) * 100.0),
            "outperformance_usdt": float(strategy_end - p1_end),
            "leverage": 1.0,
            "symbol_weights": {},
            "weighting_source": "derived_from_csv",
            "_derived": True,
        }

    if "benchmark_equity_usdt" not in cols:
        return None
    benchmark_end = float(d["benchmark_equity_usdt"].iloc[-1])
    lev = _parse_leverage_from_metadata(metadata)
    lev_out: float | None
    if lev == lev and lev > 0.0:
        lev_out = lev
    else:
        lev_out = None
    br = (benchmark_end - start_capital) / start_capital if start_capital > 0 else 0.0
    return {
        "start_capital_usdt": start_capital,
        "leverage": lev_out,
        "strategy_end_value_usdt": strategy_end,
        "benchmark_end_value_usdt": benchmark_end,
        "strategy_return_pct": float(sr * 100.0),
        "benchmark_return_pct": float(br * 100.0),
        "outperformance_pct": float((sr - br) * 100.0),
        "outperformance_usdt": float(strategy_end - benchmark_end),
        "symbol_weights": {},
        "weighting_source": "derived_from_csv",
        "benchmark_mode": "legacy_csv_only",
        "_derived": True,
    }


def render_capital_metrics(capital_requirements: dict[str, Any] | None) -> None:
    """Mindestkapital-Zeile (Isolated-Eventmodell); in app.py damit kein Sync-Konflikt mit ui/components."""
    if not capital_requirements:
        return
    min_w = float(capital_requirements.get("min_initial_wallet_usdt", 0.0) or 0.0)
    peak_m = float(capital_requirements.get("peak_margin_usdt", 0.0) or 0.0)
    peak_n = int(capital_requirements.get("peak_concurrent_positions", 0) or 0)
    c9, c10, c11 = st.columns(3)
    c9.metric("Mindestkapital (Isolated)", f"{min_w:.2f} USDT")
    c10.metric("Peak gleichzeitige Trades", f"{peak_n}")
    c11.metric("Peak Margin-Summe", f"{peak_m:.2f} USDT")
    with st.expander("Hinweise Mindestkapital"):
        st.markdown(
            "Modelliert ein **freies USDT-Wallet** (Isolated-Logik): "
            "beim **Open** wird `margin_usdt` reserviert, beim **Close** kommt "
            "`margin + net_pnl` zurück. "
            "`min_initial_wallet_usdt` ist das kleinste Startkapital, sodass der Pfad nie negativ wird.\n\n"
            "**Gleiche Timestamps:** Opens vor Closes (konservativ).\n\n"
            "**Nicht enthalten:** Cross-Margin, Nachschuss zwischen Kerzen, "
            "Börsen-Maintenance jenseits des Simulators."
        )


def render_benchmark_metrics(metadata: dict[str, Any], benchmark_equity: pd.DataFrame) -> None:
    summary: dict[str, Any] | None = None
    if isinstance(metadata, dict):
        raw_summary = metadata.get("benchmark_summary")
        if isinstance(raw_summary, dict):
            summary = dict(raw_summary)
        else:
            summary = _derive_benchmark_summary_from_equity(benchmark_equity, metadata)
    if not isinstance(summary, dict):
        return

    derived = bool(summary.pop("_derived", False))
    passive_1x = summary.get("passive_1x")
    passive_10 = summary.get("passive_10x_liquidation")
    is_passive = isinstance(passive_1x, dict) and isinstance(passive_10, dict)

    if is_passive:
        st.markdown("#### Benchmark: Passiv 1× und 10× (Maintenance-Liquidation)")
        if derived:
            st.caption("Kennzahlen aus `benchmark_equity.csv` abgeleitet (fehlendes `benchmark_summary` in metadata).")
        mm_raw = summary.get("maintenance_margin_rate", 0.005)
        try:
            mm_disp = float(mm_raw)
        except (TypeError, ValueError):
            mm_disp = 0.005
        c0, c1, c2, c3 = st.columns(4)
        c0.metric("Startkapital", f"{float(summary.get('start_capital_usdt', 0.0)):.2f} USDT")
        c1.metric("Maintenance-Rate", f"{mm_disp:.4f}")
        c2.metric("10×-Hebel (Benchmark)", f"{float(summary.get('leverage_passive_10x', 10.0)):.0f}x")
        c3.metric("Strategie Endwert", f"{float(summary.get('strategy_end_value_usdt', 0.0)):.2f} USDT")

        c4, c5, c6 = st.columns(3)
        c4.metric("Passiv 1× Endwert", f"{float(passive_1x.get('end_value_usdt', 0.0)):.2f} USDT")
        c5.metric("Passiv 10× + Liq. Endwert", f"{float(passive_10.get('end_value_usdt', 0.0)):.2f} USDT")
        c6.metric("Strategie Rendite", f"{float(summary.get('strategy_return_pct', 0.0)):.2f}%")

        c7, c8, c9, c10 = st.columns(4)
        c7.metric("1× Rendite", f"{float(passive_1x.get('return_pct', 0.0)):.2f}%")
        c8.metric("10× Rendite", f"{float(passive_10.get('return_pct', 0.0)):.2f}%")
        c9.metric("Outperf. vs 1×", f"{float(passive_1x.get('outperformance_pct', 0.0)):.2f}%", f"{float(passive_1x.get('outperformance_usdt', 0.0)):.2f} USDT")
        c10.metric("Outperf. vs 10×", f"{float(passive_10.get('outperformance_pct', 0.0)):.2f}%", f"{float(passive_10.get('outperformance_usdt', 0.0)):.2f} USDT")
    else:
        st.markdown("#### Benchmark (Legacy)")
        if derived:
            st.caption("Kennzahlen aus `benchmark_equity.csv` abgeleitet (fehlendes `benchmark_summary` in metadata).")
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Startkapital", f"{float(summary.get('start_capital_usdt', 0.0)):.2f} USDT")
        lev_raw = summary.get("leverage")
        if lev_raw is None:
            c2.metric("Hebel", "—")
        else:
            c2.metric("Hebel", f"{float(lev_raw):.2f}x")
        c3.metric("Strategie Endwert", f"{float(summary.get('strategy_end_value_usdt', 0.0)):.2f} USDT")
        c4.metric("Benchmark Endwert", f"{float(summary.get('benchmark_end_value_usdt', 0.0)):.2f} USDT")

        c5, c6, c7 = st.columns(3)
        c5.metric("Strategie Rendite", f"{float(summary.get('strategy_return_pct', 0.0)):.2f}%")
        c6.metric("Benchmark Rendite", f"{float(summary.get('benchmark_return_pct', 0.0)):.2f}%")
        c7.metric("Outperformance", f"{float(summary.get('outperformance_pct', 0.0)):.2f}%", f"{float(summary.get('outperformance_usdt', 0.0)):.2f} USDT")

    weights = summary.get("symbol_weights")
    if isinstance(weights, dict) and weights:
        weights_df = (
            pd.DataFrame([{"symbol": symbol, "weight_pct": float(weight) * 100.0} for symbol, weight in weights.items()])
            .sort_values("weight_pct", ascending=False)
            .reset_index(drop=True)
        )
        st.caption("Gewichtung aus gesamtem Strategie-Notional je Symbol")
        st.dataframe(weights_df, use_container_width=True, hide_index=True)


DISPLAY_COLUMN_MAP = {
    "symbol": "Symbol",
    "entry_time": "Entry-Zeit (UTC)",
    "exit_time": "Exit-Zeit (UTC)",
    "exit_reason": "Exit-Grund",
    "entry_price": "Entry-Preis (USDT)",
    "exit_price": "Exit-Preis (USDT)",
    "quantity": "Menge (Coin)",
    "margin_usdt": "Margin (USDT)",
    "notional_usdt": "Notional (USDT)",
    "leverage": "Hebel (x)",
    "entry_fee_usdt": "Entry Fee (USDT)",
    "exit_fee_usdt": "Exit Fee (USDT)",
    "gross_pnl_usdt": "Brutto PnL (USDT)",
    "net_pnl_usdt": "Netto PnL (USDT)",
    "roi_on_margin": "ROI auf Margin (%)",
    "holding_minutes": "Haltedauer (Min)",
    "target_price": "Target-Preis (USDT)",
    "liquidation_price": "Liquidationspreis (USDT)",
}


def format_for_display(df: pd.DataFrame) -> pd.DataFrame:
    display_df = df.copy()
    if "roi_on_margin" in display_df.columns:
        display_df["roi_on_margin"] = display_df["roi_on_margin"] * 100.0
    renamed = {col: DISPLAY_COLUMN_MAP[col] for col in display_df.columns if col in DISPLAY_COLUMN_MAP}
    return display_df.rename(columns=renamed)


def style_trades_table(df: pd.DataFrame) -> pd.io.formats.style.Styler:
    net_col = "Netto PnL (USDT)"

    def _row_style(row: pd.Series) -> list[str]:
        if net_col not in row.index:
            return ["" for _ in row.index]
        try:
            value = float(row[net_col])
        except Exception:
            return ["" for _ in row.index]
        if value > 0:
            return ["background-color: #102016; color: #d8f5dd;" for _ in row.index]
        if value < 0:
            return ["background-color: #241214; color: #ffd9dd;" for _ in row.index]
        return ["" for _ in row.index]

    return df.style.apply(_row_style, axis=1)


def build_strategy_summary(metadata: dict, config: dict) -> str:
    if isinstance(metadata, dict) and metadata.get("entry_rule"):
        entry_text = str(metadata["entry_rule"])
    else:
        entry_prob = config.get("entry_probability")
        if entry_prob is not None:
            try:
                entry_text = f"random entry je Candle ({float(entry_prob) * 100:.1f}% Wahrscheinlichkeit)"
            except Exception:
                entry_text = "random entry je Candle"
        else:
            entry_text = "Entry-Regel nicht hinterlegt"

    interval = config.get("interval", "n/a")
    lookback = config.get("lookback_days", "n/a")
    leverage = config.get("leverage", "n/a")
    margin = config.get("initial_margin_eur", "n/a")
    tp_price = config.get("target_price_change_pct")
    tp_roi = config.get("target_roi")
    if tp_price is not None:
        try:
            tp_text = f"TP bei +{float(tp_price) * 100:.2f}% Kursanstieg"
        except Exception:
            tp_text = "TP (Kursmodus)"
    elif tp_roi is not None:
        try:
            tp_text = f"TP bei +{float(tp_roi) * 100:.2f}% ROI auf Margin"
        except Exception:
            tp_text = "TP (ROI-Modus)"
    else:
        tp_text = "TP-Regel nicht hinterlegt"
    liq_mode = config.get("liquidation_pnl_mode")
    if liq_mode == "full_margin_loss":
        liq_text = "Liquidation als voller Margin-Verlust (-100% auf Margin)."
    else:
        liq_text = "Liquidation als preisbasiertes Exit-Modell."

    return (
        f"Strategie: {entry_text}. "
        f"Zeitrahmen: {interval}, Lookback: {lookback} Tage. "
        f"Margin: {margin} USDT, Hebel: {leverage}x. {tp_text} {liq_text}"
    )


def build_trade_time_range_text(trades: pd.DataFrame) -> str:
    if trades.empty:
        return "Trades taken from n/a to n/a"

    time_col = "entry_time" if "entry_time" in trades.columns else "exit_time"
    series = pd.to_datetime(trades[time_col], utc=True, errors="coerce").dropna()
    if series.empty:
        return "Trades taken from n/a to n/a"

    start = series.min().strftime("%d.%m.%y")
    end = series.max().strftime("%d.%m.%y")
    return f"Trades taken from {start} - {end} (UTC)"


st.set_page_config(page_title="Backtest Dashboard", layout="wide")
st.title("Backtest Dashboard")
st.caption("Visualisierung testbasierter Backtest-Ergebnisse aus lokalen Run-Ordnern.")

project_root = Path(__file__).resolve().parent

st.sidebar.markdown("### Test ausfuehren")
if st.sidebar.button("Test neu starten", use_container_width=True):
    with st.spinner("Backtest laeuft... das kann einige Minuten dauern."):
        run = subprocess.run(
            [sys.executable, "-m", "backtest.run_test1"],
            cwd=project_root,
            capture_output=True,
            text=True,
        )
    if run.returncode == 0:
        st.sidebar.success("Backtest erfolgreich beendet. Daten werden neu geladen.")
        st.cache_data.clear()
        st.rerun()
    else:
        st.sidebar.error("Backtest fehlgeschlagen. Siehe Logauszug unten.")
        log_excerpt = "\n".join((run.stdout + "\n" + run.stderr).splitlines()[-40:])
        st.sidebar.code(log_excerpt)

if st.sidebar.button("Tests neu laden", use_container_width=True):
    st.cache_data.clear()
    st.rerun()

runs = discover_runs()
if not runs:
    st.warning("Es wurden keine Runs unter `runs/` gefunden. Fuehre zuerst einen Backtest aus.")
    st.stop()

run_label_list = [f"{run['display_name']} ({run['test_name']})" for run in runs]
run_by_label = dict(zip(run_label_list, runs))
selected_label = st.sidebar.selectbox(
    "Test auswaehlen",
    options=run_label_list,
    index=0,
)
selected_run = run_by_label[selected_label]
bundle = load_run_bundle(str(selected_run["run_dir"] / "metadata.json"))

summary = bundle["summary"]
trades = bundle["trades"]
equity = bundle["equity"]
benchmark_equity = bundle.get("benchmark_equity", pd.DataFrame())
sensitivity = bundle.get("sensitivity", pd.DataFrame())
symbol_stats = bundle["symbol_stats"]
metadata = bundle["metadata"]

capital_req = None
if isinstance(metadata, dict):
    capital_req = metadata.get("capital_requirements")
if not isinstance(capital_req, dict) and isinstance(trades, pd.DataFrame) and not trades.empty:
    capital_req = compute_isolated_capital_requirements(trades)

st.sidebar.markdown("### Chart-Optionen")
include_fees = st.sidebar.toggle("Fees einbeziehen", value=True)
max_chart_points = st.sidebar.slider("Max. Chart-Punkte", min_value=1000, max_value=20000, value=8000, step=1000)

st.subheader(selected_run["display_name"])
st.caption(f"Testname: `{selected_run['test_name']}`")
st.caption(f"Run erstellt: `{selected_run.get('created_at', 'unbekannt')}`")
st.caption(build_trade_time_range_text(trades))

config_for_run = metadata.get("config", {}) if isinstance(metadata, dict) else {}
strategy_summary = build_strategy_summary(metadata if isinstance(metadata, dict) else {}, config_for_run)
st.success(strategy_summary)
if "target_price_change_pct" in config_for_run:
    st.info(f"Exit-Modus: Take Profit bei +{float(config_for_run['target_price_change_pct']) * 100:.2f}% Kursanstieg.")
elif "target_roi" in config_for_run:
    st.warning(f"Exit-Modus: Aelterer ROI-Modus (+{float(config_for_run['target_roi']) * 100:.2f}% auf Margin).")

overview_tab, trades_tab, charts_tab, details_tab = st.tabs(
    ["Overview", "Trades", "Charts", "Run Details"]
)

with overview_tab:
    render_kpi_cards(summary)
    render_capital_metrics(capital_req if isinstance(capital_req, dict) else None)

    bench_df = benchmark_equity if isinstance(benchmark_equity, pd.DataFrame) else pd.DataFrame()
    bench_has_new = (
        isinstance(bench_df, pd.DataFrame)
        and not bench_df.empty
        and {"timestamp", "strategy_equity_usdt", "passive_1x_equity_usdt", "passive_10x_liquidation_equity_usdt"}.issubset(
            set(bench_df.columns)
        )
    )
    bench_has_legacy = (
        isinstance(bench_df, pd.DataFrame)
        and not bench_df.empty
        and {"timestamp", "strategy_equity_usdt", "benchmark_equity_usdt"}.issubset(set(bench_df.columns))
    )
    if bench_has_new or bench_has_legacy:
        st.markdown("#### Bankroll vs. Buy-and-Hold (Net inkl. Fees, Zeitreihe)")
        if callable(make_bankroll_vs_benchmark_chart):
            st.plotly_chart(
                make_bankroll_vs_benchmark_chart(bench_df, max_points=max_chart_points),
                use_container_width=True,
            )
        elif callable(make_benchmark_comparison_chart):
            st.plotly_chart(
                make_benchmark_comparison_chart(bench_df, max_points=max_chart_points),
                use_container_width=True,
            )
        else:
            st.warning("Benchmark-Chart-Funktion ist aktuell nicht verfügbar.")
    elif isinstance(trades, pd.DataFrame) and not trades.empty:
        st.info(
            "Für den Vergleich fehlt `benchmark_equity.csv` oder benötigte Spalten "
            "(`timestamp`, `strategy_equity_usdt`, `passive_1x_equity_usdt`, "
            "`passive_10x_liquidation_equity_usdt`). Bitte Backtest neu ausführen oder "
            "`python -m backtest.backfill_benchmark_for_run` im Projektroot starten."
        )

    render_benchmark_metrics(metadata if isinstance(metadata, dict) else {}, bench_df)

    left, right = st.columns(2)
    with left:
        st.caption("Detail: kumulierte PnL pro Trade-Index (nicht identisch mit Zeitreihe oben).")
        try:
            eq_fig = make_equity_chart(equity, include_fees, max_points=max_chart_points)
        except TypeError:
            eq_fig = make_equity_chart(equity, include_fees)
        st.plotly_chart(eq_fig, use_container_width=True)
        st.plotly_chart(make_trade_histogram(trades, include_fees), use_container_width=True)
    with right:
        st.plotly_chart(make_symbol_pnl_chart(symbol_stats), use_container_width=True)
        st.plotly_chart(make_fees_chart(trades), use_container_width=True)

with trades_tab:
    if trades.empty:
        st.info("Keine Trades fuer diesen Test vorhanden.")
    else:
        all_symbols = sorted(trades["symbol"].dropna().unique().tolist())
        all_exit_reasons = sorted(trades["exit_reason"].dropna().unique().tolist())

        col1, col2, col3, col4 = st.columns(4)
        selected_symbols = col1.multiselect("Symbole", all_symbols)
        selected_reasons = col2.multiselect("Exit-Gruende", all_exit_reasons)
        only_winners = col3.checkbox("Nur Gewinner")
        only_losers = col4.checkbox("Nur Verlierer")

        filtered = filter_trades(
            trades,
            symbols=selected_symbols,
            exit_reasons=selected_reasons,
            only_winners=only_winners,
            only_losers=only_losers,
        )
        filtered = filtered.sort_values("exit_time", ascending=False)
        st.caption(f"Gefilterte Trades: {len(filtered):,}")
        default_cols = [
            "symbol",
            "entry_time",
            "exit_time",
            "exit_reason",
            "margin_usdt",
            "notional_usdt",
            "leverage",
            "quantity",
            "gross_pnl_usdt",
            "net_pnl_usdt",
            "roi_on_margin",
            "entry_fee_usdt",
            "exit_fee_usdt",
        ]
        available_default = [col for col in default_cols if col in filtered.columns]
        shown_cols = st.multiselect("Angezeigte Spalten", filtered.columns.tolist(), default=available_default)
        row_limit = st.slider("Zeilen anzeigen", min_value=100, max_value=10000, value=1500, step=100)
        table_df = filtered[shown_cols].head(row_limit) if shown_cols else filtered.head(row_limit)
        table_df = format_for_display(table_df)
        st.dataframe(style_trades_table(table_df), use_container_width=True, hide_index=True)
        st.download_button(
            label="Gefilterte Trades als CSV herunterladen",
            data=filtered.to_csv(index=False).encode("utf-8"),
            file_name=f"{selected_run['test_name']}_filtered_trades.csv",
            mime="text/csv",
        )

with charts_tab:
    if trades.empty:
        st.info("Keine Chart-Daten fuer diesen Test vorhanden.")
    else:
        plot_source = trades.sort_values("exit_time").reset_index(drop=True)
        if len(plot_source) > max_chart_points:
            step = max(len(plot_source) // max_chart_points, 1)
            plot_source = plot_source.iloc[::step]
        st.plotly_chart(make_trade_pnl_chart(plot_source, include_fees), use_container_width=True)
        if not equity.empty:
            drawdown_df = equity.copy()
            st.line_chart(
                drawdown_df.set_index("trade_index")[["drawdown_usdt"]],
                use_container_width=True,
            )

with details_tab:
    meta_col, sens_col = st.columns([2, 3])
    with meta_col:
        st.markdown("#### Konfiguration")
        render_metadata(metadata)
    with sens_col:
        st.markdown("#### Sensitivity")
        if isinstance(sensitivity, pd.DataFrame) and not sensitivity.empty:
            st.dataframe(format_for_display(sensitivity), use_container_width=True, hide_index=True)
        else:
            st.info("Keine Sensitivity-Daten vorhanden.")

        st.markdown("#### Symbol-Stats")
        if isinstance(symbol_stats, pd.DataFrame) and not symbol_stats.empty:
            st.dataframe(format_for_display(symbol_stats), use_container_width=True, hide_index=True)
        else:
            st.info("Keine Symbol-Stats vorhanden.")
