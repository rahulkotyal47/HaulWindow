from dataclasses import asdict
from datetime import UTC, datetime

from django.conf import settings
from django.core import signing
from django.http import FileResponse, HttpResponse
from django.urls import path
from rest_framework import serializers, status
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response

from .geometry import Route
from .planner import build_plan, forecast_targets
from .providers import ProviderError, decode_forecasts, forecast_dates, live_routes, sample_routes

FORECAST_SALT = "haulwindow.live-forecast"


class ZonedDateTime(serializers.DateTimeField):
    def enforce_timezone(self, value):
        if value.utcoffset() is None:
            raise serializers.ValidationError("Include a UTC offset in the departure time.")
        return value.astimezone(UTC)


class TripRequest(serializers.Serializer):
    mode = serializers.ChoiceField(("sample", "live"), default="sample")
    origin = serializers.CharField(max_length=160, required=False)
    destination = serializers.CharField(max_length=160, required=False)
    departure = ZonedDateTime(required=False)
    load = serializers.IntegerField(min_value=0, max_value=1_000_000, default=30_000)
    spacing = serializers.ChoiceField((10, 25, 50), default=25)
    browser_forecast = serializers.BooleanField(default=False)

    def validate(self, data):
        if data["mode"] == "live":
            missing = [name for name in ("origin", "destination", "departure") if name not in data]
            if missing:
                raise serializers.ValidationError({name: "Required for live routing." for name in missing})
            seconds = (data["departure"] - datetime.now(UTC)).total_seconds()
            if seconds < -60 or seconds > 6 * 86400:
                raise serializers.ValidationError({"departure": "Choose a departure between now and six days ahead."})
        return data


@api_view(["GET"])
@throttle_classes([])
def health(request):
    return Response({"status": "ok", "live_available": bool(settings.TOMTOM_API_KEY)})


@api_view(["POST"])
def plan(request):
    serializer = TripRequest(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    sample = data["mode"] == "sample"
    try:
        if sample:
            routes, origin, destination = sample_routes()
            departure = datetime(2026, 1, 14, 15, tzinfo=UTC)
        else:
            departure = max(data["departure"], datetime.now(UTC))
            routes, origin, destination = live_routes(data["origin"], data["destination"], departure)
            if data["browser_forecast"] and not settings.OPEN_METEO_API_KEY:
                times, _, _, points, end = forecast_targets(routes, departure, data["spacing"])
                start, finish = forecast_dates(times[0], end)
                trip = {"routes": [asdict(route) for route in routes], "origin": origin,
                        "destination": destination, "departure": departure.isoformat(),
                        "load": data["load"], "spacing": data["spacing"]}
                return Response({"token": signing.dumps(trip, salt=FORECAST_SALT, compress=True),
                                 "points": points, "start": start, "end": finish}, status=202)
        return Response(build_plan(routes, origin, destination, departure, data["load"], data["spacing"], sample))
    except ProviderError as error:
        return Response({"detail": str(error)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


@api_view(["POST"])
def score_forecast(request):
    try:
        trip = signing.loads(request.data.get("token", ""), salt=FORECAST_SALT, max_age=300)
    except (signing.BadSignature, TypeError, AttributeError):
        return Response({"detail": "This trip forecast session expired or is invalid. Calculate the trip again."}, status=400)
    routes = [Route(**route) for route in trip["routes"]]
    departure = datetime.fromisoformat(trip["departure"])
    _, _, _, points, _ = forecast_targets(routes, departure, trip["spacing"])
    series = request.data.get("series")
    if not isinstance(series, list) or len(series) != len(points):
        return Response({"detail": "The weather forecast did not cover every requested location."}, status=400)
    try:
        weather = decode_forecasts(points, series)
        return Response(build_plan(routes, trip["origin"], trip["destination"], departure,
                                   trip["load"], trip["spacing"], False, weather))
    except (TypeError, ValueError, AttributeError, OverflowError, ProviderError):
        return Response({"detail": "The weather provider returned an invalid forecast."}, status=400)


def index(request):
    file = settings.BASE_DIR.parent / "frontend" / "dist" / "index.html"
    if file.exists():
        return FileResponse(file.open("rb"), content_type="text/html")
    return HttpResponse("Start the Vite frontend or build it with npm run build.", status=503)


urlpatterns = [path("api/health/", health), path("api/plan/", plan),
                path("api/plan/forecast/", score_forecast), path("", index)]
