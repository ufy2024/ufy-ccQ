"""Backtest performance report generation."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from math import sqrt
from typing import Any

from ccq.core.models import Fill


@dataclass
class BacktestReport:
    """Performance metrics from a backtest run."""

    strategy_name: str = ""
    pair: str = ""
    start_ts: int = 0
    end_ts: int = 0

    # Capital
    initial_capital: Decimal = Decimal("0")
    final_capital: Decimal = Decimal("0")

    # Returns
    total_return_pct: float = 0.0
    annualized_return_pct: float = 0.0

    # Risk metrics
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    max_drawdown_pct: float = 0.0
    max_drawdown_duration_bars: int = 0

    # Trade stats
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    win_rate: float = 0.0
    profit_factor: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    avg_win_loss_ratio: float = 0.0

    # Fees
    total_fees: Decimal = Decimal("0")

    # Equity curve
    equity_curve: list[dict[str, Any]] = field(default_factory=list)
    fills: list[Fill] = field(default_factory=list)

    def summary(self) -> str:
        """Return a human-readable performance summary."""
        lines = [
            f"{'='*60}",
            f"  Backtest Report: {self.strategy_name} on {self.pair}",
            f"{'='*60}",
            f"  Initial Capital:     {self.initial_capital}",
            f"  Final Capital:       {self.final_capital}",
            f"  Total Return:        {self.total_return_pct:+.2f}%",
            f"  Annualized Return:   {self.annualized_return_pct:+.2f}%",
            f"  Sharpe Ratio:        {self.sharpe_ratio:.3f}",
            f"  Sortino Ratio:       {self.sortino_ratio:.3f}",
            f"  Max Drawdown:        {self.max_drawdown_pct:.2f}%",
            f"  Max DD Duration:     {self.max_drawdown_duration_bars} bars",
            f"  {'─'*56}",
            f"  Total Trades:        {self.total_trades}",
            f"  Win Rate:            {self.win_rate:.1f}%",
            f"  Profit Factor:       {self.profit_factor:.2f}",
            f"  Avg Win:             {self.avg_win:.6f}",
            f"  Avg Loss:            {self.avg_loss:.6f}",
            f"  Win/Loss Ratio:      {self.avg_win_loss_ratio:.2f}",
            f"  Total Fees:          {self.total_fees}",
            f"{'='*60}",
        ]
        return "\n".join(lines)


def generate_report(
    strategy_name: str,
    pair: str,
    initial_capital: Decimal,
    equity_curve: list[dict[str, Any]],
    fills: list[Fill],
    start_ts: int,
    end_ts: int,
) -> BacktestReport:
    """Generate a complete backtest report from equity curve and fills."""
    report = BacktestReport(
        strategy_name=strategy_name,
        pair=pair,
        start_ts=start_ts,
        end_ts=end_ts,
        initial_capital=initial_capital,
        equity_curve=equity_curve,
        fills=fills,
    )

    if not equity_curve:
        return report

    # Final capital
    report.final_capital = Decimal(str(equity_curve[-1]["equity"]))

    # Returns
    init_f = float(initial_capital)
    final_f = float(report.final_capital)
    if init_f > 0:
        report.total_return_pct = ((final_f - init_f) / init_f) * 100

        # Annualized (assume 1m bars, ~525600 per year)
        num_bars = len(equity_curve)
        if num_bars > 1:
            bars_per_year = 525600  # 1-minute bars
            years = num_bars / bars_per_year
            if years > 0:
                report.annualized_return_pct = (
                    ((final_f / init_f) ** (1 / years) - 1) * 100
                )

    # Equity-based metrics
    equities = [float(e["equity"]) for e in equity_curve]
    returns = []
    for i in range(1, len(equities)):
        if equities[i - 1] > 0:
            returns.append((equities[i] - equities[i - 1]) / equities[i - 1])

    if returns:
        avg_ret = sum(returns) / len(returns)
        std_ret = _std(returns)

        # Sharpe (annualized, assuming 1m bars)
        if std_ret > 0:
            report.sharpe_ratio = (avg_ret / std_ret) * sqrt(525600)

        # Sortino
        neg_returns = [r for r in returns if r < 0]
        downside_std = _std(neg_returns) if neg_returns else 0.0
        if downside_std > 0:
            report.sortino_ratio = (avg_ret / downside_std) * sqrt(525600)

    # Max drawdown
    peak = equities[0]
    max_dd = 0.0
    max_dd_duration = 0
    current_dd_start = 0
    for i, eq in enumerate(equities):
        if eq > peak:
            peak = eq
            duration = i - current_dd_start
            max_dd_duration = max(max_dd_duration, duration)
            current_dd_start = i
        dd = (peak - eq) / peak if peak > 0 else 0
        if dd > max_dd:
            max_dd = dd
    report.max_drawdown_pct = max_dd * 100
    report.max_drawdown_duration_bars = max_dd_duration

    # Trade analysis from fills
    trades = _pair_fills_to_trades(fills)
    report.total_trades = len(trades)
    report.total_fees = sum((f.fee for f in fills), Decimal("0"))

    wins = [t for t in trades if t > 0]
    losses = [t for t in trades if t < 0]
    report.winning_trades = len(wins)
    report.losing_trades = len(losses)
    report.win_rate = (len(wins) / len(trades) * 100) if trades else 0.0
    report.avg_win = (sum(wins) / len(wins)) if wins else 0.0
    report.avg_loss = (sum(losses) / len(losses)) if losses else 0.0
    report.avg_win_loss_ratio = (
        (report.avg_win / abs(report.avg_loss)) if report.avg_loss != 0 else 0.0
    )

    total_wins = sum(wins) if wins else 0.0
    total_losses = abs(sum(losses)) if losses else 0.0
    report.profit_factor = (total_wins / total_losses) if total_losses > 0 else float("inf")

    return report


def _pair_fills_to_trades(fills: list[Fill]) -> list[float]:
    """Convert fills to a list of trade P&L values (per round-trip)."""
    trades: list[float] = []
    open_fills: dict[str, list[Fill]] = {}

    for fill in sorted(fills, key=lambda f: f.timestamp):
        key = fill.pair
        if key not in open_fills:
            open_fills[key] = []

        opens = open_fills[key]
        if not opens or opens[0].side == fill.side:
            opens.append(fill)
        else:
            # Closing trade
            open_fill = opens.pop(0)
            if open_fill.side == "buy":
                pnl = float(fill.price - open_fill.price) * float(min(fill.qty, open_fill.qty))
            else:
                pnl = float(open_fill.price - fill.price) * float(min(fill.qty, open_fill.qty))
            pnl -= float(fill.fee + open_fill.fee)
            trades.append(pnl)

    return trades


def _std(values: list[float]) -> float:
    """Standard deviation of a list."""
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    variance = sum((v - mean) ** 2 for v in values) / (len(values) - 1)
    return sqrt(variance)
