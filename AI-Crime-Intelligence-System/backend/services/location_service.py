"""Address to coordinates conversion using Nominatim (OpenStreetMap data).

Results are cached in memory. If geocoding fails or is rate limited, the
function returns None and the citizen can supply coordinates manually.
"""
from functools import lru_cache

from geopy.exc import GeocoderServiceError, GeocoderTimedOut, GeocoderUnavailable
from geopy.geocoders import Nominatim

_geolocator = Nominatim(user_agent="ai-crime-intelligence-academic-prototype", timeout=5)


@lru_cache(maxsize=512)
def geocode_address(address: str) -> tuple[float, float] | None:
    """Return (latitude, longitude) for an address, or None if it cannot be resolved."""
    if not address or not address.strip():
        return None
    try:
        location = _geolocator.geocode(address)
    except (GeocoderTimedOut, GeocoderUnavailable, GeocoderServiceError):
        return None
    if location is None:
        return None
    return round(location.latitude, 6), round(location.longitude, 6)
