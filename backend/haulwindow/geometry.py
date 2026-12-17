from bisect import bisect_right
from dataclasses import dataclass
from itertools import accumulate, pairwise
from math import asin, cos, radians, sin, sqrt

METERS_PER_MILE = 1609.344


def distance(a, b):
    lon1, lat1 = map(radians, a)
    lon2, lat2 = map(radians, b)
    q = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 6371008.8 * 2 * asin(sqrt(min(1, q)))


@dataclass
class Route:
    id: str
    name: str
    points: list
    meters: float
    seconds: float
    progress: list

    def __post_init__(self):
        lengths = list(accumulate((distance(a, b) for a, b in pairwise(self.points)), initial=0))
        if not lengths[-1] or self.meters <= 0 or self.seconds <= 0:
            raise ValueError("Route has no usable geometry or travel time.")
        self.positions = [length / lengths[-1] * self.miles for length in lengths]
        # Provider guidance offsets and the normalized geometry share the same mileage scale.
        timeline = {0: 0, self.miles: self.seconds}
        timeline.update({mile: time for mile, time in self.progress
                         if 0 < mile < self.miles and 0 <= time <= self.seconds})
        self.time_miles = sorted(timeline)
        self.times = [timeline[mile] for mile in self.time_miles]

    @property
    def miles(self):
        return self.meters / METERS_PER_MILE

    def point(self, mile):
        if mile >= self.miles:
            return self.points[-1]
        i = bisect_right(self.positions, mile) - 1
        ratio = (mile - self.positions[i]) / (self.positions[i + 1] - self.positions[i])
        return [a + (b - a) * ratio for a, b in zip(self.points[i], self.points[i + 1])]

    def elapsed(self, mile):
        if mile >= self.miles:
            return self.seconds
        i = bisect_right(self.time_miles, mile) - 1
        ratio = (mile - self.time_miles[i]) / (self.time_miles[i + 1] - self.time_miles[i])
        return self.times[i] + ratio * (self.times[i + 1] - self.times[i])

    def slice(self, start, end):
        low = bisect_right(self.positions, start)
        high = bisect_right(self.positions, end)
        return [self.point(start), *self.points[low:high], self.point(end)]

    def checkpoints(self, spacing):
        miles = [0, *range(spacing, int(self.miles) + 1, spacing)]
        if self.miles - miles[-1] > 1e-9:
            miles.append(self.miles)
        return miles
