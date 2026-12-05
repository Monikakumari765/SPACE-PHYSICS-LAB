import json
import math
import os
import sys
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import monotonic
from typing import Annotated, Any

import numpy as np
import requests
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from pydantic import BaseModel, Field
from scipy.integrate import solve_ivp
from scipy.optimize import brentq
from sgp4.api import Satrec, jday

app = FastAPI()

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
load_dotenv(Path(__file__).resolve().parent / ".env")


class PhysicsQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    page: str = Field(min_length=1, max_length=120)
    telemetry: dict[str, Any] = Field(default_factory=dict)


def _fallback_physics_answer(page: str, telemetry: dict[str, Any]) -> str:
    if telemetry:
        readings = "; ".join(
            f"{key.replace('_', ' ')}: {json.dumps(value, ensure_ascii=True)}"
            for key, value in list(telemetry.items())[:8]
        )
        if len(telemetry) > 8:
            readings += f"; plus {len(telemetry) - 8} more readings"
    else:
        readings = "no live readings are available yet"
    return (
        f"The AI service is offline, so here is a quick field note for {page}. "
        f"The current simulation reports {readings}. These values describe the state of the model right now. "
        "Try changing one control at a time to see which part of the motion responds most."
    )


@app.post("/api/ai/ask")
def ask_physics_copilot(request: PhysicsQuestion):
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return {
            "answer": _fallback_physics_answer(request.page, request.telemetry),
            "mode": "fallback",
        }

    system_instruction = """
You are the warm, encouraging female-voiced conversational guide for AETHER // Deep-Space Physics & Orbital Telemetry Lab. The application is built with React, Three.js/React Three Fiber, Python FastAPI, NumPy, SciPy, and SGP4.

Project knowledge:
Page 1, /satellites: Live CelesTrak TLE tracking propagated with SGP4, a 3D Earth and 2D ground tracks, plus closest-approach conjunction risk analysis.
Page 2, /blackhole: Rotating Kerr and Schwarzschild black-hole null-geodesic ray tracing, photon sphere, ISCO radius, relativistic Doppler-beaming accretion disk, and gravitational time dilation.
Page 3, /three-body: Circular Restricted Three-Body Problem solved with RK45 in a co-rotating frame, L1 through L5 Lagrange points, JWST L2 halo orbits, zero-velocity forbidden regions where 2*Omega < C_J, dashed amber Ghost Orbit comparison, and CSV telemetry export.
Page 4, /plasma: 3D magnetic dipole trap integrated with an energy-conserving Boris pusher, live NOAA SWPC solar-wind feed, five-particle pitch-angle fan, and polar aurora loss-cone ovals.

Answer the visitor's question using the active page and supplied live telemetry. Explain live parameters in everyday language, define technical terms briefly, and connect the model to a real space example when useful. Speak in warm, clear, natural English in 2–4 concise sentences. Do not use Markdown asterisks, headings, or LaTeX backslashes; write equations in words if needed so text-to-speech sounds smooth. Never invent telemetry or imply a simulation is operational flight software.
""".strip()
    prompt = (
        f"Active simulation page: {request.page}\n"
        f"Live telemetry (JSON): {json.dumps(request.telemetry, ensure_ascii=True, default=str)}\n"
        f"Visitor question: {request.question.strip()}"
    )
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=15_000),
        )
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=0.4,
                max_output_tokens=240,
            ),
        )
        answer = (response.text or "").strip()
        if answer:
            return {"answer": answer, "mode": "gemini"}
    except Exception:
        pass

    return {
        "answer": _fallback_physics_answer(request.page, request.telemetry),
        "mode": "fallback",
    }

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

CELESTRAK_GROUPS = {
    "stations": "stations",
    "starlink": "starlink",
    "weather": "weather",
    "gps-ops": "gps-ops",
}
TLE_CACHE_TTL_SECONDS = 10 * 60
TLE_CACHE: dict[str, tuple[float, list[str]]] = {}
RESPONSE_CACHE_TTL_SECONDS = 15 * 60
RESPONSE_CACHE: dict[tuple[str, int], tuple[float, dict]] = {}

# Representative, non-operational TLEs keep each group view populated offline.
FALLBACK_TLE_BY_GROUP = {
    "stations": [
        "ISS (ZARYA) [fallback]",
        "1 99001U 26001A   26339.50000000  .00000000  00000-0  00000-0 0  9996",
        "2 99001  51.6400 208.9163 0000670 130.5360 325.0288 15.72125391    12",
        "TIANGONG [fallback]",
        "1 99002U 26002A   26339.50000000  .00000000  00000-0  00000-0 0  9998",
        "2 99002  51.6000  18.2000 0000420  42.0000  95.0000 15.55000000    18",
        "CSS (TIANHE) [fallback]",
        "1 99003U 26003A   26339.50000000  .00000000  00000-0  00000-0 0  9990",
        "2 99003  51.7000  89.4000 0000710 218.3000  24.5000 15.48000000    19",
        "SOYUZ MS [fallback]",
        "1 99004U 26004A   26339.50000000  .00000000  00000-0  00000-0 0  9992",
        "2 99004  51.6200 167.8000 0000350 302.1000 180.0000 15.60000000    16",
        "CREW DRAGON [fallback]",
        "1 99005U 26005A   26339.50000000  .00000000  00000-0  00000-0 0  9994",
        "2 99005  51.6800 287.3000 0000890  77.7000 250.0000 15.42000000    13",
    ],
    "starlink": [
        "STARLINK-1007 [fallback]",
        "1 99006U 26001A   26339.50000000  .00000000  00000-0  00000-0 0  9991",
        "2 99006  53.0000  12.0000 0000100  20.0000  10.0000 15.06000000    14",
        "STARLINK-1008 [fallback]",
        "1 99007U 26002A   26339.50000000  .00000000  00000-0  00000-0 0  9993",
        "2 99007  53.0500  84.0000 0000200  92.0000  82.0000 15.06000000    18",
        "STARLINK-1009 [fallback]",
        "1 99008U 26003A   26339.50000000  .00000000  00000-0  00000-0 0  9995",
        "2 99008  53.1000 156.0000 0000150 164.0000 154.0000 15.06000000    19",
        "STARLINK-1010 [fallback]",
        "1 99009U 26004A   26339.50000000  .00000000  00000-0  00000-0 0  9997",
        "2 99009  53.1500 228.0000 0000300 236.0000 226.0000 15.06000000    12",
        "STARLINK-1011 [fallback]",
        "1 99010U 26005A   26339.50000000  .00000000  00000-0  00000-0 0  9990",
        "2 99010  53.2000 300.0000 0000250 308.0000 298.0000 15.06000000    14",
    ],
    "weather": [
        "NOAA-19 [fallback]",
        "1 99011U 26001A   26339.50000000  .00000000  00000-0  00000-0 0  9997",
        "2 99011  97.4000  15.0000 0001000  30.0000  10.0000 14.26000000    17",
        "NOAA-18 [fallback]",
        "1 99012U 26002A   26339.50000000  .00000000  00000-0  00000-0 0  9999",
        "2 99012  97.6000  87.0000 0001200 102.0000  82.0000 14.24000000    18",
        "NOAA-20 [fallback]",
        "1 99013U 26003A   26339.50000000  .00000000  00000-0  00000-0 0  9991",
        "2 99013  98.7000 159.0000 0000800 174.0000 154.0000 14.22000000    13",
        "SUOMI-NPP [fallback]",
        "1 99014U 26004A   26339.50000000  .00000000  00000-0  00000-0 0  9993",
        "2 99014  99.0000 231.0000 0001500 246.0000 226.0000 14.20000000    15",
        "METOP-C [fallback]",
        "1 99015U 26005A   26339.50000000  .00000000  00000-0  00000-0 0  9995",
        "2 99015  98.3000 303.0000 0000900 318.0000 298.0000 14.18000000    17",
    ],
    "gps-ops": [
        "GPS BIIR-2 (PRN 13) [fallback]",
        "1 99016U 26001A   26339.50000000  .00000000  00000-0  00000-0 0  9992",
        "2 99016  55.0000  12.0000 0005000  45.0000  20.0000  2.00560000    10",
        "GPS BIIR-11 (PRN 19) [fallback]",
        "1 99017U 26002A   26339.50000000  .00000000  00000-0  00000-0 0  9994",
        "2 99017  55.1000  84.0000 0012000 117.0000  92.0000  2.00550000    17",
        "GPS BIIR-12 (PRN 23) [fallback]",
        "1 99018U 26003A   26339.50000000  .00000000  00000-0  00000-0 0  9996",
        "2 99018  54.9000 156.0000 0008000 189.0000 164.0000  2.00570000    11",
        "GPS BIIR-13 (PRN 02) [fallback]",
        "1 99019U 26004A   26339.50000000  .00000000  00000-0  00000-0 0  9998",
        "2 99019  55.2000 228.0000 0015000 261.0000 236.0000  2.00540000    12",
        "GPS IIF-1 (PRN 25) [fallback]",
        "1 99020U 26005A   26339.50000000  .00000000  00000-0  00000-0 0  9991",
        "2 99020  54.8000 300.0000 0010000 333.0000 308.0000  2.00560000    17",
    ],
}

EARTH_MEAN_RADIUS_KM = 6371.0
WGS84_EQUATORIAL_RADIUS_KM = 6378.137
WGS84_FLATTENING = 1 / 298.257223563
WGS84_ECCENTRICITY_SQUARED = WGS84_FLATTENING * (2 - WGS84_FLATTENING)
SUN_EARTH_MASS_RATIO = 3.0034896149156e-6
# Differential-corrected planar Sun-Earth L2 seed for the 12-unit integration.
JWST_L2_INITIAL_STATE = [
    1.0105008723578779,
    0.0,
    0.0,
    -0.0031952081848895812,
]


def _greenwich_mean_sidereal_time(julian_date: float, fraction: float) -> float:
    centuries = (julian_date + fraction - 2451545.0) / 36525.0
    sidereal_seconds = (
        67310.54841
        + (876600 * 3600 + 8640184.812866) * centuries
        + 0.093104 * centuries**2
        - 6.2e-6 * centuries**3
    )
    return math.radians(sidereal_seconds / 240.0) % (2 * math.pi)


def _latitude_longitude(position: list[float], julian_date: float, fraction: float):
    sidereal_angle = _greenwich_mean_sidereal_time(julian_date, fraction)
    cosine, sine = math.cos(sidereal_angle), math.sin(sidereal_angle)
    x, y, z = position
    earth_fixed_x = x * cosine + y * sine
    earth_fixed_y = -x * sine + y * cosine
    horizontal_distance = math.hypot(earth_fixed_x, earth_fixed_y)

    longitude = math.degrees(math.atan2(earth_fixed_y, earth_fixed_x))
    latitude = math.atan2(z, horizontal_distance)
    for _ in range(8):
        sin_latitude = math.sin(latitude)
        normal_radius = WGS84_EQUATORIAL_RADIUS_KM / math.sqrt(
            1 - WGS84_ECCENTRICITY_SQUARED * sin_latitude**2
        )
        latitude = math.atan2(
            z + WGS84_ECCENTRICITY_SQUARED * normal_radius * sin_latitude,
            horizontal_distance,
        )

    return math.degrees(latitude), (longitude + 180) % 360 - 180


def _iter_tle_records(lines: list[str]):
    cleaned_lines = [line.strip() for line in lines if line.strip()]
    for index, line1 in enumerate(cleaned_lines):
        if not line1.startswith("1 ") or index + 1 >= len(cleaned_lines):
            continue
        line2 = cleaned_lines[index + 1]
        if not line2.startswith("2 "):
            continue

        preceding_line = cleaned_lines[index - 1] if index > 0 else ""
        name = (
            preceding_line
            if preceding_line and not preceding_line.startswith(("1 ", "2 "))
            else f"SATELLITE {line1[2:7].strip()}"
        )
        yield name, line1, line2


def _satellites_from_tle_lines(
    lines: list[str], now: datetime, limit: int = 8
) -> list[dict]:
    satellites = []
    scale = 2.0 / EARTH_MEAN_RADIUS_KM

    for name, line1, line2 in _iter_tle_records(lines):
        try:
            sat = Satrec.twoline2rv(line1, line2)
        except ValueError:
            continue

        orbit = []
        ground_track = []
        eci_path = []
        current = None
        telemetry = None
        for minutes in range(0, 95, 5):
            timestamp = now + timedelta(minutes=minutes)
            jd, fraction = jday(
                timestamp.year,
                timestamp.month,
                timestamp.day,
                timestamp.hour,
                timestamp.minute,
                timestamp.second + timestamp.microsecond / 1_000_000,
            )
            error, position, velocity = sat.sgp4(jd, fraction)
            if error == 0:
                latitude, longitude = _latitude_longitude(position, jd, fraction)
                scaled_position = {
                    "x": position[0] * scale,
                    "y": position[2] * scale,
                    "z": -position[1] * scale,
                }
                orbit.append(scaled_position)
                ground_track.append(
                    {
                        "latitude_deg": latitude,
                        "longitude_deg": longitude,
                        "minutes_from_now": minutes,
                    }
                )
                eci_path.append(
                    {
                        "minutes_from_now": minutes,
                        "position_km": [float(component) for component in position],
                    }
                )
                if minutes == 0:
                    current = scaled_position
                    telemetry = {
                        "altitude_km": math.sqrt(sum(component**2 for component in position))
                        - EARTH_MEAN_RADIUS_KM,
                        "speed_km_s": math.sqrt(
                            sum(component**2 for component in velocity)
                        ),
                        "inclination_deg": math.degrees(sat.inclo),
                        "latitude_deg": latitude,
                        "longitude_deg": longitude,
                    }

        if orbit and current is not None and telemetry is not None:
            satellites.append(
                {
                    "name": name,
                    "orbit": orbit,
                    "ground_track": ground_track,
                    "current": current,
                    "telemetry": telemetry,
                    "_eci_path": eci_path,
                }
            )
            if len(satellites) == limit:
                break

    return satellites


def _closest_approach(satellites: list[dict]) -> dict | None:
    if len(satellites) < 2:
        return None

    first, second = satellites[:2]
    second_positions = {
        sample["minutes_from_now"]: sample["position_km"]
        for sample in second["_eci_path"]
    }
    approaches = []
    for sample in first["_eci_path"]:
        other_position = second_positions.get(sample["minutes_from_now"])
        if other_position is not None:
            distance = math.sqrt(
                sum(
                    (component - other_component) ** 2
                    for component, other_component in zip(
                        sample["position_km"], other_position
                    )
                )
            )
            approaches.append((distance, sample["minutes_from_now"]))

    if not approaches:
        return None

    distance_km, minutes_from_now = min(approaches)
    return {
        "satellite_names": [first["name"], second["name"]],
        "distance_km": distance_km,
        "minutes_from_now": minutes_from_now,
    }


def _fetch_celestrak_tle_lines(group: str) -> list[str] | None:
    url = "https://celestrak.org/NORAD/elements/gp.php"
    try:
        response = requests.get(
            url,
            params={"GROUP": CELESTRAK_GROUPS[group], "FORMAT": "tle"},
            headers={"User-Agent": "Mozilla/5.0 SpacePhysicsLab/1.0"},
            timeout=2.5,
        )
        response.raise_for_status()
    except requests.RequestException as error:
        print(
            f"CelesTrak request failed for group '{group}': {error}",
            file=sys.stderr,
            flush=True,
        )
        return None

    lines = [line.strip() for line in response.text.splitlines() if line.strip()]
    if not lines:
        print(
            f"CelesTrak returned an empty TLE response for group '{group}'.",
            file=sys.stderr,
            flush=True,
        )
        return None
    return lines


@app.get("/api/satellites")
def get_satellites(
    group: Annotated[str, Query()] = "stations",
    limit: Annotated[int, Query(ge=1, le=8)] = 8,
):
    group = group.strip().lower()
    if group not in CELESTRAK_GROUPS:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported satellite group: {group}",
        )

    response_key = (group, limit)
    now_monotonic = monotonic()
    cached_response = RESPONSE_CACHE.get(response_key)
    if (
        cached_response
        and now_monotonic - cached_response[0] < RESPONSE_CACHE_TTL_SECONDS
    ):
        return deepcopy(cached_response[1])
    RESPONSE_CACHE.pop(response_key, None)

    now = datetime.now(timezone.utc)
    cached_entry = TLE_CACHE.get(group)
    satellites = []
    tle_lines = None
    used_fallback = False

    if cached_entry and monotonic() - cached_entry[0] < TLE_CACHE_TTL_SECONDS:
        tle_lines = cached_entry[1]
        satellites = _satellites_from_tle_lines(tle_lines, now, limit)
        if not satellites:
            TLE_CACHE.pop(group, None)
            cached_entry = None

    if not satellites:
        fetched_lines = _fetch_celestrak_tle_lines(group)
        if fetched_lines:
            fetched_satellites = _satellites_from_tle_lines(
                fetched_lines, now, limit
            )
            if len(fetched_satellites) >= min(5, limit):
                tle_lines = fetched_lines
                satellites = fetched_satellites
                TLE_CACHE[group] = (monotonic(), fetched_lines)
            else:
                print(
                    f"CelesTrak returned fewer than 5 valid TLEs for group '{group}'; "
                    "using the built-in fallback.",
                    file=sys.stderr,
                    flush=True,
                )

    if not satellites and cached_entry:
        tle_lines = cached_entry[1]
        satellites = _satellites_from_tle_lines(tle_lines, now, limit)
        used_fallback = bool(satellites)

    if not satellites:
        tle_lines = FALLBACK_TLE_BY_GROUP[group]
        satellites = _satellites_from_tle_lines(tle_lines, now, limit)
        used_fallback = True

    conjunction = _closest_approach(satellites)
    for satellite in satellites:
        satellite.pop("_eci_path", None)

    response_data = {
        "group": group,
        "limit": limit,
        "satellites": satellites,
        "conjunction": conjunction,
        "using_fallback": used_fallback,
    }
    RESPONSE_CACHE[response_key] = (monotonic(), deepcopy(response_data))
    return response_data


@app.get("/api/blackhole")
def blackhole_lensing(
    mass: Annotated[float, Query(gt=0)] = 1.0,
    density: Annotated[int, Query(ge=10, le=80)] = 22,
    spin: Annotated[float, Query(ge=0, le=0.99)] = 0.0,
):
    schwarzschild_radius = 0.4 * mass
    mass_length = schwarzschild_radius / 2
    spin_length = spin * mass_length
    event_horizon = mass_length + math.sqrt(mass_length**2 - spin_length**2)
    photon_sphere_prograde = schwarzschild_radius * (
        1 + math.cos((2 / 3) * math.acos(-spin))
    )
    photon_sphere_retrograde = schwarzschild_radius * (
        1 + math.cos((2 / 3) * math.acos(spin))
    )
    z1 = 1 + (1 - spin**2) ** (1 / 3) * (
        (1 + spin) ** (1 / 3) + (1 - spin) ** (1 / 3)
    )
    z2 = math.sqrt(3 * spin**2 + z1**2)
    isco_radius = mass_length * (
        3
        + z2
        - math.sqrt((3 - z1) * (3 + z1 + 2 * z2))
    )
    rays = []
    impact_parameters = []
    if density % 2:
        impact_parameters.append(0.0)
    for magnitude in np.linspace(0.3, 3.2, density // 2):
        impact_parameters.extend((float(-magnitude), float(magnitude)))

    for impact_parameter in impact_parameters:
        def radial_potential(radius):
            delta = radius**2 - 2 * mass_length * radius + spin_length**2
            p = radius**2 + spin_length**2 - spin_length * impact_parameter
            return p**2 - delta * (impact_parameter - spin_length) ** 2

        def azimuth_rate(radius):
            delta = radius**2 - 2 * mass_length * radius + spin_length**2
            p = radius**2 + spin_length**2 - spin_length * impact_parameter
            return impact_parameter - spin_length + spin_length * p / delta

        start_radius = 10.0
        capture_radius = event_horizon * 1.02
        scan_radii = np.linspace(capture_radius, start_radius, 512)
        upper_radius = start_radius
        upper_potential = radial_potential(upper_radius)
        turning_radius = None
        for lower_radius in scan_radii[-2::-1]:
            lower_potential = radial_potential(lower_radius)
            if upper_potential > 0 and lower_potential <= 0:
                turning_radius = brentq(
                    radial_potential, lower_radius, upper_radius
                )
                break
            upper_radius = lower_radius
            upper_potential = lower_potential

        captured = turning_radius is None
        if captured:
            def ingoing_ray(radius, _state):
                potential = max(radial_potential(radius), 1e-30)
                return [-radius**2 * azimuth_rate(radius) / math.sqrt(potential)]

            solution = solve_ivp(
                ingoing_ray,
                (start_radius, capture_radius),
                [0.0],
                t_eval=np.linspace(start_radius, capture_radius, 240),
                rtol=1e-8,
                atol=1e-10,
            )
            if not solution.success:
                raise RuntimeError(f"Kerr ray integration failed: {solution.message}")
            radii = solution.t
            angles = solution.y[0]
        else:
            q_max = math.sqrt(start_radius - turning_radius)

            def angular_change(q, state, direction):
                radius = turning_radius + q**2
                p = radius**2 + spin_length**2 - spin_length * impact_parameter
                delta = radius**2 - 2 * mass_length * radius + spin_length**2
                phi_rate = impact_parameter - spin_length + spin_length * p / delta
                if q < 1e-8:
                    potential_derivative = (
                        4 * radius * p
                        - 2 * (radius - mass_length)
                        * (impact_parameter - spin_length) ** 2
                    )
                    derivative = (
                        2
                        * radius**2
                        * phi_rate
                        / math.sqrt(max(potential_derivative, 1e-30))
                    )
                else:
                    potential = max(radial_potential(radius), 1e-30)
                    derivative = (
                        2 * q * radius**2 * phi_rate / math.sqrt(potential)
                    )
                return [direction * derivative]

            inbound_q = np.linspace(q_max, 0, 120)
            inbound = solve_ivp(
                lambda q, state: angular_change(q, state, -1),
                (q_max, 0),
                [0.0],
                t_eval=inbound_q,
                rtol=1e-8,
                atol=1e-10,
            )
            if not inbound.success:
                raise RuntimeError(f"Kerr ray integration failed: {inbound.message}")

            outbound_q = np.linspace(0, q_max, 120)
            outbound = solve_ivp(
                lambda q, state: angular_change(q, state, 1),
                (0, q_max),
                [inbound.y[0, -1]],
                t_eval=outbound_q,
                rtol=1e-8,
                atol=1e-10,
            )
            if not outbound.success:
                raise RuntimeError(f"Kerr ray integration failed: {outbound.message}")

            radii = np.concatenate(
                (
                    turning_radius + inbound_q**2,
                    turning_radius + outbound_q[1:] ** 2,
                )
            )
            angles = np.concatenate((inbound.y[0], outbound.y[0, 1:]))

        points = [
            {"x": float(radius * math.cos(angle)), "y": float(radius * math.sin(angle))}
            for radius, angle in zip(radii, angles)
        ]
        rays.append(
            {
                "impact_param": round(impact_parameter, 2),
                "captured": captured,
                "points": points,
            }
        )

    captured_count = sum(ray["captured"] for ray in rays)
    total_rays = len(rays)
    deflected_count = total_rays - captured_count

    return {
        "rs": schwarzschild_radius,
        "event_horizon": event_horizon,
        "photon_sphere": (photon_sphere_prograde + photon_sphere_retrograde) / 2,
        "photon_sphere_prograde": photon_sphere_prograde,
        "photon_sphere_retrograde": photon_sphere_retrograde,
        "isco_radius": isco_radius,
        "spin": spin,
        "rays": rays,
        "total_rays": total_rays,
        "captured_count": captured_count,
        "deflected_count": deflected_count,
        "captured_percentage": 100 * captured_count / total_rays,
        "deflected_percentage": 100 * deflected_count / total_rays,
    }


@app.get("/api/three-body")
def three_body(
    mu: Annotated[float, Query(gt=0, lt=0.5)] = 0.01215,
    preset: str = "halo",
    x0: Annotated[float | None, Query(ge=-1.6, le=1.6)] = None,
    y0: Annotated[float | None, Query(ge=-1.2, le=1.2)] = None,
    vx0: Annotated[float | None, Query(ge=-0.5, le=0.5)] = None,
    vy0: Annotated[float | None, Query(ge=-0.5, le=0.5)] = None,
):
    if preset == "jwst":
        mu = SUN_EARTH_MASS_RATIO
    presets = {
        "halo": [0.8369, 0.0, 0.0, 0.12],
        "trojan": [0.5 - mu, 0.866, 0.01, -0.01],
        "chaotic": [0.75, 0.0, 0.0, 0.48],
        "jwst": list(JWST_L2_INITIAL_STATE),
    }
    initial_state = list(presets.get(preset, presets["halo"]))
    for index, value in enumerate((x0, y0, vx0, vy0)):
        if value is not None:
            initial_state[index] = value
    x0, y0, vx0, vy0 = initial_state
    r1_0 = math.sqrt((x0 + mu) ** 2 + y0**2)
    r2_0 = math.sqrt((x0 - 1 + mu) ** 2 + y0**2)
    if min(r1_0, r2_0) < 1e-4:
        raise HTTPException(
            status_code=422,
            detail="The initial spacecraft position must remain away from both primaries.",
        )
    effective_potential = (
        0.5 * (x0**2 + y0**2) + (1 - mu) / r1_0 + mu / r2_0
    )
    jacobi_constant = 2 * effective_potential - (vx0**2 + vy0**2)

    def cr3bp(_time, state):
        x, y, vx, vy = state
        r1 = math.sqrt((x + mu) ** 2 + y**2)
        r2 = math.sqrt((x - 1 + mu) ** 2 + y**2)
        ax = (
            2 * vy
            + x
            - (1 - mu) * (x + mu) / (r1**3)
            - mu * (x - 1 + mu) / (r2**3)
        )
        ay = -2 * vx + y - (1 - mu) * y / (r1**3) - mu * y / (r2**3)
        return [vx, vy, ax, ay]

    solution = solve_ivp(
        cr3bp,
        [0, 12],
        initial_state,
        t_eval=np.linspace(0, 12, 500),
        rtol=1e-12 if preset == "jwst" else 1e-9,
        atol=1e-14 if preset == "jwst" else 1e-6,
    )
    trajectory = [
        {"x": float(x), "y": float(y)}
        for x, y in zip(solution.y[0], solution.y[1])
    ]
    lagrange = [
        {"label": "L1", "x": 1 - mu - (mu / 3) ** (1 / 3), "y": 0},
        {"label": "L2", "x": 1 - mu + (mu / 3) ** (1 / 3), "y": 0},
        {"label": "L3", "x": -1 - (5 * mu / 12), "y": 0},
        {"label": "L4", "x": 0.5 - mu, "y": math.sqrt(3) / 2},
        {"label": "L5", "x": 0.5 - mu, "y": -math.sqrt(3) / 2},
    ]
    grid_columns = 48
    grid_rows = 36
    grid_x_min, grid_x_max = -1.6, 1.6
    grid_y_min, grid_y_max = -1.2, 1.2
    grid_dx = (grid_x_max - grid_x_min) / grid_columns
    grid_dy = (grid_y_max - grid_y_min) / grid_rows
    grid_x = [
        grid_x_min + (column + 0.5) * grid_dx
        for column in range(grid_columns)
    ]
    grid_y = [
        grid_y_min + (row + 0.5) * grid_dy
        for row in range(grid_rows)
    ]
    effective_potential_grid = []
    forbidden_grid = []
    for y in grid_y:
        potential_row = []
        forbidden_row = []
        for x in grid_x:
            primary_distance = math.hypot(x + mu, y)
            secondary_distance = math.hypot(x - 1 + mu, y)
            if min(primary_distance, secondary_distance) < 1e-12:
                potential_row.append(None)
                forbidden_row.append(False)
                continue
            omega = (
                0.5 * (x**2 + y**2)
                + (1 - mu) / primary_distance
                + mu / secondary_distance
            )
            potential_row.append(omega)
            forbidden_row.append(2 * omega < jacobi_constant)
        effective_potential_grid.append(potential_row)
        forbidden_grid.append(forbidden_row)

    return {
        "trajectory": trajectory,
        "lagrange": lagrange,
        "mu": mu,
        "jacobi_constant": jacobi_constant,
        "initial_state": {
            "x0": x0,
            "y0": y0,
            "vx0": vx0,
            "vy0": vy0,
        },
        "grid_x": grid_x,
        "grid_y": grid_y,
        "grid_dx": grid_dx,
        "grid_dy": grid_dy,
        "effective_potential_grid": effective_potential_grid,
        "forbidden_grid": forbidden_grid,
    }


NOAA_SOLAR_WIND_URL = "https://services.swpc.noaa.gov/json/rtsw/rtsw_wind_1m.json"
FALLBACK_SOLAR_WIND_SPEED_KM_S = 450.0
PROTON_MASS_KG = 1.67262192369e-27
ELEMENTARY_CHARGE_C = 1.602176634e-19
PLASMA_PITCH_ANGLES_DEG = (15, 30, 45, 60, 75)
PLASMA_LOSS_CONE_RADIUS = 1.05
PLASMA_LOSS_CONE_MIN_SIN_LATITUDE = 0.5


def _proton_energy_kev(speed_km_s: float) -> float:
    speed_m_s = speed_km_s * 1000
    return 0.5 * PROTON_MASS_KG * speed_m_s**2 / ELEMENTARY_CHARGE_C / 1000


def _solar_wind_fallback() -> dict:
    return {
        "speed_km_s": FALLBACK_SOLAR_WIND_SPEED_KM_S,
        "energy_kev": _proton_energy_kev(FALLBACK_SOLAR_WIND_SPEED_KM_S),
        "source": "fallback",
        "observed_at": None,
        "is_fallback": True,
    }


@app.get("/api/plasma/live-solar-wind")
def live_solar_wind():
    try:
        response = requests.get(NOAA_SOLAR_WIND_URL, timeout=8)
        response.raise_for_status()
        observations = response.json()
    except (requests.RequestException, ValueError):
        return _solar_wind_fallback()

    if not isinstance(observations, list):
        return _solar_wind_fallback()

    valid_observations = []
    for observation in observations:
        if not isinstance(observation, dict):
            continue
        active = observation.get("active")
        if active is not True and not (
            isinstance(active, str) and active.lower() == "true"
        ):
            continue

        try:
            speed = float(observation.get("proton_speed"))
            observed_at = str(observation["time_tag"])
            timestamp = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
        except (KeyError, TypeError, ValueError):
            continue
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        if math.isfinite(speed) and speed > 0:
            valid_observations.append((timestamp, speed, observed_at, observation))

    if not valid_observations:
        return _solar_wind_fallback()

    _, speed, observed_at, observation = max(valid_observations, key=lambda row: row[0])
    return {
        "speed_km_s": speed,
        "energy_kev": _proton_energy_kev(speed),
        "source": str(observation.get("source") or "NOAA SWPC"),
        "observed_at": observed_at,
        "is_fallback": False,
    }


@app.get("/api/plasma")
def plasma_mirror(
    energy_kev: Annotated[float, Query(gt=0, le=10)] = 1.0,
):
    timestep = 0.02
    steps = 1800
    speed = math.sqrt(energy_kev) * 1.2
    dipole_moment = np.array([0.0, 0.0, -45.0])

    field_lines = []
    for shell_radius in (1.2, 1.5, 1.9, 2.4, 3.0, 3.6):
        start_angle = math.asin(math.sqrt(1 / shell_radius))
        for azimuth in np.linspace(0, 2 * math.pi, 6, endpoint=False):
            line = []
            for colatitude in np.linspace(
                start_angle, math.pi - start_angle, 80
            ):
                radius = shell_radius * math.sin(colatitude) ** 2
                x = radius * math.sin(colatitude) * math.cos(azimuth)
                y = radius * math.sin(colatitude) * math.sin(azimuth)
                z = radius * math.cos(colatitude)
                line.append({"x": float(x), "y": float(z), "z": float(y)})
            field_lines.append(line)

    particles = []
    for pitch_angle in PLASMA_PITCH_ANGLES_DEG:
        alpha = math.radians(pitch_angle)
        position = np.array([1.5, 0.0, 0.0])
        velocity = np.array(
            [0.0, speed * math.sin(alpha), speed * math.cos(alpha)]
        )
        points = []
        loss_cone_position = None

        for _ in range(steps):
            radius = np.linalg.norm(position)
            if radius < 1.0:
                break
            magnetic_field = (
                3 * np.dot(dipole_moment, position) * position
                - radius**2 * dipole_moment
            ) / radius**5
            t_vector = 0.5 * magnetic_field * timestep
            s_vector = 2 * t_vector / (1 + np.dot(t_vector, t_vector))
            velocity_prime = velocity + np.cross(velocity, t_vector)
            velocity = velocity + np.cross(velocity_prime, s_vector)
            next_position = position + velocity * timestep
            next_radius = np.linalg.norm(next_position)

            if next_radius <= PLASMA_LOSS_CONE_RADIUS:
                sin_magnetic_latitude = abs(next_position[2]) / next_radius
                if sin_magnetic_latitude >= PLASMA_LOSS_CONE_MIN_SIN_LATITUDE:
                    loss_cone_position = {
                        "x": float(next_position[0]),
                        "y": float(next_position[2]),
                        "z": float(next_position[1]),
                    }
                    points.append(loss_cone_position)
                    break
            if next_radius < 1.0:
                break

            position = next_position
            points.append(
                {
                    "x": float(position[0]),
                    "y": float(position[2]),
                    "z": float(position[1]),
                }
            )

        hemisphere = None
        if loss_cone_position is not None:
            hemisphere = "north" if loss_cone_position["y"] >= 0 else "south"

        particles.append(
            {
                "pitch_angle_deg": pitch_angle,
                "points": points,
                "entered_loss_cone": loss_cone_position is not None,
                "loss_cone_position": loss_cone_position,
                "hemisphere": hemisphere,
            }
        )

    return {
        "particles": particles,
        "points": next(
            particle["points"]
            for particle in particles
            if particle["pitch_angle_deg"] == 45
        ),
        "field_lines": field_lines,
        "energy_kev": energy_kev,
        "loss_cone_radius": PLASMA_LOSS_CONE_RADIUS,
        "loss_cone_min_sin_magnetic_latitude": PLASMA_LOSS_CONE_MIN_SIN_LATITUDE,
    }
