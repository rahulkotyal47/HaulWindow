# HaulWindow

HaulWindow compares truck routes using weather at each checkpoint’s estimated arrival time. It implements the Spotter React + Django assessment and adds a route-choice explanation, a two-hour departure comparison, and a repeatable Colorado demo.

## Run locally

Use Python 3.12 and Node.js 22. Copy `.env.example` to `.env` if you want to configure live providers. Sample mode runs without API keys.

From the project root:

```sh
python -m venv .venv
```

Activate the environment with `source .venv/bin/activate` on macOS/Linux or `.venv\Scripts\Activate.ps1` in PowerShell. Then run:

```sh
python -m pip install -r backend/requirements.txt
python backend/manage.py runserver 127.0.0.1:8000
```

In a second terminal:

```sh
cd frontend
npm ci
npm run dev
```

Open [localhost:5173](http://localhost:5173). To check the single-origin production bundle, run `npm run build` from `frontend` and open [localhost:8000](http://localhost:8000) while Django is running.

## Try the demo

The default Denver–Pueblo trip uses synthetic route geometry and weather. At 8:00 AM Mountain Time, the app recommends the Front Range Bypass despite its longer drive. Open **Compare +2 hours** to see the direct route improve, then select **+2 hours** to inspect its later checkpoint ETAs. Under **Checkpoint details**, use **30,000 lb** and **30,001 lb** to inspect the same 47 mph checkpoint as Severe and No Travel respectively.

The sample route and weather work without provider credentials. The OpenStreetMap basemap and web fonts require Internet access. The map retains its routes, checkpoints, weather, and sample city labels if those visual resources are unavailable.

## Live providers

Create a TomTom key in [My TomTom](https://developer.tomtom.com/user/me/apps) with access to Geocoding and Routing. Set `TOMTOM_API_KEY` in the ignored `.env` file for local development and restart Django. Use the hosting dashboard's secret environment variables for deployment. `/api/health/` reports whether live routing is configured.

- [TomTom Geocoding](https://docs.tomtom.com/geocoding-api/documentation/tomtom-maps/v1/geocode) and [TomTom Calculate Route](https://docs.tomtom.com/routing-api/documentation/tomtom-maps/v1/calculate-route) use `TOMTOM_API_KEY`. The app requests one primary truck route and up to two alternatives. A provider may return fewer alternatives. The app displays the actual count. The truck profile uses the commercial vehicle flag. Cargo weight is a scoring input. Gross vehicle weight, axle weight, vehicle dimensions, and hazardous cargo restrictions are outside the inputs.
- [Open-Meteo](https://open-meteo.com/en/docs) supplies hourly 10 m wind speed, rain, and snowfall in forecast batches. Set `OPEN_METEO_API_KEY` for a customer plan if needed. Check provider terms and applicable quotas before making the app publicly available.
- In keyless browser mode, HaulWindow requests public Open-Meteo forecasts directly from the browser, avoiding reliance on shared cloud egress for free-tier requests. Django signs the trip, supplies the forecast locations and date window, and computes the scores when the readings return. Programmatic API clients can still use the server forecast flow. A configured Open-Meteo customer key always stays server-side.
- [Leaflet](https://leafletjs.com/reference.html) handles interactive route geometry. The default basemap uses standard OpenStreetMap tiles for interactive viewing under the [tile usage policy](https://operations.osmfoundation.org/policies/tiles/). To change tile hosts, set `VITE_MAP_TILE_URL` and the required `VITE_MAP_ATTRIBUTION` in the frontend build environment.

For an India live check, try **Bengaluru, Karnataka, India → Mysuru, Karnataka, India** with a future departure and 25 mi spacing. Verify the returned endpoints, checkpoint forecasts, and route count. Routes with sections TomTom explicitly marks outside the truck profile are filtered out. TomTom's physical vehicle restriction data varies by region, so a route result only establishes coverage for the tested trip and the supplied profile.

## Scoring and time semantics

- Django is authoritative for scoring. The route provider supplies geometry, distance, total travel time, and available route-progress time anchors. The planner samples the geometry at 10, 25, or 50 mile intervals plus endpoints. It interpolates elapsed time between anchors, using distance proportional timing when there are only endpoints.
- Wind classification uses continuous intervals. Rain and snow enter the higher band at shared cutoffs. Exactly 1.00 in/hr rain and 3.0 in/hr snow stay Severe. The strongest weather condition or wind/load escalation determines checkpoint risk.
- Wind uses the forecast at the beginning of the ETA’s hour. Open-Meteo rain, showers, and snowfall are previous-hour totals, so the interval ending at the next hour is used for an ETA between hours. At an exact hour, use the interval ending at that hour. Rain and showers are added, and the total mm of rain and cm of snow are converted to inches and used as hourly rates.
- The distance midpoint splits each checkpoint interval into two halves. Each half takes the risk of the nearest checkpoint. Severe miles and High miles are separate totals. Average risk weights the 0–4 levels by distance.
- No Travel exposure or missing data excludes a route from the recommendation. Eligible routes are sorted by Severe miles, then High miles, then average risk, then travel time. Calculations retain their precision until display.
- The corridor layer displays a selected weather variable using local heat footprints for spatial forecast samples along the routes. It shows 49 hourly frames from +0 to +48. The first requested frame starts at the trip departure hour, and absent samples remain transparent. The scrubber only changes the map overlay. The two departure scenarios use their own checkpoint ETAs and share one forecast dataset, route geometry, and assumed drive duration.
- Live departures use the browser time zone and are converted to UTC. Provider responses are limited to the current UTC date through six days ahead. Any requested portions beyond that window appear as missing data.

## Verify

```sh
python backend/manage.py test haulwindow
cd frontend
npm ci
npm run build
```

## Deploy

### Render

The included [Render Blueprint](https://render.com/docs/blueprint-spec) defines a Free Docker web service with a generated Django secret and a health check. In the Render dashboard, select **New → Blueprint**, connect this GitHub repository, and enter the TomTom key when prompted. Render supplies the public hostname automatically. Free instances can take about a minute to start after idling. Confirm both Sample and Live modes at the public URL before sharing it with reviewers.

### Other Docker hosts

Build the included Dockerfile on a Docker-capable host. Set `DJANGO_DEBUG=0`, a unique `DJANGO_SECRET_KEY`, and `DJANGO_ALLOWED_HOSTS` to the deployed hostname (comma separated for multiple hosts). Configure live provider keys on the server. The container defaults to port 8000 and honors `PORT`. Serve the deployment over HTTPS and check `/api/health/` and the sample trip. Route planning is stateless and needs no database provisioning.

```sh
docker build -t haulwindow .
docker run --rm -p 8000:8000 --env-file .env haulwindow
```

Use `DJANGO_DEBUG=0` and set `DJANGO_SECRET_KEY` in the Docker environment for a production-style run. The [Loom outline](LOOM.md) gives a six-minute walkthrough and a submission checklist.
