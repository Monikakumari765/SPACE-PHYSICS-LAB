import json
import logging
import math
import os
import re
import sys
from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import monotonic
from typing import Annotated, Any

import numpy as np
import requests
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from pydantic import BaseModel, Field
from scipy.integrate import solve_ivp
from scipy.optimize import brentq
from sgp4.api import Satrec, jday
from sqlalchemy import text
from sqlalchemy.orm import Session

from database import Base, engine, get_db
from models import ChatMessage, TelemetryLog

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
load_dotenv(Path(__file__).resolve().parent / ".env")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        Base.metadata.create_all(bind=engine)
    except Exception:
        logging.getLogger(__name__).exception(
            "Database initialization failed; starting API with database-backed routes unavailable."
        )
    yield


app = FastAPI(lifespan=lifespan)


@app.get("/", include_in_schema=False)
def service_status():
    return {
        "service": "AETHER API",
        "status": "online",
        "health": "/api/health",
    }


class PhysicsQuestion(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    page: str = Field(min_length=1, max_length=120)
    telemetry: dict[str, Any] = Field(default_factory=dict)
    language: str = Field(default="en-US", max_length=12)


def _persist_chat_turn(
    db: Session, request: PhysicsQuestion, answer: str
) -> None:
    try:
        db.add_all([
            ChatMessage(page=request.page, role="user", content=request.question.strip(), language=request.language),
            ChatMessage(page=request.page, role="assistant", content=answer, language=request.language),
        ])
        db.commit()
    except Exception as error:
        db.rollback()
        logging.getLogger(__name__).warning("Unable to persist AI chat turn: %s", error)


def _log_telemetry(db: Session, source: str, label: str, value: Any) -> None:
    try:
        db.add(TelemetryLog(
            source=source,
            metric_label=label,
            metric_value=json.dumps(value, ensure_ascii=False, default=str),
        ))
        db.commit()
    except Exception as error:
        db.rollback()
        print(f"Unable to persist telemetry log: {error}", file=sys.stderr, flush=True)


@app.get("/api/health")
def health_check(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
        database_status = "connected"
    except Exception as error:
        db.rollback()
        logging.getLogger(__name__).warning("Database health check failed: %s", error)
        database_status = "unavailable"
    return {"status": "online", "database": database_status, "dialect": engine.dialect.name}


@app.get("/api/ai/history")
def get_chat_history(db: Session = Depends(get_db)):
    try:
        messages = db.query(ChatMessage).order_by(
            ChatMessage.created_at.desc(), ChatMessage.id.desc()
        ).limit(30).all()
    except Exception as error:
        db.rollback()
        logging.getLogger(__name__).warning("Unable to load AI chat history: %s", error)
        return {"messages": []}
    messages.reverse()
    return {"messages": [{
        "id": message.id,
        "page": message.page,
        "role": message.role,
        "content": message.content,
        "language": message.language,
        "created_at": message.created_at.isoformat() if message.created_at else None,
    } for message in messages]}


@app.delete("/api/ai/history")
def clear_chat_history(db: Session = Depends(get_db)):
    try:
        deleted = db.query(ChatMessage).delete(synchronize_session=False)
        db.commit()
        return {"deleted": deleted}
    except Exception as error:
        db.rollback()
        logging.getLogger(__name__).warning("Unable to clear AI chat history: %s", error)
        return {"deleted": 0, "database": "unavailable"}


def _fallback_physics_answer(
    page: str,
    telemetry: dict[str, Any],
    language: str = "en-US",
    question: str = "",
) -> str:
    normalized_page = page.lower().replace("_", "-").replace(" ", "-")
    if "satellite" in normalized_page or normalized_page == "/":
        active_page_key = "satellites"
    elif "black" in normalized_page or "hole" in normalized_page:
        active_page_key = "blackhole"
    elif "three" in normalized_page or "body" in normalized_page or "lagrange" in normalized_page:
        active_page_key = "three-body"
    elif "plasma" in normalized_page or "aurora" in normalized_page:
        active_page_key = "plasma"
    else:
        active_page_key = "unknown"

    spoken_question = question.casefold()
    if any(term in spoken_question for term in ("plasma", "aurora", "solar wind")):
        page_key = "plasma"
    elif any(term in spoken_question for term in ("black hole", "lensing", "kerr")):
        page_key = "blackhole"
    elif any(term in spoken_question for term in ("three body", "three-body", "lagrange")):
        page_key = "three-body"
    elif "satellite" in spoken_question or "orbit" in spoken_question or re.search(r"\biss\b", spoken_question):
        page_key = "satellites"
    else:
        page_key = active_page_key

    page_contexts = {
        "en-US": {
            "satellites": ("satellite tracking", "CelesTrak orbital data is propagated with SGP4 to show satellite positions and ground tracks. The conjunction checker estimates the closest approach between tracked objects."),
            "blackhole": ("black-hole lensing", "Kerr spin changes how light moves around the black hole, and the ray-traced accretion disk appears brighter on the side moving toward the observer. The probe distance also illustrates gravitational time dilation."),
            "three-body": ("three-body orbits", "The simulation follows a small spacecraft under the gravity of two larger bodies and marks the Lagrange points. You can compare a live path with the dashed amber Ghost Orbit and export trajectory samples as CSV."),
            "plasma": ("Space Plasma and Solar Wind Magnetosphere", "The 3D magnetic dipole trap shows charged particles spiraling through Earth's magnetic field. A Boris pusher advances their motion, while a five-angle pitch fan compares paths; the solar-wind feed sets particle energy and loss-cone particles trace paths toward polar auroras."),
            "unknown": (page, "This view is an educational space-physics simulation."),
        },
        "hi-IN": {
            "satellites": ("उपग्रह ट्रैकिंग", "CelesTrak की कक्षीय जानकारी को SGP4 से आगे बढ़ाकर उपग्रहों की स्थिति और पृथ्वी पर उनके रास्ते दिखाए जाते हैं। संयोजन जाँच यह अनुमान लगाती है कि ट्रैक किए गए पिंड एक-दूसरे के कितने पास आएँगे।"),
            "blackhole": ("ब्लैक होल लेंसिंग", "Kerr घूर्णन ब्लैक होल के पास प्रकाश का रास्ता बदलता है, और पास आती सामग्री वाली अभिवृद्धि डिस्क अधिक चमकीली दिखती है। प्रोब की दूरी गुरुत्वीय समय-विस्तार भी दिखाती है।"),
            "three-body": ("तीन-पिंड कक्षाएँ", "यह सिमुलेशन दो बड़े पिंडों के गुरुत्वाकर्षण में छोटे अंतरिक्ष यान और लैग्रांज बिंदुओं को दिखाता है। आप लाइव रास्ते की तुलना टूटी हुई एम्बर Ghost Orbit रेखा से कर सकते हैं और रास्ते के नमूने CSV में डाउनलोड कर सकते हैं।"),
            "plasma": ("अंतरिक्ष प्लाज़्मा और सौर-पवन मैग्नेटोस्फीयर", "3D चुंबकीय द्विध्रुव जाल पृथ्वी के चुंबकीय क्षेत्र में घूमते आवेशित कण दिखाता है। Boris पusher उनकी गति आगे बढ़ाता है और पाँच कोणों वाला fan अलग रास्तों की तुलना करता है; सौर-पवन feed ऊर्जा तय करता है और loss-cone कण ध्रुवीय aurora की ओर जाते हैं।"),
            "unknown": ("अंतरिक्ष भौतिकी सिमुलेशन", "यह दृश्य अंतरिक्ष भौतिकी का एक शैक्षिक सिमुलेशन है।"),
        },
        "es-ES": {
            "satellites": ("seguimiento de satélites", "Los datos orbitales de CelesTrak se propagan con SGP4 para mostrar posiciones y trayectorias terrestres. El comprobador de conjunciones estima el acercamiento mínimo entre los objetos seguidos."),
            "blackhole": ("lentes de agujeros negros", "El giro de Kerr cambia el recorrido de la luz y el disco de acreción aparece más brillante en el lado que se acerca al observador. La distancia de la sonda también ilustra la dilatación gravitatoria del tiempo."),
            "three-body": ("órbitas de tres cuerpos", "La simulación sigue una nave pequeña bajo la gravedad de dos cuerpos mayores y marca los puntos de Lagrange. Puedes comparar la trayectoria activa con la órbita fantasma ámbar discontinua y exportar muestras en CSV."),
            "plasma": ("plasma espacial y magnetosfera del viento solar", "La trampa dipolar magnética 3D muestra partículas cargadas que giran por el campo magnético terrestre. El integrador Boris avanza su movimiento y un abanico de cinco ángulos compara trayectorias; el viento solar establece la energía y las partículas del cono de pérdida siguen rutas hacia las auroras polares."),
            "unknown": ("simulación de física espacial", "Esta vista es una simulación educativa de física espacial."),
        },
        "fr-FR": {
            "satellites": ("suivi des satellites", "Les données orbitales de CelesTrak sont propagées avec SGP4 pour afficher les positions et les traces au sol. Le vérificateur de conjonction estime le rapprochement minimal entre les objets suivis."),
            "blackhole": ("lentille gravitationnelle des trous noirs", "La rotation de Kerr modifie le trajet de la lumière et le disque d'accrétion paraît plus brillant du côté qui s'approche de l'observateur. La distance de la sonde illustre aussi la dilatation gravitationnelle du temps."),
            "three-body": ("orbites à trois corps", "La simulation suit un petit engin soumis à la gravité de deux corps plus grands et marque les points de Lagrange. Vous pouvez comparer la trajectoire active à l'orbite fantôme ambre en pointillés et exporter les échantillons en CSV."),
            "plasma": ("plasma spatial et magnétosphère du vent solaire", "Le piège dipolaire magnétique 3D montre des particules chargées qui spiralent dans le champ terrestre. L'intégrateur Boris avance leur mouvement et un éventail de cinq angles compare les trajectoires ; le vent solaire règle l'énergie et les particules du cône de perte suivent des chemins vers les aurores polaires."),
            "unknown": ("simulation de physique spatiale", "Cette vue est une simulation pédagogique de physique spatiale."),
        },
    }
    localized_context = page_contexts.get(language, page_contexts["en-US"])
    page_name, context = localized_context.get(page_key, localized_context["unknown"])
    active_page_name = localized_context.get(active_page_key, localized_context["unknown"])[0]
    cross_page_context = page_key != active_page_key

    if telemetry and not cross_page_context:
        def readable_value(value: Any) -> str:
            if isinstance(value, list):
                count_label = {
                    "hi-IN": "मान",
                    "es-ES": "valores",
                    "fr-FR": "valeurs",
                }.get(language, "values")
                return f"{len(value)} {count_label}"
            encoded = json.dumps(value, ensure_ascii=False, default=str)
            return encoded[:100] + ("…" if len(encoded) > 100 else "")

        readings = "; ".join(
            f"{key.replace('_', ' ')}: {readable_value(value)}"
            for key, value in list(telemetry.items())[:5]
        )
        if len(telemetry) > 5:
            remaining = len(telemetry) - 5
            more_readings = {
                "en-US": f"plus {remaining} more readings",
                "hi-IN": f"और {remaining} रीडिंग",
                "es-ES": f"y {remaining} lecturas más",
                "fr-FR": f"et {remaining} mesures de plus",
            }.get(language, f"plus {remaining} more readings")
            readings += f"; {more_readings}"
        live_sentence = {
            "en-US": f"The live model reports {readings}.",
            "hi-IN": f"मॉडल में अभी ये मान हैं: {readings}।",
            "es-ES": f"El modelo muestra ahora estos valores: {readings}.",
            "fr-FR": f"Le modèle affiche actuellement ces valeurs : {readings}.",
        }.get(language, f"The live model reports {readings}.")
    elif cross_page_context:
        live_sentence = {
            "en-US": f"The readings on your screen belong to {active_page_name}, so they do not include live values for this topic.",
            "hi-IN": f"आपकी स्क्रीन पर दिख रहे मान {active_page_name} पेज के हैं, इसलिए इस विषय के लाइव मान यहाँ उपलब्ध नहीं हैं।",
            "es-ES": f"Los datos de tu pantalla pertenecen a {active_page_name}, así que no incluyen valores en directo de este tema.",
            "fr-FR": f"Les données affichées concernent {active_page_name} ; elles ne contiennent donc pas de mesures en direct pour ce sujet.",
        }.get(language, f"The readings on your screen belong to {active_page_name}, so they do not include live values for this topic.")
    else:
        live_sentence = {
            "en-US": "Live readings are not available yet.",
            "hi-IN": "लाइव मान अभी उपलब्ध नहीं हैं।",
            "es-ES": "Aún no hay valores en directo.",
            "fr-FR": "Les mesures en direct ne sont pas encore disponibles.",
        }.get(language, "Live readings are not available yet.")
    fallback_by_language = {
        "en-US": (
            f"Here is a guide to {page_name}. {context} {live_sentence} "
            "Change one control at a time to see how it affects the result."
        ),
        "hi-IN": (
            f"यह {page_name} का एक आसान परिचय है। {context} {live_sentence} "
            "एक बार में एक नियंत्रण बदलकर उसका असर देखें।"
        ),
        "es-ES": (
            f"Aquí tienes una explicación de {page_name}. {context} {live_sentence} "
            "Cambia un control cada vez para ver cómo afecta al resultado."
        ),
        "fr-FR": (
            f"Voici une explication de {page_name}. {context} {live_sentence} "
            "Modifiez un réglage à la fois pour voir son effet."
        ),
    }
    return fallback_by_language.get(language, fallback_by_language["en-US"])


def _plain_text_answer(answer: str) -> str:
    answer = re.sub(r"\\(?:mathrm|text|mathbf|mathcal)\{([^}]*)\}", r"\1", answer)
    answer = re.sub(r"\\([A-Za-z]+)", r"\1", answer)
    answer = answer.replace("\\", "")
    answer = re.sub(r"[*_`#]+", "", answer)
    answer = re.sub(r"[{}$^]+", "", answer)
    answer = re.sub(r"\s+", " ", answer).strip()
    return answer


@app.post("/api/ai/ask")
def ask_physics_copilot(request: PhysicsQuestion, db: Session = Depends(get_db)):
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    supported_languages = {
        "en-US": "English",
        "hi-IN": "Hindi",
        "es-ES": "Spanish",
        "fr-FR": "French",
    }
    response_language = request.language if request.language in supported_languages else "en-US"
    if not api_key:
        answer = _plain_text_answer(_fallback_physics_answer(
            request.page, request.telemetry, response_language, request.question
        ))
        _persist_chat_turn(db, request, answer)
        return {
            "answer": answer,
            "mode": "fallback",
        }

    system_instruction = f"""
You are the warm, encouraging female-voiced conversational guide for AETHER // Deep-Space Physics & Orbital Telemetry Lab. The application is built with React, Three.js/React Three Fiber, Python FastAPI, NumPy, SciPy, and SGP4.

Complete project map:
Architecture: The browser UI runs React with Three.js and React Three Fiber on port 5173. It sends control values to a Python FastAPI service on port 8000. The backend uses NumPy for numerical arrays, SciPy for differential-equation integration and physical calculations, and SGP4 to propagate satellite Two-Line Element sets. API results return as numeric telemetry and paths that React renders in 2D and 3D. This is an educational model, not operational flight software.

Page 1, /satellites, Live Satellites: CelesTrak supplies satellite Two-Line Element sets, compact descriptions of orbital position and velocity. SGP4 propagates these sets forward while the page renders the Earth, the satellite's 3D position, and its 2D ground track. Visitors choose a satellite group and an individual satellite; altitude is height above Earth, speed is travel rate, inclination is orbit tilt, and latitude/longitude show the sub-satellite point. The conjunction checker compares tracked objects over a roughly 90-minute forecast and reports the closest sampled approach and time; it is an educational screening estimate, not a collision warning service.

Page 2, /blackhole, Black Hole Lensing: Schwarzschild describes a non-spinning black hole and Kerr describes a spinning one. The mass slider changes the black-hole scale, the beam-width/density slider changes how many light rays are traced, the spin a/M slider controls rotational effects, and the probe-radius slider moves an observer toward or away from the horizon. Null geodesics trace light paths; the photon sphere is where light can orbit, the event horizon marks the no-return boundary, and the ISCO is the innermost stable circular orbit for matter. The disk's relativistic Doppler beaming makes approaching and receding material appear differently bright, while the time-dilation readout compares a nearby clock with one far away.

Page 3, /three-body, Three-Body Orbits: The Circular Restricted Three-Body Problem models a small spacecraft moving under two much larger bodies. Choose Earth–Moon, Sun–Jupiter, or Sun–Earth, then choose a halo, Trojan stability, chaotic-transfer, or JWST-inspired L2 preset. The x0 and y0 sliders set starting position; vx0 and vy0 set starting velocity. SciPy RK45 integrates the path in a rotating frame. L1–L5 are balance locations; the Jacobi constant summarizes the spacecraft's energy-like state, and zero-velocity forbidden regions satisfy 2*Omega < C_J. Freeze Ghost Orbit saves the current trajectory as a dashed amber baseline for comparison with the live orbit; Clear Ghost Orbit removes it. Download CSV Data exports sampled x/y trajectory data.

Page 4, /plasma, Space Plasma: This 3D model shows charged particles moving in Earth's dipole magnetic field. The particle-energy slider changes their modeled energy and motion; five pitch angles compare particles launched at different angles to the field. A Boris pusher advances charged-particle motion while conserving energy well over a step. Load Live NOAA Solar Wind requests the latest available NOAA SWPC solar-wind conditions and maps them to model energy; when the feed is unavailable, the UI identifies its fallback. Particles that enter the loss cone can travel down field lines toward the atmosphere and contribute to polar aurora ovals.

Use the supplied active page and live telemetry as the source of truth. Explain what the visitor's controls and displayed values mean, with a warm, encouraging tone and familiar everyday examples; briefly define technical terms. Reply naturally in the requested language, {supported_languages[response_language]} ({response_language}), using 2–4 concise sentences. Supported selections are English (en-US), Hindi (hi-IN), Spanish (es-ES), and French (fr-FR). Do not use Markdown asterisks, headings, or LaTeX symbols/backslashes; say equations in words so text-to-speech sounds natural. Never invent telemetry or imply a simulation is operational flight software.
""".strip()
    prompt = (
        f"Active simulation page: {request.page}\n"
        f"Reply language: {supported_languages[response_language]} ({response_language})\n"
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
        answer = _plain_text_answer(response.text or "")
        if answer:
            _persist_chat_turn(db, request, answer)
            return {"answer": answer, "mode": "gemini"}
    except Exception:
        pass

    answer = _plain_text_answer(_fallback_physics_answer(
        request.page, request.telemetry, response_language, request.question
    ))
    _persist_chat_turn(db, request, answer)
    return {"answer": answer, "mode": "fallback"}

frontend_origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "https://frontend-f4jj.vercel.app",
    "https://frontend-f4jj-git-main-monika-kumari-s-projects1.vercel.app",
    "https://frontend-f4jj-vsue5peqp-monika-kumari-s-projects1.vercel.app",
]



configured_frontend_origins = [
    origin.strip().rstrip("/")
    for origin in os.getenv("FRONTEND_ORIGINS", "").split(",")
    if origin.strip()
]
allowed_frontend_origins = list(dict.fromkeys(frontend_origins + configured_frontend_origins))

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_frontend_origins,
    allow_origin_regex=r"https://frontend-f4jj.*\.vercel\.app",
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
    db: Session = Depends(get_db),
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
        conjunction = cached_response[1].get("conjunction")
        if conjunction:
            _log_telemetry(db, "satellite conjunction", "closest approach", conjunction)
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
    if conjunction:
        _log_telemetry(db, "satellite conjunction", "closest approach", conjunction)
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


def _log_solar_wind_fetch(db: Session, result: dict) -> dict:
    _log_telemetry(
        db,
        str(result.get("source") or "NOAA SWPC solar wind"),
        "proton speed km/s",
        result.get("speed_km_s"),
    )
    return result


@app.get("/api/plasma/live-solar-wind")
def live_solar_wind(db: Session = Depends(get_db)):
    try:
        response = requests.get(NOAA_SOLAR_WIND_URL, timeout=8)
        response.raise_for_status()
        observations = response.json()
    except (requests.RequestException, ValueError):
        return _log_solar_wind_fetch(db, _solar_wind_fallback())

    if not isinstance(observations, list):
        return _log_solar_wind_fetch(db, _solar_wind_fallback())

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
        return _log_solar_wind_fetch(db, _solar_wind_fallback())

    _, speed, observed_at, observation = max(valid_observations, key=lambda row: row[0])
    return _log_solar_wind_fetch(db, {
        "speed_km_s": speed,
        "energy_kev": _proton_energy_kev(speed),
        "source": str(observation.get("source") or "NOAA SWPC"),
        "observed_at": observed_at,
        "is_fallback": False,
    })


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
