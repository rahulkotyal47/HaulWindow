import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { Forecast, Metric, Point, Route, riskColor, riskLabel, routeLetter } from './model';

const latLng = ([lon, lat]: Point): L.LatLngTuple => [lat, lon];
const ramp = ['31, 150, 141', '57, 165, 170', '234, 184, 77', '227, 136, 96', '188, 64, 124'];
const breakpoints = [[25, 35, 45, 55], [.10, .25, .5, 1], [.5, 1, 2, 3]];
const samplePlaces: [Point, string][] = [
  [[-104.99, 39.74], 'DENVER'], [[-104.82, 38.84], 'COLORADO SPRINGS'],
  [[-104.61, 38.27], 'PUEBLO'], [[-104.85, 39.38], 'Castle Rock'],
  [[-104.84, 39.09], 'Monument'], [[-104.54, 38.69], 'Fountain'],
  [[-105.07, 38.99], 'Woodland Park'], [[-104.30, 39.24], 'Kiowa'],
];

function routeBadges(map: L.Map, routes: Route[]) {
  const paths = routes.map(route => {
    const segments = route.segments.map(segment => {
      const points = segment.points.map(point => map.project(latLng(point)));
      return { points: L.LineUtil.simplify(points, 1), checkpoint: segment.checkpoint };
    });
    return { segments, line: segments.flatMap(segment => segment.points) };
  });
  const placed: L.Point[] = [];
  return paths.map(({ segments }, index) => {
    const otherLines = paths.filter((_, other) => other !== index).map(path => path.line);
    let best = { point: segments[0].points[0], checkpoint: 0, score: -Infinity };
    for (const segment of segments) {
      const points = segment.points;
      for (const fraction of [.25, .5, .75]) {
        const position = (points.length - 1) * fraction;
        const start = points[Math.floor(position)];
        const end = points[Math.ceil(position)];
        const point = start.add(end.subtract(start).multiplyBy(position % 1));
        let clearance = 45;
        for (const line of otherLines) {
          for (let i = 1; i < line.length; i++) {
            clearance = Math.min(clearance, L.LineUtil.pointToSegmentDistance(point, line[i - 1], line[i]));
          }
        }
        const labelSpacing = Math.min(36, ...placed.map(badge => point.distanceTo(badge)));
        const middle = (segment.checkpoint + fraction) / segments.length;
        const score = clearance + labelSpacing - Math.abs(middle - .5) * 10;
        if (score > best.score) best = { point, checkpoint: segment.checkpoint, score };
      }
    }
    placed.push(best.point);
    return { position: map.unproject(best.point), checkpoint: best.checkpoint };
  });
}

export default function TruckMap({ routes, selected, checkpoint, forecast, frame, metric, heat, sample, onSelect }: {
  routes: Route[];
  selected: string;
  checkpoint: number;
  forecast: Forecast;
  frame: number;
  metric: Metric;
  heat: boolean;
  sample: boolean;
  onSelect: (route: string, checkpoint: number) => void;
}) {
  const container = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const instance = useRef<L.Map | null>(null);
  const [basemapLoaded, setBasemapLoaded] = useState(false);
  const [forecastPane, setForecastPane] = useState<HTMLElement>();
  const latest = useRef(onSelect);
  latest.current = onSelect;

  useEffect(() => {
    if (!container.current) return;
    const map = L.map(container.current, { preferCanvas: true, zoomControl: false, scrollWheelZoom: false,
      zoomSnap: .25, minZoom: 2, maxZoom: 17 }).setView([39, -104.8], 7);
    instance.current = map;
    map.attributionControl.setPrefix(false);
    const pane = map.createPane('forecast');
    pane.style.zIndex = '350';
    pane.style.pointerEvents = 'none';
    setForecastPane(pane);
    L.tileLayer(import.meta.env.VITE_MAP_TILE_URL || 'https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: import.meta.env.VITE_MAP_ATTRIBUTION ||
        '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      className: 'basemap-tiles',
    }).once('tileload', () => setBasemapLoaded(true)).addTo(map);
    L.control.zoom({ position: 'topright' }).addTo(map);
    const observer = new ResizeObserver(() => map.invalidateSize({ pan: false }));
    observer.observe(container.current);
    return () => { observer.disconnect(); map.remove(); instance.current = null; };
  }, []);

  useEffect(() => {
    const map = instance.current;
    if (!map || !forecast.points.length) return;
    const bounds = L.latLngBounds(forecast.points.map(latLng));
    map.fitBounds(bounds, { padding: [57, 58], animate: false, maxZoom: 13 });
  }, [forecast.points]);

  useEffect(() => {
    const map = instance.current;
    if (!map || !sample || basemapLoaded) return;
    const group = L.layerGroup().addTo(map);
    for (const [point, name] of samplePlaces) {
      const icon = L.divIcon({ className: 'map-place', html: name, iconSize: [130, 16], iconAnchor: [-9, 8] });
      L.marker(latLng(point), { icon, interactive: false, keyboard: false }).addTo(group);
    }
    return () => { group.remove(); };
  }, [sample, basemapLoaded]);

  useEffect(() => {
    const map = instance.current;
    if (!map) return;
    const group = L.layerGroup().addTo(map);
    const ordered = [...routes.filter(route => route.id !== selected), ...routes.filter(route => route.id === selected)];
    for (const route of ordered) {
      const active = route.id === selected;
      for (const segment of route.segments) {
        const points = segment.points.map(latLng);
        const focused = active && segment.checkpoint === checkpoint;
        L.polyline(points, { color: '#fff', weight: focused ? 14 : active ? 12 : 6, opacity: .95,
          interactive: false }).addTo(group);
        if (active) {
          L.polyline(points, { color: '#203b34', weight: focused ? 10 : 8, opacity: .9,
            interactive: false }).addTo(group);
        }
        L.polyline(points, { color: riskColor(segment.risk), weight: focused ? 6 : active ? 5 : 3,
          opacity: active ? 1 : .69, dashArray: segment.risk === null ? '5 6' : undefined })
          .on('click', () => latest.current(route.id, segment.checkpoint)).addTo(group);
      }
      route.checkpoints.forEach((point, index) => {
        const focused = active && index === checkpoint;
        L.circleMarker(latLng(point.point), { radius: focused ? 8 : active ? 5 : 3, color: '#fff',
          fillColor: riskColor(point.risk), fillOpacity: 1, weight: focused ? 3 : 1.5 })
          .bindTooltip(`Mile ${point.mile.toFixed(1)} · ${riskLabel(point.risk)}`)
          .on('click', () => latest.current(route.id, index)).addTo(group);
      });
    }
    return () => { group.remove(); };
  }, [routes, selected, checkpoint]);

  useEffect(() => {
    const map = instance.current;
    if (!map) return;
    const group = L.layerGroup().addTo(map);
    const drawBadges = () => {
      group.clearLayers();
      routeBadges(map, routes).forEach(({ position, checkpoint }, index) => {
        const route = routes[index];
        const letter = routeLetter(index);
        const icon = L.divIcon({ className: `map-badge ${route.id === selected ? 'map-badge-active' : ''}`,
          html: letter, iconSize: [28, 28], iconAnchor: [14, 14] });
        L.marker(position, { icon, title: `Select route ${letter} · ${route.name}` })
          .on('click', () => latest.current(route.id, checkpoint)).addTo(group);
      });
    };
    drawBadges();
    map.on('zoomend', drawBadges);
    return () => { map.off('zoomend', drawBadges); group.remove(); };
  }, [routes, selected]);

  useEffect(() => {
    const map = instance.current;
    const layer = canvas.current;
    const ctx = layer?.getContext('2d');
    if (!map || !layer || !ctx) return;
    let animation: number;
    const draw = () => {
      const { x: width, y: height } = map.getSize();
      const origin = map.containerPointToLayerPoint([0, 0]);
      layer.style.transform = `translate3d(${origin.x}px, ${origin.y}px, 0)`;
      const ratio = Math.min(2, window.devicePixelRatio);
      const pixelWidth = Math.round(width * ratio), pixelHeight = Math.round(height * ratio);
      if (layer.width !== pixelWidth || layer.height !== pixelHeight) {
        layer.width = pixelWidth;
        layer.height = pixelHeight;
        layer.style.width = `${width}px`;
        layer.style.height = `${height}px`;
      }
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.clearRect(0, 0, width, height);
      if (!heat) return;
      const mid = map.getSize().divideBy(2);
      const metersPerPixel = map.distance(map.containerPointToLatLng(mid),
        map.containerPointToLatLng(mid.add([100, 0]))) / 100;
      const radius = Math.max(1, 16000 / metersPerPixel);
      const footprints = forecast.frames[frame];
      forecast.points.forEach((point, index) => {
        const value = footprints?.[index]?.[metric];
        if (value === undefined) return;
        const { x, y } = map.latLngToContainerPoint(latLng(point));
        if (x < -radius || y < -radius || x > width + radius || y > height + radius) return;
        const band = breakpoints[metric].filter(limit => value >= limit).length;
        const rgb = ramp[band];
        const gradient = ctx.createRadialGradient(x, y, 0, x, y, radius);
        gradient.addColorStop(0, `rgba(${rgb}, ${band ? .55 : .19})`);
        gradient.addColorStop(.55, `rgba(${rgb}, ${band ? .25 : .08})`);
        gradient.addColorStop(1, `rgba(${rgb}, 0)`);
        ctx.fillStyle = gradient;
        ctx.fillRect(x - radius, y - radius, radius * 2, radius * 2);
      });
    };
    const schedule = () => { cancelAnimationFrame(animation); animation = requestAnimationFrame(draw); };
    map.on('move zoom resize', schedule);
    schedule();
    return () => { cancelAnimationFrame(animation); map.off('move zoom resize', schedule); };
  }, [forecast, forecastPane, frame, metric, heat]);

  return <div className="map-shell">
    <div ref={container} className="map" role="region" aria-label="Truck routes and weather map" />
    {forecastPane && createPortal(<canvas ref={canvas} className="heat-canvas" aria-hidden="true" />, forecastPane)}
  </div>;
}
