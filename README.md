# Deep-Space Physics & Orbital Telemetry Lab

**An interactive exploration of orbital mechanics, relativistic gravity,
multi-body dynamics, and Earth's magnetosphere.**

This full-stack space-physics lab combines a React and Three.js experience with
a FastAPI scientific-computing backend. Explore four simulations, adjust
parameters in real time, compare runs, and download the plotted data.

| Simulations | Frontend | Backend |
| --- | --- | --- |
| Satellite orbits · Kerr lensing · CR3BP · plasma | React · Three.js · Vite | FastAPI · NumPy · SciPy |

## Contents

- [Key features](#key-features)
- [Lab-wide engineering tools](#lab-wide-engineering-tools)
- [Tech stack and architecture](#tech-stack-and-architecture)
- [Local installation and run](#local-installation-and-run)
- [API reference](#api-reference)
- [Project structure](#project-structure)
- [Model scope and data notes](#model-scope-and-data-notes)

## Key features

### 1. Live Orbital Telemetry — SGP4

Select **Space Stations**, **Starlink**, **GPS**, or **Weather** satellites.
When the network is available, the backend fetches and parses current
CelesTrak Two-Line Element (TLE) catalogs and propagates orbital states using
SGP4. Explore scaled 3D Earth orbits alongside a synchronized 2D ground-track
map.

The telemetry panel reports each satellite's altitude, orbital speed,
inclination, latitude, and longitude. A **Conjunction / Closest Approach**
card shows the minimum sampled separation between the first two tracked
satellites over the propagation window.

For responsive rendering, the API returns up to eight satellites with 19
samples per orbit at five-minute intervals. Successful TLE sets are cached by
group for 10 minutes; computed responses are cached by group and satellite
limit for 15 minutes. CelesTrak requests use a 2.5-second timeout and do not
retry. If live TLE data is unavailable, clearly marked representative fallback
TLEs keep the simulation populated.

### 2. Rotating Kerr Black Hole Lensing

Adjust the dimensionless spin `a/M` from `0` to `0.99` and explore numerically
integrated equatorial Kerr null-geodesic paths. The model uses SciPy's
`solve_ivp` with the Kerr radial potential

$$
R(r)=[r^2+a^2-ab]^2-\Delta(b-a)^2,\qquad
\Delta=r^2-2Mr+a^2
$$

where `M = rₛ/2`, `a = (a/M)M`, and `b` is the ray impact parameter. The
simulation reports the spin-dependent event horizon, prograde and retrograde
photon-sphere radii, the prograde innermost stable circular orbit (ISCO), and
the percentages of rays captured or deflected.

The accretion disk illustrates **relativistic Doppler beaming** with a
blue-white approaching side and a deep-red receding side. A probe-radius
slider reports the gravitational time-dilation factor
`sqrt(1 - rₛ/r)` and the corresponding Earth seconds per local second. A
frozen ray set can be displayed as a dashed gray ghost comparison.

### 3. Circular Restricted Three-Body Problem — CR3BP

Explore the motion of a negligible-mass spacecraft under two orbiting
primaries in a co-rotating frame. SciPy's adaptive RK45 solver integrates the
trajectory. Choose Earth–Moon (`μ = 0.01215`), Sun–Jupiter (`μ = 0.00095`), or
Sun–Earth (`μ ≈ 3.00349 × 10⁻⁶`) mass ratios and switch between halo, Trojan,
chaotic-transfer, and JWST-inspired Sun–Earth L2 presets.

Four initial-state controls perturb position and velocity in 0.005 increments.
The view labels the primaries, marks Lagrange points **L1–L5**, animates the
spacecraft, and displays the Jacobi constant:

$$
C_J = 2\Omega - (\dot{x}^2+\dot{y}^2),\qquad
\Omega = \frac{1}{2}(x^2+y^2)+\frac{1-\mu}{r_1}+\frac{\mu}{r_2}
$$

Zero-velocity boundaries satisfy `2Ω = C_J`; motion is forbidden where
`2Ω < C_J`. The backend samples the effective potential on a 48 × 36 grid and
the frontend shades the forbidden regions behind the trajectory. Save a run as
a dashed gray ghost orbit before tuning another.

### 4. Space Plasma & Solar Wind Magnetosphere

The plasma page visualizes proton motion in a modeled three-dimensional
terrestrial dipole field. The energy-conserving Boris pusher advances particles
under the Lorentz force

$$
\mathbf{F}=q(\mathbf{v}\times\mathbf{B})
$$

Six analytic dipole field shells and five simultaneous particle paths show a
pitch-angle fan at **15°, 30°, 45°, 60°, and 75°**. Animated markers follow
each path. The simulation flags particles entering its simplified aurora loss
cone and highlights green-violet aurora ovals near Earth's magnetic poles.

**Load Live NOAA Solar Wind** reads the latest active measurement from NOAA
SWPC's one-minute solar-wind feed and converts the proton speed to kinetic
energy in keV. If the feed is unavailable or has no valid active measurement,
the API identifies the fallback and uses **450 km/s**. The particle fan can
also be frozen as a dashed gray ghost comparison.

## Lab-wide engineering tools

- **Download CSV Data** exports the currently loaded simulation samples:
  satellite orbit and ground-track coordinates plus telemetry, black-hole ray
  coordinates and capture status, CR3BP trajectory coordinates, or plasma
  particle coordinates with pitch-angle and loss-cone metadata.
- **Freeze Ghost Orbit** on the black-hole, CR3BP, and plasma pages preserves
  the current run as a dashed gray comparison while parameters change. Toggle
  it again to clear the comparison.
- **Loading indicators and API warnings** make active requests and backend
  connection failures visible in the UI.

## Tech stack and architecture

### Stack

| Layer | Technologies |
| --- | --- |
| UI and routing | React, React Router, Vite |
| 3D graphics | Three.js, React Three Fiber, Drei |
| API client | Axios |
| API and validation | FastAPI, Uvicorn |
| Numerical computing | NumPy, SciPy (`solve_ivp`, `brentq`) |
| Orbital propagation | `sgp4` |
| Astronomy dependency | Astropy |
| External data | CelesTrak TLE catalog, NOAA SWPC solar-wind feed |

Astropy is included in the pinned backend requirements. Satellite coordinates
currently use SGP4 TEME output and an explicit Earth-fixed/WGS84 conversion in
`backend/main.py`.

### Request flow

```text
Browser: React + Vite (localhost:5173)
  ├─ 3D and SVG simulation views
  └─ Axios requests to FastAPI (`VITE_API_URL`)
       ├─ SGP4 propagation       ← CelesTrak TLEs
       ├─ Kerr geodesics         ← SciPy integration
       ├─ CR3BP trajectories     ← SciPy integration
       ├─ Dipole particle motion ← NumPy / Boris pusher
       └─ Solar-wind energy      ← NOAA SWPC
```

The frontend reads its API base URL from `VITE_API_URL`, defaulting to
`http://localhost:8000/api` for local development. Set `VITE_API_URL` to the
deployed backend URL on Vercel. FastAPI allows the local Vite origin and the
deployed Vercel frontend origins through CORS.

## Local installation and run

### Prerequisites

- Python 3.11 or newer, with `pip`
- Node.js `^20.19.0` or `>=22.12.0` (Vite 8 requirement)
- npm
- Network access for live CelesTrak and NOAA SWPC data; simulations remain
  available with documented fallbacks when those feeds cannot be reached

### 1. Set up and start FastAPI

From the project root, open a terminal and create a virtual environment:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Keep this terminal open. The interactive API documentation is at
[`http://localhost:8000/docs`](http://localhost:8000/docs).

On Windows PowerShell, activate the environment with:

```powershell
.\.venv\Scripts\Activate.ps1
```

### 2. Set up and start the frontend

Open a second terminal from the project root:

```bash
cd frontend
npm ci
```

For local development, the default API URL points to FastAPI on port `8000`.
To use a different backend, set `VITE_API_URL` first; the deployed URL is in
`frontend/.env.example`. Then run:

```bash
npm run dev -- --host localhost
```

Keep this terminal open and open
[`http://localhost:5173`](http://localhost:5173) in your browser.

### 3. Verify the setup

Check that FastAPI is serving its docs at
[`http://localhost:8000/docs`](http://localhost:8000/docs), then run the
frontend checks in `frontend/`:

```bash
npm run lint
npm run build
```

If the UI reports that FastAPI is unreachable, confirm both servers are
running, FastAPI is on port `8000`, and Vite is on port `5173`. If Vite uses a
different port, update the allowed CORS origin in `backend/main.py`.

## Deploy to Vercel

Deploy the frontend and backend as separate Vercel projects:

1. Set the frontend project's **Root Directory** to `frontend`. Use
   `npm run build` and the `dist` output directory.
2. Set the backend project's **Root Directory** to `backend`. Vercel detects
   the FastAPI app exported as `app` from `main.py`.
3. Add these environment variables in the matching Vercel projects:

   | Project | Variable | Value |
   | --- | --- | --- |
   | Frontend | `VITE_API_URL` | `https://<backend-domain>/api` |
   | Backend | `FRONTEND_ORIGINS` | `https://<frontend-domain>` |
   | Backend | `DATABASE_URL` | Connection URL for a managed PostgreSQL database |

   `FRONTEND_ORIGINS` accepts a comma-separated list if production and preview
   frontend domains both need access. Keep the database URL in Vercel's
   environment settings; do not commit it to the repository.
4. Redeploy both projects after changing environment variables.

When Vercel Postgres is connected, the backend uses `POSTGRES_URL_NON_POOLING`
or `POSTGRES_URL` if `DATABASE_URL` is not set.
The backend root URL returns a small service status response. Verify the API
and database at `https://<backend-domain>/api/health`; it should return HTTP
200 with `"database": "connected"`. If no PostgreSQL URL is set, Vercel uses
SQLite at `/tmp/aether.db` as a writable demo fallback. That storage is
ephemeral; configure PostgreSQL for durable chat-history persistence. If a
route returns `FUNCTION_INVOCATION_FAILED`, inspect the backend project's
**Runtime Logs** for the startup or database exception. The backend accepts
provider URLs starting with `postgres://`. If schema initialization fails, the
API logs the SQLAlchemy traceback and stays up, while `/api/health` reports a
database error until the configured URL is reachable.

## API reference

| Endpoint | Parameters | Result |
| --- | --- | --- |
| `GET /api/satellites` | `group`: `stations`, `gps-ops`, `weather`, `starlink` (default `stations`); `limit`: 1–8 (default `8`) | SGP4 orbits, telemetry, ground tracks, and closest-approach data. Group input is trimmed and case-normalized. |
| `GET /api/blackhole` | `mass` (> 0, default `1`); `density` (10–80, default `22`); `spin` (`a/M`, 0–0.99, default `0`) | Kerr lensing rays, horizon, photon spheres, ISCO, capture and deflection statistics. |
| `GET /api/three-body` | `mu` (default `0.01215`); `preset`: `halo`, `trojan`, `chaotic`, `jwst`; optional `x0`, `y0`, `vx0`, `vy0` | Trajectory, Lagrange points, Jacobi constant, effective-potential grid, and forbidden-region mask. The `jwst` preset selects the Sun–Earth mass ratio. |
| `GET /api/plasma` | `energy_kev` (> 0 and ≤ 10, default `1`) | Five pitch-angle particle paths, loss-cone detections, and dipole field lines. |
| `GET /api/plasma/live-solar-wind` | None | Latest active NOAA SWPC wind speed, derived proton energy, observation time, and fallback status. |

## Project structure

```text
space-physics-lab/
├── backend/
│   ├── main.py              # FastAPI routes and physics calculations
│   └── requirements.txt     # Pinned Python dependencies
├── frontend/
│   ├── src/
│   │   ├── App.jsx          # Routed simulation pages and UI state
│   │   └── App.css          # Lab styling and responsive layout
│   ├── package.json
│   └── package-lock.json
└── README.md
```

## Model scope and data notes

- Satellite fallback TLEs are representative visualization data, **not
  operational or current catalog elements**. The API marks fallback responses
  with `using_fallback`.
- The satellite closest-approach result is the minimum separation among the
  sampled positions of the first two returned satellites; it is not a
  conjunction screening or collision-risk assessment.
- Kerr disk colors are a qualitative Doppler-beaming illustration. The probe
  time-dilation readout uses the Schwarzschild static-observer approximation
  `sqrt(1 - rₛ/r)`, even when the ray simulation has non-zero Kerr spin.
- The JWST preset uses a differential-corrected planar Sun–Earth L2 seed as an
  educational approximation, not an operational ephemeris.
- The plasma loss-cone test and field scales are simplified for visualization;
  they are not space-weather forecasts or mission-planning data.
- CelesTrak requests time out after 2.5 seconds and NOAA SWPC requests use an
  8-second timeout. The backend reports or marks fallbacks rather than
  presenting those values as live measurements.
