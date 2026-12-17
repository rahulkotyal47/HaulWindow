from datetime import UTC, datetime

from django.conf import settings
from django.http import FileResponse, HttpResponse
from django.urls import path
from rest_framework import serializers, status
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response

from .planner import build_plan
from .providers import ProviderError, live_routes, sample_routes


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
        return Response(build_plan(routes, origin, destination, departure, data["load"], data["spacing"], sample))
    except ProviderError as error:
        return Response({"detail": str(error)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


def index(request):
    file = settings.BASE_DIR.parent / "frontend" / "dist" / "index.html"
    if file.exists():
        return FileResponse(file.open("rb"), content_type="text/html")
    return HttpResponse("Start the Vite frontend or build it with npm run build.", status=503)


urlpatterns = [path("api/health/", health), path("api/plan/", plan), path("", index)]
