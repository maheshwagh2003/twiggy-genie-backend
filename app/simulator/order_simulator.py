from datetime import datetime, timedelta

# (status, fraction of the ETA window at which it is reached)
STAGES = (("PLACED", 0.0), ("ACCEPTED", 0.05), ("PREPARING", 0.15),
          ("OUT_FOR_DELIVERY", 0.60), ("DELIVERED", 1.0))
CANCELLABLE = frozenset({"PLACED", "ACCEPTED"})
TERMINAL = frozenset({"DELIVERED", "CANCELLED"})


def window(eta_minutes: int, speed: float) -> timedelta:
    return timedelta(minutes=eta_minutes / max(speed, 0.001))


def reached_stages(placed_at: datetime, eta_minutes: int, now: datetime, *, enabled: bool, speed: float):
    """[(status, occurred_at)] for every stage reached by `now`. PLACED is always included."""
    if not enabled:
        return [("PLACED", placed_at)]
    total = window(eta_minutes, speed)
    return [(name, placed_at + total * frac) for name, frac in STAGES
            if name == "PLACED" or placed_at + total * frac <= now]