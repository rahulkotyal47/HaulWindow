import { FormEvent, useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Activity, ArrowDownRight, ArrowRight, ArrowUpRight, CalendarClock, Check, ChevronRight,
  Clock3, CloudSun, Droplets, FlaskConical, Layers3, LocateFixed, MapPin, Navigation, Pause,
  Play, Route as RouteIcon, Snowflake, Truck, Wind } from 'lucide-react';
import TruckMap from './TruckMap';
import { Checkpoint, Metric, Mode, Plan, Route, TripRequest, colors, distance, duration, labels,
  requestPlan, riskColor, riskLabel, routeLetter, time } from './model';
import './styles.css';

const TIME_ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone.replaceAll('_', ' ');
const METRICS = [{ name: 'Wind', unit: 'mph', scale: '0 · 25 · 35 · 45 · 55+', icon: Wind },
  { name: 'Rain', unit: 'in/hr', scale: '0 · 0.10 · 0.25 · 0.50 · 1.00+', icon: Droplets },
  { name: 'Snow', unit: 'in/hr', scale: '0 · 0.5 · 1 · 2 · 3+', icon: Snowflake }] as const;
const SAMPLE: TripRequest = { mode: 'sample', load: 30000, spacing: 25 };
const INDIA = { ...SAMPLE, mode: 'live', origin: 'Bengaluru, Karnataka, India',
  destination: 'Mysuru, Karnataka, India' } as const;

function localDeparture() {
  const date = new Date(Date.now() + 30 * 60_000);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

function RiskLabel({ point }: { point: Checkpoint }) {
  return <span className="risk-label" style={{ color: riskColor(point.risk) }}>
    <i style={{ backgroundColor: riskColor(point.risk) }} />{riskLabel(point.risk)}
  </span>;
}

function App() {
  const [mode, setMode] = useState<Mode>('sample');
  const [load, setLoad] = useState('30000');
  const [spacing, setSpacing] = useState(25);
  const [origin, setOrigin] = useState('');
  const [destination, setDestination] = useState('');
  const [departure, setDeparture] = useState(localDeparture);
  const [plan, setPlan] = useState<Plan>();
  const [submittedLoad, setSubmittedLoad] = useState(SAMPLE.load);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState('');
  const [checkpoint, setCheckpoint] = useState(0);
  const [later, setLater] = useState(false);
  const [comparison, setComparison] = useState(false);
  const [frame, setFrame] = useState(0);
  const [metric, setMetric] = useState<Metric>(0);
  const [heat, setHeat] = useState(true);
  const [playing, setPlaying] = useState(false);
  const [tripExpanded, setTripExpanded] = useState(false);
  const active = useRef<AbortController | null>(null);

  async function calculate(input: TripRequest, focusWind = false) {
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setError('');
    try {
      const result = await requestPlan(input, controller.signal);
      if (controller.signal.aborted) return;
      const scenario = result.baseline;
      const target = focusWind ? scenario.routes[0] :
        scenario.routes.find(route => route.id === scenario.recommendation.route_id) ?? scenario.routes[0];
      const windIndex = target.checkpoints.findIndex(point => point.weather?.[0] === 47);
      setPlan(result);
      setSubmittedLoad(input.load);
      setSelected(target.id);
      setCheckpoint(focusWind ? Math.max(0, windIndex) : 0);
      setFrame(0);
      setPlaying(false);
      setLater(false);
      setComparison(false);
    } catch (reason) {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : 'Unable to calculate this trip.');
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  useEffect(() => {
    void calculate(SAMPLE);
    return () => active.current?.abort();
  }, []);

  useEffect(() => {
    if (!playing) return;
    const timer = window.setInterval(() => setFrame(current => (current + 1) % 49), 210);
    return () => window.clearInterval(timer);
  }, [playing]);

  function submit(event: FormEvent) {
    event.preventDefault();
    const when = mode === 'live' ? new Date(departure) : null;
    if (when && Number.isNaN(when.valueOf())) {
      setError('Choose a valid departure time.');
      return;
    }
    const inputs = { mode, load: Number(load), spacing };
    void calculate(when ? { ...inputs, origin, destination, departure: when.toISOString() } : inputs);
  }

  function tryIndia() {
    const when = localDeparture();
    setMode(INDIA.mode);
    setOrigin(INDIA.origin);
    setDestination(INDIA.destination);
    setDeparture(when);
    setLoad(String(INDIA.load));
    setSpacing(INDIA.spacing);
    void calculate({ ...INDIA, departure: new Date(when).toISOString() });
  }

  function select(route: string, index: number) {
    setSelected(route);
    setCheckpoint(index);
  }

  function changeScenario(next: boolean) {
    if (!plan) return;
    const scenario = next ? plan.later : plan.baseline;
    setLater(next);
    select(scenario.recommendation.route_id ?? scenario.routes[0].id, 0);
  }

  const scenario = plan && (later ? plan.later : plan.baseline);
  const chosen = scenario?.routes.find(route => route.id === selected) ?? scenario?.routes[0];
  const point = chosen?.checkpoints[checkpoint];
  const recommended = scenario?.routes.find(route => route.id === scenario.recommendation.route_id);
  const dataAvailable = plan?.forecast.frames[frame].some(Boolean);
  const MetricIcon = METRICS[metric].icon;

  return <>
    <header className="topbar">
      <div className="brand"><span className="brand-icon"><RouteIcon size={22} /></span>Haul<span>Window</span></div>
      <div className="top-label"><CloudSun size={17} /> Weather-aware truck routing</div>
      <button className="sample-link" onClick={() => {
        setMode('sample'); setLoad('30000'); setSpacing(25); void calculate(SAMPLE);
      }}><FlaskConical size={15} /> Load sample trip</button>
    </header>
    <main>
      <div className="title-row">
        <div><h1>Trip planner</h1><p>Compare routes against the weather you’ll meet along the way.</p></div>
        <div className="title-actions">
          {plan && <div className="mode-label"><i />{plan.mode === 'sample' ? 'Sample forecast' : 'Live forecast'}</div>}
          <button className="secondary india-shortcut" disabled={busy} onClick={tryIndia}>
            <MapPin size={15} /> Try Bengaluru → Mysuru
          </button>
        </div>
      </div>
      <div className="workspace">
        <aside className="sidebar">
          <form className="card trip-form" onSubmit={submit} data-expanded={tripExpanded}>
            <button type="button" className="trip-edit" aria-expanded={tripExpanded} aria-controls="trip-fields"
              onClick={() => setTripExpanded(!tripExpanded)}><Navigation size={16} /> {tripExpanded ? 'Hide trip inputs' : 'Edit trip'} <ChevronRight size={16} /></button>
            <div id="trip-fields" className="trip-fields">
              <div className="section-heading"><h2><Navigation size={17} /> Plan your trip</h2>
                <div className="switch" aria-label="Trip input mode">
                  <button type="button" aria-pressed={mode === 'sample'} onClick={() => setMode('sample')}>Sample</button>
                  <button type="button" aria-pressed={mode === 'live'} onClick={() => setMode('live')}>Live</button>
                </div>
              </div>
              <label>Origin<span className="input-wrap"><LocateFixed size={16} /><input value={mode === 'sample' ? 'Denver, CO' : origin} readOnly={mode === 'sample'} required maxLength={160} placeholder="City or full address" onChange={event => setOrigin(event.target.value)} /></span></label>
              <label>Destination<span className="input-wrap"><MapPin size={16} /><input value={mode === 'sample' ? 'Pueblo, CO' : destination} readOnly={mode === 'sample'} required maxLength={160} placeholder="City or full address" onChange={event => setDestination(event.target.value)} /></span></label>
              <div className="form-grid">
                <label className="departure">Departure
                  {mode === 'sample' ? <span className="input-wrap static-input"><CalendarClock size={15} /> Jan 14, 8:00 AM MST</span> :
                    <><input type="datetime-local" required value={departure} onChange={event => setDeparture(event.target.value)} /><small>{TIME_ZONE}</small></>}
                </label>
                <label>Load weight<span className="input-wrap"><input aria-label="Load weight in pounds" type="number" min="0" max="1000000" step="1" required value={load} onChange={event => setLoad(event.target.value)} /><span className="suffix">lb</span></span></label>
              </div>
              <div className="spacing"><span>Checkpoint spacing</span><div className="switch" aria-label="Checkpoint spacing">
                {[10, 25, 50].map(miles => <button key={miles} type="button" aria-pressed={miles === spacing} onClick={() => setSpacing(miles)}>{miles} mi</button>)}
              </div></div>
              <button className="primary" disabled={busy}><span>{busy ? 'Calculating routes…' : 'Calculate routes'}</span><ArrowRight size={17} /></button>
            </div>
            {error && <p className="error" role="alert">{error}</p>}
            <span className="trip-loading" role="status">{busy ? 'Calculating routes…' : null}</span>
          </form>

          {scenario && <section className="card route-panel">
            <div className="section-heading"><h2><RouteIcon size={18} /> Route options</h2><span className="count">{scenario.routes.length}</span></div>
            {plan?.warnings.map(warning => <p className="warning" key={warning}>{warning}</p>)}
            <div className="route-list">{scenario.routes.map((route, index) => <RouteCard key={route.id} route={route}
              index={index} mode={plan!.mode} recommended={recommended?.id === route.id} selected={selected === route.id}
              onSelect={() => select(route.id, 0)} />)}</div>
          </section>}
        </aside>

        <div className="results">
          {plan && scenario && chosen && point ? <>
            <section className="card map-card">
              <div className="map-visuals">
                <div className="map-header">
                  <div><h2>{plan.origin} <ArrowRight size={15} /> {plan.destination}</h2>
                    <p>{time(scenario.departure, plan.mode, true)} departure · {submittedLoad.toLocaleString('en-US')} lb load</p></div>
                  <button className="secondary layer-toggle" aria-label="Weather layer" aria-pressed={heat}
                    onClick={() => setHeat(!heat)}><Layers3 size={16} /> <span>Weather layer</span></button>
                </div>
                <div className={`recommendation ${recommended ? '' : 'no-route'}`} aria-live="polite">
                  <div className="rec-icon">{recommended ? <Check size={19} /> : <Activity size={19} />}</div>
                  <div className="rec-copy"><h2>{recommended ? `Recommended · ${recommended.name}` : 'No recommendation'}</h2>
                    {scenario.recommendation.evidence ? <button className="evidence" onClick={() => {
                      const evidence = scenario.recommendation.evidence!;
                      select(evidence.route_id, evidence.checkpoint);
                    }}>{scenario.recommendation.reason} <ArrowUpRight size={12} /></button> : <p>{scenario.recommendation.reason}</p>}
                  </div>
                  <button className="secondary compare-toggle" aria-expanded={comparison} aria-controls="departure-comparison" onClick={() => {
                    if (comparison) changeScenario(false);
                    setComparison(!comparison);
                  }}><Clock3 size={16} /> {comparison ? 'Close comparison' : 'Compare +2 hours'}</button>
                </div>
                {comparison && <section id="departure-comparison" className="card comparison">
                  <div className="section-heading"><h2><Clock3 size={17} /> Departure comparison</h2>
                    <div className="switch" aria-label="View scenario"><button aria-pressed={!later} onClick={() => changeScenario(false)}>Original</button><button aria-pressed={later} onClick={() => changeScenario(true)}>+2 hours</button></div>
                  </div>
                  <p>Same routes and travel durations. Forecast risk is recalculated for the new checkpoint ETAs.</p>
                  <div className="comparison-table"><table>
                    <thead><tr><th>Route</th><th>Severe miles</th><th>Eligibility</th><th>Arrival with delay</th></tr></thead>
                    <tbody>{plan.baseline.routes.map((before, index) => {
                      const after = plan.later.routes[index];
                      return <tr key={before.id}><th>{after.name}{after.id === plan.later.recommendation.route_id && <small> Recommended after delay</small>}</th>
                        <td>{distance(before.severe_miles)} → {distance(after.severe_miles)}</td>
                        <td>{before.eligible === after.eligible ? (after.eligible ? 'Eligible' : 'Excluded') : (after.eligible ? 'Becomes eligible' : 'Becomes excluded')}</td>
                        <td>{time(after.arrival, plan.mode, true)}</td></tr>;
                    })}</tbody>
                  </table></div>
                </section>}
                <div className="map-area">
                  <TruckMap routes={scenario.routes} selected={chosen.id} checkpoint={checkpoint} forecast={plan.forecast}
                    frame={frame} metric={metric} heat={heat} sample={plan.mode === 'sample'} onSelect={select} />
                  <div className="map-legend" aria-label="Route risk legend">{labels.map((label, index) =>
                    <span key={label}><i style={{ backgroundColor: colors[index] }} />{label}</span>)}</div>
                </div>
              </div>
              <div className="timeline">
                <div className="timeline-top">
                  <div><h3><MetricIcon size={16} /> Corridor forecast</h3><p>{dataAvailable ? time(plan.forecast.times[frame], plan.mode, true) : 'Forecast unavailable for this frame'}</p></div>
                  <div className="switch" aria-label="Forecast variable">{METRICS.map(({ name }, index) =>
                    <button key={name} aria-pressed={metric === index} onClick={() => { setMetric(index as Metric); setHeat(true); }}>{name}</button>)}</div>
                </div>
                <div className="slider-row">
                  <button className="icon-button" aria-label={playing ? 'Pause forecast' : 'Play forecast'} onClick={() => { setPlaying(!playing); if (!playing) setHeat(true); }}>{playing ? <Pause size={15} /> : <Play size={15} />}</button>
                  <div className="slider-track"><input type="range" min="0" max="48" value={frame} aria-label="Forecast hour"
                    aria-valuetext={`+${frame} hours · ${time(plan.forecast.times[frame], plan.mode, true)}`}
                    onChange={event => { setFrame(Number(event.target.value)); setPlaying(false); setHeat(true); }} />
                    <div className="ticks"><span>0 hr</span><span>12 hr</span><span>24 hr</span><span>36 hr</span><span>48 hr</span></div>
                  </div>
                  <span className="hour">+{frame}h</span>
                </div>
                <div className="timeline-foot"><span>Route risk follows checkpoint ETA</span><span className="heat-scale"><i />{METRICS[metric].scale} {METRICS[metric].unit}</span></div>
              </div>
            </section>

            <section className="card checkpoint">
              <div className="section-heading"><h2><MapPin size={17} /> Checkpoint details</h2><RiskLabel point={point} /></div>
              <p className="mobile-route-summary">
                Route {routeLetter(scenario.routes.indexOf(chosen))} · Destination ETA {time(chosen.arrival, plan.mode, true)}
                {chosen.eligible && ` · Avg risk ${chosen.average!.toFixed(2)} / 4`}
              </p>
              <div className="checkpoint-row">
                <div><label htmlFor="checkpoint">Route checkpoint</label>
                  <select id="checkpoint" value={checkpoint} onChange={event => setCheckpoint(Number(event.target.value))}>
                    {chosen.checkpoints.map((item, index) => <option key={item.mile} value={index}>Mile {distance(item.mile)} · {riskLabel(item.risk)}</option>)}
                  </select>
                </div>
                <div><span>Estimated arrival</span><strong>{time(point.eta, plan.mode, true)}</strong></div>
                {METRICS.map(({ name, unit, icon: Icon }, index) => <div key={name}><span><Icon size={13} /> {name}</span><strong>{point.weather ? `${distanceWeather(point.weather[index], index)} ${unit}` : '—'}</strong></div>)}
              </div>
              <p className="rule"><strong>Deciding rule</strong> {point.rule}</p>
              {point.weather && <p className="checkpoint-times">Wind forecast {time(point.wind_time, plan.mode)} · Precipitation hour ending {time(point.precip_time, plan.mode)}</p>}
              {plan.mode === 'sample' && <div className="demo-controls"><span><FlaskConical size={15} /> Try the 47 mph load boundary</span>
                {[30000, 30001].map(value => <button key={value} className="secondary" disabled={busy} onClick={() => {
                  setMode('sample'); setLoad(String(value)); setSpacing(25); void calculate({ ...SAMPLE, load: value }, true);
                }}>{value.toLocaleString('en-US')} lb <ArrowUpRight size={14} /></button>)}
              </div>}
            </section>
          </> : <section className="card empty"><Truck size={34} /><h2>{busy ? 'Preparing the sample trip' : 'Plan a trip to see route options'}</h2>
            <p>Route comparisons and the corridor forecast appear here.</p></section>}
        </div>
      </div>
    </main>
    <footer><span>HaulWindow</span><span>Weather estimates for trip planning · Check official road restrictions before travel</span></footer>
  </>;
}

function distanceWeather(value: number, index: number) {
  return index === 0 ? value.toFixed(1) : value.toFixed(2);
}

function RouteCard({ route, index, mode, recommended, selected, onSelect }: {
  route: Route; index: number; mode: Mode; recommended: boolean; selected: boolean; onSelect: () => void;
}) {
  return <button type="button" className="route-card" aria-pressed={selected} onClick={onSelect}>
    <div className="route-name"><span className="route-index">{routeLetter(index)}</span><strong>{route.name}</strong><ChevronRight size={15} /></div>
    <div className="route-sub"><span><Clock3 size={13} /> {duration(route.duration)}</span><span>{distance(route.miles)} mi</span><span className="route-eta">ETA {time(route.arrival, mode)}</span></div>
    <div className="route-risks">
      <span><i style={{ background: colors[3] }} /><span>{distance(route.severe_miles)}<abbr title=" miles"> mi</abbr> Severe</span></span>
      <span><i style={{ background: colors[2] }} /><span>{distance(route.high_miles)}<abbr title=" miles"> mi</abbr> High</span></span>
    </div>
    <div className="route-status">
      {recommended && <span className="best"><Check size={13} /> Recommended</span>}
      {route.no_travel_miles > 0 && <span className="blocked">{distance(route.no_travel_miles)} mi No Travel</span>}
      {route.unknown_miles > 0 && <span className="blocked">{distance(route.unknown_miles)} mi missing forecast</span>}
      {!recommended && route.eligible && <span className="route-average"><ArrowDownRight size={13} /> Average risk {route.average!.toFixed(2)} / 4</span>}
    </div>
  </button>;
}

createRoot(document.getElementById('root')!).render(<App />);
