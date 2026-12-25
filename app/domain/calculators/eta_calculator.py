import math

DEFAULT_DISTANCE_KM = 3.0


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def estimate_eta(prep_minutes: list[int], distance_km: float, speed_kmph: float, handling_minutes: int) -> int:
    """ETA = max(prep of items) + handling + ceil(distance / speed * 60). Items cook in parallel."""
    prep = max(prep_minutes) if prep_minutes else 0
    travel = max(1, math.ceil(distance_km / speed_kmph * 60))
    return prep + handling_minutes + travel