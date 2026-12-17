export type Point = [longitude: number, latitude: number];
export type Weather = [wind: number, rain: number, snow: number];
export type Risk = 0 | 1 | 2 | 3 | 4 | null;
export type Mode = 'sample' | 'live';
export type Metric = 0 | 1 | 2;

export const labels = ['Low', 'Moderate', 'High', 'Severe', 'No Travel'];
export const colors = ['#10866e', '#a98405', '#dc731c', '#cc442c', '#963862'];
export const riskLabel = (risk: Risk) => risk === null ? 'Unavailable' : labels[risk];
export const riskColor = (risk: Risk) => risk === null ? '#68747f' : colors[risk];
export const distance = (value: number) => new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 }).format(value);
export const duration = (value: number) => {
  const minutes = Math.round(value / 60);
  return minutes >= 60 ? `${Math.floor(minutes / 60)}h ${minutes % 60}m` : `${minutes}m`;
};
export const time = (iso: string, mode: Mode, date = false) => new Intl.DateTimeFormat('en-US', {
  timeZone: mode === 'sample' ? 'America/Denver' : undefined,
  ...(date ? { month: 'short', day: 'numeric' } : {}),
  hour: 'numeric', minute: '2-digit', timeZoneName: 'short',
}).format(new Date(iso));

export interface Checkpoint {
  point: Point;
  mile: number;
  eta: string;
  risk: Risk;
  weather: Weather | null;
  rule: string;
  wind_time: string;
  precip_time: string;
}
export interface Route {
  id: string;
  name: string;
  miles: number;
  duration: number;
  severe_miles: number;
  high_miles: number;
  no_travel_miles: number;
  unknown_miles: number;
  arrival: string;
  average: number | null;
  eligible: boolean;
  checkpoints: Checkpoint[];
  segments: { points: Point[]; risk: Risk; checkpoint: number }[];
}
export interface Scenario {
  departure: string;
  routes: Route[];
  recommendation: { route_id: string | null; reason: string; evidence?: { route_id: string; checkpoint: number } | null };
}
export interface Forecast {
  times: string[];
  points: Point[];
  frames: (Weather | null)[][];
}
export interface Plan {
  mode: Mode;
  origin: string;
  destination: string;
  warnings: string[];
  baseline: Scenario;
  later: Scenario;
  forecast: Forecast;
}
export interface TripRequest {
  mode: Mode;
  origin?: string;
  destination?: string;
  departure?: string;
  load: number;
  spacing: number;
}

export async function requestPlan(input: TripRequest, signal: AbortSignal): Promise<Plan> {
  const response = await fetch('/api/plan/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
    signal,
  });
  const data = await response.json();
  if (!response.ok) {
    const message = typeof data.detail === 'string' ? data.detail : Object.entries(data)
      .map(([field, detail]) => `${field.replaceAll('_', ' ')} · ${String(detail)}`).join(' ');
    throw new Error(message || 'Unable to calculate this trip.');
  }
  return data;
}
