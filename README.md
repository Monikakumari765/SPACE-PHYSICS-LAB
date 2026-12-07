# AETHER — Deep-Space Physics & Orbital Telemetry Lab

![AETHER](frontend/src/assets/hero.png)

A full-stack interactive laboratory for exploring orbital mechanics,
relativistic gravity, the circular restricted three-body problem, and space
plasma physics.

**Live demo:** https://frontend-f4jj.vercel.app

## Features

- **Orbital telemetry** — View live or representative SGP4 satellite positions
  and ground tracks for space stations, GPS, weather, and Starlink groups.
- **Kerr black hole lensing** — Explore black-hole spin, photon spheres,
  captured rays, deflected rays, and accretion-disk Doppler effects.
- **Three-body dynamics** — Simulate Earth-Moon, Sun-Jupiter, and Sun-Earth
  systems with Lagrange points and effective-potential visualization.
- **Plasma and solar wind** — Track proton motion through a dipole magnetic
  field and load live NOAA solar-wind measurements.
- **Physics co-pilot** — Ask questions through a page-aware AI-style assistant
  with chat history and optional voice output.
- **Data tools** — Download CSV data, freeze comparison ghost runs, and
  monitor API and loading status.

## Tech Stack

### Frontend

- React 19
- Vite
- React Router
- Three.js
- React Three Fiber
- Drei
- Axios

### Backend

- Python
- FastAPI
- Uvicorn
- NumPy
- SciPy
- SGP4
- SQLAlchemy
- SQLite or PostgreSQL

### Data Sources

- CelesTrak for satellite TLE catalogs
- NOAA Space Weather Prediction Center for solar-wind data

## Screenshots

The interface includes dedicated views for satellite telemetry, Kerr
lensing, three-body motion, and plasma/magnetosphere simulation.

## Getting Started

### Prerequisites

- Python 3.11 or newer
- Node.js 20.19+ or 22.12+
- npm

### 1. Start the backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

FastAPI documentation:

```text
http://localhost:8000/docs
```

Windows activation:

```powershell
.\.venv\Scripts\Activate.ps1
```

### 2. Start the frontend

Open a second terminal:

```bash
cd frontend
npm ci
npm run dev -- --host localhost
```

Open:

```text
http://localhost:5173
```

By default, the frontend connects to:

```text
http://localhost:8000/api
```

## Environment Variables

### Frontend

Create `frontend/.env` to override the API URL:

```env
VITE_API_URL=http://localhost:8000/api
```

### Backend

The backend uses local SQLite by default.

For PostgreSQL or another server database, set:

```env
DATABASE_URL=postgresql://username:password@host/database
FRONTEND_ORIGINS=http://localhost:5173,https://your-frontend-domain.vercel.app
```

On Vercel, the backend also accepts:

- `POSTGRES_URL_NON_POOLING`
- `POSTGRES_URL`

Do not commit database passwords or API credentials.

## API Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/health` | Check API and database health |
| `GET` | `/api/satellites` | Get SGP4 satellite telemetry |
| `GET` | `/api/blackhole` | Calculate Kerr lensing samples |
| `GET` | `/api/three-body` | Calculate a CR3BP trajectory |
| `GET` | `/api/plasma` | Calculate plasma particle paths |
| `GET` | `/api/plasma/live-solar-wind` | Get the latest NOAA solar-wind value |
| `POST` | `/api/ai/ask` | Submit a physics co-pilot question |
| `GET` | `/api/ai/history` | Load recent chat history |
| `DELETE` | `/api/ai/history` | Clear chat history |

Interactive documentation is available at `/docs` when the backend is running.

## Project Structure

```text
space-physics-lab/
├── backend/
│   ├── main.py
│   ├── database.py
│   ├── models.py
│   └── requirements.txt
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── App.jsx
│   │   ├── App.css
│   │   └── assets/
│   ├── package.json
│   └── .env.example
├── .gitignore
└── README.md
```

## Available Scripts

### Frontend

```bash
npm run dev
npm run build
npm run lint
npm run preview
```

### Backend

```bash
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

## Deployment

Deploy the frontend and backend as separate projects.

1. Set the frontend root directory to `frontend`.
2. Set `VITE_API_URL` to `https://<backend-domain>/api`.
3. Set the backend root directory to `backend`.
4. Set `FRONTEND_ORIGINS` to the deployed frontend URL.
5. Configure `DATABASE_URL` or Vercel Postgres for persistent database storage.

The backend exports the FastAPI application as `app` from `backend/main.py`.

## Data and Model Notes

- Satellite fallback TLE data is representative and not operational data.
- Kerr lensing visualizations are educational and use numerically integrated
  ray trajectories.
- CR3BP presets and trajectories are approximate numerical models.
- Plasma field lines and loss-cone detection are simplified visualizations.
- Live CelesTrak and NOAA failures fall back to clearly identified sample data.

## Author

Created by [Monika Kumari](https://github.com/Monikakumari765).
