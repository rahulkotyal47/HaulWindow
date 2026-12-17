from enum import IntEnum


class Risk(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4


RANKING = (
    ("severe_miles", "Severe risk miles"),
    ("high_miles", "High risk miles"),
    ("average", "average risk"),
    ("duration", "travel time"),
)


def classify(wind, rain, snow, load):
    wind_level = Risk(sum(wind >= limit for limit in (25, 35, 45, 55)))
    rain_level = Risk(sum(rain >= limit for limit in (0.10, 0.25, 0.50)) + (rain > 1.00))
    snow_level = Risk(sum(snow >= limit for limit in (0.5, 1.0, 2.0)) + (snow > 3.0))
    wind_rule = f"Wind · {wind:g} mph"
    if wind_level == Risk.NO_TRAVEL:
        wind_rule = "Wind ≥55 mph · applies to any load"
    elif wind_level == Risk.SEVERE and load > 30_000:
        wind_level = Risk.NO_TRAVEL
        wind_rule = "Wind 45–<55 mph and load >30,000 lb"
    elif wind_level == Risk.HIGH and load > 40_000:
        wind_level = Risk.SEVERE
        wind_rule = "Wind 35–<45 mph and load >40,000 lb"

    candidates = [(wind_level, wind_rule), (rain_level, f"Rain · {rain:g} in/hr"),
                  (snow_level, f"Snow · {snow:g} in/hr")]
    level = max(risk for risk, _ in candidates)
    rule = "All readings in the Low range" if level == Risk.LOW else " / ".join(
        rule for risk, rule in candidates if risk == level
    )
    return level, rule


def summarize(routes):
    eligible = sorted(
        (route for route in routes if route["eligible"]),
        key=lambda route: tuple(route[key] for key, _ in RANKING),
    )
    if not eligible:
        return {"route_id": None, "reason": "Every available route has No Travel exposure or incomplete forecasts."}
    winner, *others = eligible
    reason = "The only route with full coverage and zero No Travel miles."
    evidence = None
    if others:
        runner = min(others, key=lambda route: route["duration"])
        reason = "Tied on all four ranking criteria."
        for key, title in RANKING:
            if winner[key] != runner[key]:
                delta = runner[key] - winner[key]
                amount = f"{delta:.1f} mi" if key.endswith("_miles") else (
                    f"{delta / 60:.1f} min" if key == "duration" else f"{delta:.2f} points"
                )
                if key.endswith("_miles"):
                    reason = f"{delta:.1f} fewer {title.split()[0]} miles than {runner['name']}."
                elif key == "duration":
                    reason = f"{amount} faster than {runner['name']} after the risk metrics tied."
                else:
                    reason = f"Average risk is {amount} lower than {runner['name']}."
                if key != "duration" and winner["duration"] > runner["duration"]:
                    extra = (winner["duration"] - runner["duration"]) / 60
                    reason += f" Adds {extra:.0f} min of travel."
                level = {"severe_miles": Risk.SEVERE, "high_miles": Risk.HIGH}.get(key)
                if level is not None:
                    index = next((i for i, point in enumerate(runner.get("checkpoints", []))
                                  if point["risk"] == level), None)
                    if index is not None:
                        evidence = {"route_id": runner["id"], "checkpoint": index}
                break
    return {"route_id": winner["id"], "reason": reason, "evidence": evidence}
