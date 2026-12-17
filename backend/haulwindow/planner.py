from datetime import timedelta

from .providers import hour_ceil, hour_floor, live_weather, sample_weather, weather_location
from .risk import Risk, classify, summarize


def corridor_points(routes, spacing):
    # Use a separate, bounded spatial grid for the animation, independent of ETA checkpoints.
    points = {}
    for route in routes:
        for mile in route.checkpoints(spacing):
            lon, lat = route.point(mile)
            cell = round(lon / .08), round(lat / .08)
            points.setdefault(cell, (round(lon, 4), round(lat, 4)))
    return list(points.values())


def score_route(route, miles, departure, load, weather_at):
    checkpoints, segments = [], []
    mileage = {risk: 0.0 for risk in Risk}
    unknown = 0.0
    bounds = [0, *((a + b) / 2 for a, b in zip(miles, miles[1:])), route.miles]
    for i, mile in enumerate(miles):
        point = route.point(mile)
        eta = departure + timedelta(seconds=route.elapsed(mile))
        wind_time, precip_time = hour_floor(eta), hour_ceil(eta)
        wind_frame = weather_at(point, wind_time)
        precip_frame = weather_at(point, precip_time)
        data = [wind_frame[0], *precip_frame[1:]] if wind_frame and precip_frame else None
        risk, rule = classify(*data, load) if data else (None, "Forecast unavailable at arrival")
        span = bounds[i + 1] - bounds[i]
        if risk is None:
            unknown += span
        else:
            mileage[risk] += span
        checkpoints.append({"point": point, "mile": mile, "eta": eta.isoformat(), "risk": risk,
                            "weather": data, "rule": rule, "wind_time": wind_time.isoformat(),
                            "precip_time": precip_time.isoformat()})
        segments.append({"points": route.slice(bounds[i], bounds[i + 1]), "risk": risk, "checkpoint": i})
    return {
        "id": route.id, "name": route.name, "duration": route.seconds, "miles": route.miles,
        "arrival": (departure + timedelta(seconds=route.seconds)).isoformat(),
        "severe_miles": mileage[Risk.SEVERE], "high_miles": mileage[Risk.HIGH],
        "no_travel_miles": mileage[Risk.NO_TRAVEL], "unknown_miles": unknown,
        "average": None if unknown else sum(risk * count for risk, count in mileage.items()) / route.miles,
        "eligible": not unknown and not mileage[Risk.NO_TRAVEL],
        "checkpoints": checkpoints, "segments": segments,
    }


def forecast_targets(routes, departure, spacing):
    anchor = hour_floor(departure)
    times = [anchor + timedelta(hours=offset) for offset in range(49)]
    checkpoint_sets = [route.checkpoints(spacing) for route in routes]
    corridor_spacing = max(12, round(sum(route.miles for route in routes) / 150))
    corridor = corridor_points(routes, corridor_spacing)
    points = set(corridor)
    for route, miles in zip(routes, checkpoint_sets):
        points.update(weather_location(route.point(mile)) for mile in miles)

    end = max(times[-1], departure + timedelta(hours=2, seconds=max(route.seconds for route in routes)))
    return times, checkpoint_sets, corridor, sorted(points), hour_ceil(end)


def build_plan(routes, origin, destination, departure, load, spacing, sample, weather=None):
    times, checkpoint_sets, corridor, points, end = forecast_targets(routes, departure, spacing)
    anchor = times[0]
    if sample:
        def weather_at(point, when):
            return sample_weather(point, when, anchor)
    else:
        if weather is None:
            weather = live_weather(points, anchor, end)

        def weather_at(point, when):
            return weather.get(weather_location(point), {}).get(when)

    def evaluate(when):
        results = [score_route(route, miles, when, load, weather_at)
                   for route, miles in zip(routes, checkpoint_sets)]
        return {"departure": when.isoformat(), "routes": results, "recommendation": summarize(results)}

    return {
        "origin": origin, "destination": destination, "mode": "sample" if sample else "live",
        "warnings": [] if len(routes) == 3 else [f"{len(routes)} distinct truck route option(s) available for this trip."],
        "baseline": evaluate(departure), "later": evaluate(departure + timedelta(hours=2)),
        "forecast": {"times": [when.isoformat() for when in times], "points": corridor,
                     "frames": [[weather_at(point, when) for point in corridor] for when in times]},
    }
