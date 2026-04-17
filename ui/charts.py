from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

__all__ = [
    "make_equity_chart",
    "make_bankroll_vs_benchmark_chart",
    "make_trade_pnl_chart",
    "make_symbol_pnl_chart",
    "make_trade_histogram",
    "make_benchmark_comparison_chart",
    "make_fees_chart",
]


def _downsample(df: pd.DataFrame, max_points: int) -> pd.DataFrame:
    if df.empty or len(df) <= max_points:
        return df
    step = max(len(df) // max_points, 1)
    sampled = df.iloc[::step].copy()
    if sampled.iloc[-1].name != df.iloc[-1].name:
        sampled = pd.concat([sampled, df.tail(1)], ignore_index=True)
    return sampled


def make_equity_chart(equity: pd.DataFrame, include_fees: bool, *, max_points: int = 10_000) -> go.Figure:
    if equity.empty:
        return go.Figure()

    y_col = "cumulative_net_pnl_usdt" if include_fees else "cumulative_gross_pnl_usdt"
    title = "Kumulierte PnL (mit Fees)" if include_fees else "Kumulierte PnL (ohne Fees)"
    plot_df = _downsample(equity, max_points=max_points)
    fig = px.line(plot_df, x="trade_index", y=y_col, title=title)
    fig.update_layout(xaxis_title="Trade #", yaxis_title="USDT")
    return fig


def make_trade_pnl_chart(trades: pd.DataFrame, include_fees: bool) -> go.Figure:
    if trades.empty:
        return go.Figure()

    plot_df = trades.sort_values("exit_time").reset_index(drop=True).copy()
    plot_df["trade_index"] = plot_df.index + 1
    plot_df = _downsample(plot_df, max_points=8_000)
    y_col = "net_pnl_usdt" if include_fees else "gross_pnl_usdt"
    title = "PnL pro Trade (mit Fees)" if include_fees else "PnL pro Trade (ohne Fees)"
    fig = px.scatter(plot_df, x="trade_index", y=y_col, color="symbol", title=title, render_mode="webgl")
    fig.update_traces(marker={"size": 3, "opacity": 0.6})
    fig.update_layout(xaxis_title="Trade #", yaxis_title="USDT", showlegend=False)
    return fig


def make_symbol_pnl_chart(symbol_stats: pd.DataFrame) -> go.Figure:
    if symbol_stats.empty:
        return go.Figure()
    fig = px.bar(
        symbol_stats.sort_values("total_net_pnl_usdt"),
        x="symbol",
        y="total_net_pnl_usdt",
        title="Netto-PnL nach Symbol",
    )
    fig.update_layout(xaxis_title="Symbol", yaxis_title="USDT")
    return fig


def make_trade_histogram(trades: pd.DataFrame, include_fees: bool) -> go.Figure:
    if trades.empty:
        return go.Figure()
    x_col = "net_pnl_usdt" if include_fees else "gross_pnl_usdt"
    title = "Verteilung der Trade-PnLs (mit Fees)" if include_fees else "Verteilung der Trade-PnLs (ohne Fees)"
    fig = px.histogram(trades, x=x_col, nbins=60, title=title)
    fig.update_layout(xaxis_title="USDT", yaxis_title="Anzahl Trades")
    return fig


def make_bankroll_vs_benchmark_chart(
    benchmark_equity: pd.DataFrame,
    *,
    max_points: int = 10_000,
) -> go.Figure:
    """Strategie-Bankroll vs. passive Referenzen (1× und 10× mit Liquidation), optional Legacy-Spalte."""
    if benchmark_equity.empty:
        return go.Figure()
    cols = set(benchmark_equity.columns)
    if not {"timestamp", "strategy_equity_usdt"}.issubset(cols):
        return go.Figure()
    has_new = "passive_1x_equity_usdt" in cols and "passive_10x_liquidation_equity_usdt" in cols
    has_legacy = "benchmark_equity_usdt" in cols
    if not has_new and not has_legacy:
        return go.Figure()

    plot_df = benchmark_equity.sort_values("timestamp").copy()
    plot_df = _downsample(plot_df, max_points=max_points)
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=plot_df["timestamp"],
            y=plot_df["strategy_equity_usdt"],
            name="Strategie (Bankroll)",
            mode="lines",
        )
    )
    if has_new:
        fig.add_trace(
            go.Scatter(
                x=plot_df["timestamp"],
                y=plot_df["passive_1x_equity_usdt"],
                name="Passiv 1×",
                mode="lines",
            )
        )
        fig.add_trace(
            go.Scatter(
                x=plot_df["timestamp"],
                y=plot_df["passive_10x_liquidation_equity_usdt"],
                name="Passiv 10× + Liq.",
                mode="lines",
            )
        )
    elif has_legacy:
        fig.add_trace(
            go.Scatter(
                x=plot_df["timestamp"],
                y=plot_df["benchmark_equity_usdt"],
                name="Passiv (Legacy-Spalte)",
                mode="lines",
            )
        )
    fig.update_layout(
        title="Bankroll vs. passive Referenzen (1× / 10× + Liquidation)",
        xaxis_title="Zeit (UTC)",
        yaxis_title="USDT",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    return fig


def make_benchmark_comparison_chart(benchmark_equity: pd.DataFrame, *, max_points: int = 10_000) -> go.Figure:
    """Alias; nutzt dieselbe Darstellung wie `make_bankroll_vs_benchmark_chart`."""
    return make_bankroll_vs_benchmark_chart(benchmark_equity, max_points=max_points)


def make_fees_chart(trades: pd.DataFrame) -> go.Figure:
    if trades.empty:
        return go.Figure()
    by_symbol = (
        trades.assign(total_fees_usdt=trades["entry_fee_usdt"] + trades["exit_fee_usdt"])
        .groupby("symbol", as_index=False)["total_fees_usdt"]
        .sum()
        .sort_values("total_fees_usdt", ascending=False)
    )
    fig = px.bar(by_symbol, x="symbol", y="total_fees_usdt", title="Fees nach Symbol")
    fig.update_layout(xaxis_title="Symbol", yaxis_title="USDT")
    return fig
