"""How far the provider's closes are from official ones, in counts and percentages only."""

LEVELS = (0.0005, 0.001, 0.002, 0.005)


def compare(
    official: list[tuple[str, str, float]],
    held: dict[tuple[str, str], float | None],
    limit: float,
) -> list[str]:
    """official holds (ticker, day, close). Returns lines that show no price."""
    gaps, missing = [], []
    for ticker, day, close in official:
        ours = held.get((ticker, day))
        if ours is None:
            missing.append(f"{ticker} {day}")
        else:
            gaps.append((abs(ours / close - 1), ticker, day))
    lines = [f"Compared {len(gaps)} closes. Not held: {', '.join(missing) or 'none'}."]
    if not gaps:
        return lines
    same = sum(gap < 1e-9 for gap, *_ in gaps)
    lines.append(f"Exactly the same: {same} ({same / len(gaps):.0%})")
    for level in LEVELS:
        count = sum(gap > level for gap, *_ in gaps)
        lines.append(f"More than {level:.2%} apart: {count} ({count / len(gaps):.0%})")
    over = [f"{ticker} {day}" for gap, ticker, day in sorted(gaps, reverse=True) if gap > limit]
    lines.append(f"Over the limit of {limit:.2%}: {', '.join(over) or 'none'}")
    if not over:
        # With no case in n tries, the true rate can still be as high as about 3/n (95% sure).
        most = min(1.0, 3 / len(gaps))
        lines.append(f"With none in {len(gaps)}, the true share can still be up to {most:.1%}.")
    return lines
