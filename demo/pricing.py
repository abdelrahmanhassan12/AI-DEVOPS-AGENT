"""A tiny demo app with a deliberate bug, so CI fails and the agent has
something real to diagnose."""


def apply_discount(price: float, percent: float) -> float:
    """Return the price after a percentage discount, e.g. 10 means 10% off."""
    return price - percent  # BUG (on purpose): should be price * (1 - percent / 100)
