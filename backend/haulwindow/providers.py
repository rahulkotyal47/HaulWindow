from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from math import exp, isfinite
from urllib.parse import quote

import requests
from django.conf import settings
from django.core.cache import cache

from .geometry import METERS_PER_MILE, Route


class ProviderError(Exception):
    pass


def get_json(url, params, label):
    try:
        response = requests.get(url, params=params, timeout=(4, 10))
        response.raise_for_status()
        return response.json()
    except requests.RequestException:
        raise ProviderError(f"{label} is unavailable or rejected this request. Try a different trip or try again shortly.") from None


def geocode(address):
    key = "geocode:" + sha256(address.casefold().encode()).hexdigest()
    result = cache.get(key)
    if result is not None:
        return result
    data = get_json(
        f"https://api.tomtom.com/search/2/geocode/{quote(address, safe='')}.json",
        {"key": settings.TOMTOM_API_KEY, "limit": 1}, "Location search",
    )
    if not data.get("results"):
        raise ProviderError(f'Could not find “{address}”. Try adding a state or country.')
    result = data["results"][0]
    location = result["position"]
    match = (f"{location['lat']},{location['lon']}", result["address"]["freeformAddress"])
    cache.set(key, match, 1800)
    return match


def live_routes(origin, destination, departure):
    if not settings.TOMTOM_API_KEY:
        raise ProviderError("Live routing needs TOMTOM_API_KEY on the server. You can explore the sample trip now.")
    with ThreadPoolExecutor(max_workers=2) as pool:
        start, end = pool.map(geocode, [origin, destination])
    if start[0] == end[0]:
        raise ProviderError("Select different origin and destination locations.")
    data = get_json(
        f"https://api.tomtom.com/routing/1/calculateRoute/{start[0]}:{end[0]}/json",
        {"key": settings.TOMTOM_API_KEY, "travelMode": "truck", "vehicleCommercial": "true",
         "routeRepresentation": "polyline", "maxAlternatives": 2,
         "sectionType": "travelMode",
         "extendedRouteRepresentation": ["distance", "travelTime"],
         "departAt": departure.isoformat(timespec="seconds")}, "Truck routing",
    )

    routes = []
    seen = set()
    for item in data.get("routes", []):
        if any(section.get("sectionType") == "TRAVEL_MODE" and section.get("travelMode") != "truck"
               for section in item.get("sections", [])):
            continue
        points = [[p["longitude"], p["latitude"]] for leg in item["legs"] for p in leg["points"]]
        signature = tuple((round(lon, 5), round(lat, 5)) for lon, lat in points)
        if len(set(signature)) < 2 or signature in seen:
            continue
        seen.add(signature)
        summary = item["summary"]
        miles = summary["lengthInMeters"] / METERS_PER_MILE
        progress = [(step["distanceInMeters"] / METERS_PER_MILE, step["travelTimeInSeconds"])
                    for step in item.get("progress", [])
                    if "distanceInMeters" in step and "travelTimeInSeconds" in step
                    and 0 < step["distanceInMeters"] / METERS_PER_MILE < miles]
        index = len(routes) + 1
        routes.append(Route(str(index), f"Route {index}", points, summary["lengthInMeters"],
                            summary["travelTimeInSeconds"], progress))
    if not routes:
        raise ProviderError("TomTom returned no usable routes covered by the truck profile for these locations.")
    return routes, start[1], end[1]


def sample_routes():
    paths = [
        ("I-25 Direct", 114, 110, [[-104.99, 39.74], [-104.93, 39.65], [-104.88, 39.54],
         [-104.87, 39.42], [-104.93, 39.32], [-104.87, 39.14], [-104.82, 39.00],
         [-104.83, 38.84], [-104.73, 38.62], [-104.64, 38.43], [-104.61, 38.27]]),
        ("Front Range Bypass", 127, 128, [[-104.99, 39.74], [-105.10, 39.68], [-105.13, 39.54],
         [-105.25, 39.43], [-105.23, 39.29], [-105.27, 39.11], [-105.16, 38.96],
         [-105.04, 38.86], [-104.94, 38.74], [-104.95, 38.57], [-104.79, 38.42],
         [-104.71, 38.30], [-104.61, 38.27]]),
        ("Eastern Plains", 144, 146, [[-104.99, 39.74], [-104.80, 39.71], [-104.62, 39.67],
         [-104.44, 39.52], [-104.39, 39.35], [-104.44, 39.16], [-104.44, 39.02],
         [-104.37, 38.85], [-104.41, 38.71], [-104.31, 38.53], [-104.41, 38.35],
         [-104.61, 38.27]]),
    ]
    return [
        Route(str(index), name, points, miles * METERS_PER_MILE, mins * 60, [])
        for index, (name, miles, mins, points) in enumerate(paths, 1)
    ], "Denver, CO", "Pueblo, CO"


def hour_floor(when):
    return when.replace(minute=0, second=0, microsecond=0)


def hour_ceil(when):
    return hour_floor(when + timedelta(hours=1)) if when != hour_floor(when) else when


def weather_location(point):
    return tuple(round(value, 4) for value in point)


def sample_weather(point, when, anchor):
    offset = (when - anchor).total_seconds() / 3600
    lon, lat = point
    front = exp(-((lat - (39.36 + offset * .065)) / .25) ** 2 - ((lon + 104.9 - offset * .22) / .24) ** 2)
    plains = exp(-((lon + 104.41) / .12) ** 2 - ((lat - 39.02) / .37) ** 2)
    snow_band = exp(-((offset - 22) / 5) ** 2 - ((lon + 105.08) / .22) ** 2 - ((lat - 39.10) / .62) ** 2)
    wind = round(15 + 35 * front + 23 * plains, 1)
    if -105.01 < lon < -104.82 and 39.31 < lat < 39.60 and 0 <= offset <= 1:
        wind = 47.0
    return [wind, round(.02 + .15 * front + .27 * plains, 2), round(2.7 * snow_band, 2)]


def forecast_batch(points, start, days):
    url = "https://api.open-meteo.com/v1/forecast"
    params = {"longitude": ",".join(str(lon) for lon, _ in points),
              "latitude": ",".join(str(lat) for _, lat in points),
              "hourly": "wind_speed_10m,rain,showers,snowfall", "wind_speed_unit": "mph",
              "timezone": "GMT", "start_date": start.isoformat(),
              "end_date": (start + timedelta(days=days - 1)).isoformat()}
    if settings.OPEN_METEO_API_KEY:
        url = "https://customer-api.open-meteo.com/v1/forecast"
        params["apikey"] = settings.OPEN_METEO_API_KEY
    response = get_json(url, params, "Weather forecast")
    series = response if isinstance(response, list) else [response]
    return decode_forecasts(points, series)


def decode_forecasts(points, series):
    if len(series) != len(points):
        raise ProviderError("The weather provider returned incomplete location data.")
    result = {}
    for point, data in zip(points, series):
        hourly = data.get("hourly", {})
        readings = zip(hourly.get("time", []), hourly.get("wind_speed_10m", []),
                       hourly.get("rain", []), hourly.get("showers", []), hourly.get("snowfall", []))
        result[point] = {
            datetime.fromisoformat(time).replace(tzinfo=UTC): [wind, (rain + showers) / 25.4, snow / 2.54]
            for time, wind, rain, showers, snow in readings
            if all(isinstance(value, (int, float)) and isfinite(value) and 0 <= value <= 10_000
                   for value in (wind, rain, showers, snow))
        }
    return result


def forecast_dates(anchor, end):
    today = datetime.now(UTC).date()
    start = max(today, anchor.date())
    end_date = min(end.date(), today + timedelta(days=6))
    return start, end_date


def live_weather(points, anchor, end):
    start, end_date = forecast_dates(anchor, end)
    if end_date < start:
        return {}
    days = (end_date - start).days + 1
    by_point = {}
    missing = []
    keys = {point: f"weather:{point[0]}:{point[1]}:{start}:{days}" for point in points}
    for point in points:
        values = cache.get(keys[point])
        if values is None:
            missing.append(point)
        else:
            by_point[point] = values
    batches = [missing[i:i + 30] for i in range(0, len(missing), 30)]
    with ThreadPoolExecutor(max_workers=5) as pool:
        for partial in pool.map(lambda batch: forecast_batch(batch, start, days), batches):
            for point, values in partial.items():
                cache.set(keys[point], values, 900)
            by_point.update(partial)
    return by_point
