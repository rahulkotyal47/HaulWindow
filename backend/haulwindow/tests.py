from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient

from .geometry import METERS_PER_MILE, Route
from .planner import build_plan, score_route
from .providers import ProviderError, forecast_batch, hour_ceil, live_routes, sample_routes
from .risk import Risk, classify, summarize


class RiskTests(SimpleTestCase):
    def test_thresholds(self):
        cases = [
            (0, [24.9, 25, 34.9, 35, 44.9, 45, 54.9, 55], [0, 1, 1, 2, 2, 3, 3, 4]),
            (1, [.099, .1, .249, .25, .499, .5, 1, 1.01], [0, 1, 1, 2, 2, 3, 3, 4]),
            (2, [.49, .5, .99, 1, 1.99, 2, 3, 3.01], [0, 1, 1, 2, 2, 3, 3, 4]),
        ]
        for field, values, expected in cases:
            for value, level in zip(values, expected):
                with self.subTest(field=field, value=value):
                    readings = [0, 0, 0]
                    readings[field] = value
                    self.assertEqual(classify(*readings, 0)[0], level)

    def test_load_boundaries_and_worst_condition(self):
        self.assertEqual(classify(47, 0, 0, 30_000)[0], Risk.SEVERE)
        risk, rule = classify(47, 0, 0, 30_001)
        self.assertEqual(risk, Risk.NO_TRAVEL)
        self.assertIn("30,000", rule)
        self.assertEqual(classify(40, 0, 0, 40_000)[0], Risk.HIGH)
        self.assertEqual(classify(40, 0, 0, 40_001)[0], Risk.SEVERE)
        self.assertEqual(classify(40, 0, 4, 40_001)[0], Risk.NO_TRAVEL)

    def test_each_tiebreaker_in_precedence_order(self):
        keys = ["severe_miles", "high_miles", "average", "duration"]
        baseline = dict.fromkeys(keys, 5) | {"eligible": True}
        first = baseline | {"id": "a", "name": "A"}
        for index, key in enumerate(keys):
            slower = {later_key: 1 for later_key in keys[index + 1:]}
            second = baseline | {"id": "b", "name": "B", key: 6} | slower
            self.assertEqual(summarize([second, first])["route_id"], "a")
        self.assertIsNone(summarize([first | {"eligible": False}])["route_id"])


class PlannerTests(SimpleTestCase):
    def setUp(self):
        self.when = datetime(2026, 1, 14, 15, tzinfo=UTC)
        self.route = Route("1", "Example", [[0, 0], [.5, .1], [1, 0]], 31 * METERS_PER_MILE,
                           3600, [(25, 600)])

    def test_distance_time_and_uneven_mileage(self):
        checkpoints = self.route.checkpoints(25)
        self.assertEqual(checkpoints, [0, 25, 31])
        self.assertEqual(self.route.elapsed(25), 600)
        self.assertEqual(self.route.elapsed(31), 3600)
        middle = self.route.point(25)
        scored = score_route(self.route, checkpoints, self.when, 0,
                             lambda point, when: [48, 0, 0] if point == middle else [0, 0, 0])
        self.assertAlmostEqual(scored["severe_miles"], 15.5)
        self.assertEqual(scored["checkpoints"][1]["eta"], (self.when + timedelta(minutes=10)).isoformat())
        self.assertEqual(scored["segments"][0]["points"][-1], scored["segments"][1]["points"][0])
        self.assertEqual(hour_ceil(self.when), self.when)

    def test_missing_data_excludes_route(self):
        scored = score_route(self.route, [0, 31], self.when, 0,
                             lambda point, when: None if point == [0, 0] else [0, 0, 0])
        self.assertFalse(scored["eligible"])
        self.assertIsNone(scored["average"])
        self.assertEqual(scored["unknown_miles"], 15.5)

    def test_sample_tells_repeatable_story(self):
        routes, origin, destination = sample_routes()
        plan = build_plan(routes, origin, destination, self.when, 30_000, 25, True)
        baseline, later = plan["baseline"], plan["later"]
        self.assertEqual(baseline["recommendation"]["route_id"], "2")
        self.assertEqual(later["recommendation"]["route_id"], "1")
        self.assertGreater(baseline["routes"][0]["severe_miles"], later["routes"][0]["severe_miles"])
        self.assertTrue(any(p["weather"][0] == 47 for p in baseline["routes"][0]["checkpoints"]))
        self.assertEqual(len(plan["forecast"]["frames"]), 49)
        heavier = build_plan(routes, origin, destination, self.when, 30_001, 25, True)
        self.assertGreater(heavier["baseline"]["routes"][0]["no_travel_miles"], 0)


class ApiTests(SimpleTestCase):
    @override_settings(OPEN_METEO_API_KEY="")
    @patch("haulwindow.urls.live_routes", side_effect=lambda *args: sample_routes())
    def test_browser_weather_returns_to_signed_scoring_flow(self, routes):
        client = APIClient()
        departure = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        response = client.post("/api/plan/", {"mode": "live", "origin": "Denver", "destination": "Pueblo",
            "departure": departure.isoformat(), "browser_forecast": True}, format="json")
        self.assertEqual(response.status_code, 202)
        forecast = response.json()
        hourly = {"time": [departure.isoformat()], "wind_speed_10m": [10],
                  "rain": [0], "showers": [0], "snowfall": [0]}
        payload = {"token": forecast["token"], "series": [{"hourly": hourly}] * len(forecast["points"])}
        scored = client.post("/api/plan/forecast/", payload, format="json")
        self.assertEqual(scored.status_code, 200)
        self.assertEqual(scored.json()["baseline"]["routes"][0]["checkpoints"][0]["weather"], [10, 0, 0])
        payload["token"] += "tampered"
        self.assertEqual(client.post("/api/plan/forecast/", payload, format="json").status_code, 400)

    def test_sample_validation_and_success(self):
        client = APIClient()
        self.assertEqual(client.post("/api/plan/", {"spacing": 20}, format="json").status_code, 400)
        now = datetime.now(UTC).replace(tzinfo=None)
        self.assertEqual(client.post("/api/plan/", {"departure": now.isoformat()}, format="json").status_code, 400)
        response = client.post("/api/plan/", {}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["baseline"]["routes"]), 3)

    @override_settings(TOMTOM_API_KEY="")
    def test_live_needs_configured_credentials(self):
        response = APIClient().post("/api/plan/", {"mode": "live", "origin": "Denver",
            "destination": "Pueblo", "departure": (datetime.now(UTC) + timedelta(hours=1)).isoformat()}, format="json")
        self.assertEqual(response.status_code, 503)
        self.assertIn("TOMTOM_API_KEY", response.json()["detail"])

    @override_settings(TOMTOM_API_KEY="test-key")
    @patch("haulwindow.providers.get_json")
    @patch("haulwindow.providers.geocode")
    def test_tomtom_progress_and_alternative_deduplication(self, geocode, request):
        geocode.side_effect = lambda location: ("0,0", "Origin") if location == "A" else ("0,1", "Destination")
        route = {"summary": {"lengthInMeters": 100000, "travelTimeInSeconds": 3600},
                 "legs": [{"points": [{"latitude": 0, "longitude": 0}, {"latitude": 0, "longitude": 1}]}],
                 "progress": [{"distanceInMeters": 20000, "travelTimeInSeconds": 1000}]}
        request.return_value = {"routes": [route, route]}
        routes, origin, destination = live_routes("A", "B", datetime.now(UTC))
        self.assertEqual((len(routes), origin, destination), (1, "Origin", "Destination"))
        self.assertEqual(routes[0].elapsed(20000 / METERS_PER_MILE), 1000)
        self.assertEqual(request.call_args.args[1]["maxAlternatives"], 2)
        request.return_value = {"routes": [route | {
            "sections": [{"sectionType": "TRAVEL_MODE", "travelMode": "other"}],
        }]}
        with self.assertRaises(ProviderError):
            live_routes("A", "B", datetime.now(UTC))

    @patch("haulwindow.providers.get_json")
    def test_open_meteo_unit_conversion_and_null_readings(self, request):
        start = datetime(2026, 1, 14, 15, tzinfo=UTC)
        request.return_value = {"hourly": {
            "time": ["2026-01-14T15:00", "2026-01-14T16:00"], "wind_speed_10m": [35, 22],
            "rain": [20.4, 5], "showers": [5, None], "snowfall": [2.54, 0],
        }}
        point = (-104.9, 39.4)
        self.assertEqual(forecast_batch([point], start.date(), 1), {point: {start: [35, 1, 1]}})
