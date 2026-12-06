import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { BrowserRouter, Link, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { Canvas, useFrame } from "@react-three/fiber";
import { Line, OrbitControls, Sphere, Stars } from "@react-three/drei";
import axios from "axios";
import { createPortal } from "react-dom";
import { CircleHelp, Languages, Mic, Pause, Play, Square, Trash2, Volume2, VolumeX } from "lucide-react";
import "./App.css";

const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000/api";
const API = API_BASE_URL.replace(/\/+$/, "");
const API_HEALTH_URL = `${API}/health`;
const PLASMA_PARTICLE_COLORS = ["#a855f7", "#38bdf8", "#a855f7", "#38bdf8", "#a855f7"];
let speechRequestId = 0;
const DatabaseContext = createContext({
  chatHistory: [],
  historyLoaded: false,
  clearChatHistory: async () => {},
  recordChatTurn: () => {},
});

function selectAssistantVoice(voices, language = "en-US") {
  const languagePreferences = {
    "en-US": ["samantha", "victoria", "karen", "moira", "google uk english female", "female"],
    "hi-IN": ["lekha", "google हिन्दी", "google hindi", "hindi female"],
    "es-ES": ["monica", "paulina", "spanish female"],
    "fr-FR": ["amelie", "amélie", "audrey", "julie", "virginie", "french female"],
  };
  const requestedPrefix = language.split("-")[0].toLowerCase();
  const languageVoices = voices.filter((voice) =>
    voice.lang.toLowerCase().startsWith(requestedPrefix),
  );
  for (const preferredName of languagePreferences[language] ?? []) {
    const preferredVoice = languageVoices.find((voice) =>
      voice.name.toLowerCase().includes(preferredName.toLowerCase()),
    );
    if (preferredVoice) return preferredVoice;
  }
  return languageVoices.find((voice) => /female|woman|lekha|monica|paulina|amelie|amélie|audrey|julie|virginie|samantha|victoria|karen|moira|zira|aria|jenny/i.test(voice.name))
    ?? languageVoices.find((voice) => voice.default)
    ?? languageVoices[0]
    ?? null;
}

function publishSpeechStatus(status) {
  if (typeof window === "undefined") return;
  window.__aetherSpeechStatus = status;
  window.dispatchEvent(new CustomEvent("aether-speech-status", { detail: status }));
}

function speakText(text, language = "en-US") {
  if (typeof window === "undefined" || !window.speechSynthesis || !text) return;
  const synthesis = window.speechSynthesis;
  synthesis.cancel();
  const requestId = ++speechRequestId;
  const spokenText = text
    .replace(/\\(?:mathrm|text|mathbf|mathcal)\{([^}]*)\}/g, "$1")
    .replace(/\\([a-zA-Z]+)/g, "$1")
    .replace(/[\\*_#`{}]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  const utterance = new SpeechSynthesisUtterance(spokenText);
  utterance.pitch = 1.08;
  utterance.rate = 1.0;
  utterance.lang = language;
  utterance.onstart = () => { if (requestId === speechRequestId) publishSpeechStatus("speaking"); };
  utterance.onpause = () => { if (requestId === speechRequestId) publishSpeechStatus("paused"); };
  utterance.onresume = () => { if (requestId === speechRequestId) publishSpeechStatus("speaking"); };
  utterance.onend = () => { if (requestId === speechRequestId) publishSpeechStatus("idle"); };
  utterance.onerror = () => { if (requestId === speechRequestId) publishSpeechStatus("idle"); };

  const chooseAndSpeak = () => {
    const voice = selectAssistantVoice(synthesis.getVoices(), language);
    if (voice) utterance.voice = voice;
    synthesis.speak(utterance);
  };

  if (synthesis.getVoices().length > 0) {
    chooseAndSpeak();
  } else {
    const onVoicesChanged = () => {
      if (requestId !== speechRequestId) {
        synthesis.removeEventListener("voiceschanged", onVoicesChanged);
        return;
      }
      if (synthesis.getVoices().length === 0) return;
      synthesis.removeEventListener("voiceschanged", onVoicesChanged);
      chooseAndSpeak();
    };
    synthesis.addEventListener("voiceschanged", onVoicesChanged);
  }
}

function stopSpeaking() {
  speechRequestId += 1;
  window.speechSynthesis?.cancel();
  publishSpeechStatus("idle");
}

function getApiErrorMessage(context, error) {
  if (axios.isAxiosError(error) && !error.response) {
    return `Can't reach the FastAPI server at ${API_BASE_URL}. Check that the API URL is reachable and its CORS settings allow this frontend.`;
  }

  const detail = error?.response?.data?.detail;
  const message =
    typeof detail === "string"
      ? detail
      : error instanceof Error
        ? error.message
        : "The request could not be completed.";
  return `${context}: ${message}`;
}

function ApiError({ message }) {
  if (!message) return null;
  const isConnectionWarning = message.startsWith("Can't reach the FastAPI server");
  return (
    <p className="api-warning" role="alert">
      <strong>{isConnectionWarning ? "Connection warning" : "API warning"}</strong>
      <span>{message}</span>
    </p>
  );
}

function LoadingIndicator({ message }) {
  return (
    <p className="loading-indicator" role="status" aria-live="polite">
      <span className="loading-spinner" aria-hidden="true" />
      <span>{message}</span>
      <span className="loading-skeleton" aria-hidden="true" />
    </p>
  );
}

function QuickGuide({ onClose, onStartVoice }) {
  useEffect(() => {
    const closeOnEscape = (event) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [onClose]);

  return (
    <div className="guide-backdrop" onMouseDown={onClose}>
      <section
        className="quick-guide hud-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="quick-guide-title"
        onMouseDown={(event) => event.stopPropagation()}
      >
        <button className="guide-close" type="button" onClick={onClose} aria-label="Close Quick Guide">×</button>
        <span className="education-kicker">AETHER · PROJECT TOUR</span>
        <h2 id="quick-guide-title">Welcome to AETHER</h2>
        <p className="guide-lede">Four ways to explore the physics shaping objects in space.</p>
        <button className="tour-voice-button" type="button" onClick={onStartVoice} aria-label="Start voice overview">🎙️ Overview</button>
        <div className="guide-simulations">
          <article><h3>01 · Live Satellites</h3><p>Choose a satellite group, select an object, and inspect its orbit, ground track, and closest-approach estimate.</p></article>
          <article><h3>02 · Black Hole Lensing</h3><p>Adjust mass, spin, and probe distance to see how gravity bends light and changes the view near a black hole.</p></article>
          <article><h3>03 · Three-Body Orbits</h3><p>Try an orbit preset, change the two-body mass ratio, and tune the spacecraft's starting position and velocity.</p></article>
          <article><h3>04 · Space Plasma</h3><p>Change particle energy or load solar-wind conditions to explore how charged particles move through Earth's magnetic field.</p></article>
        </div>
        <div className="guide-system-note">
          <h3>How the lab works</h3>
          <p>The React interface sends your selected values to a Python FastAPI backend. SciPy computes relativistic and three-body trajectories, while SGP4 propagates satellite TLEs; results return to the browser as telemetry and visual paths.</p>
        </div>
        <div className="guide-experiments">
          <h3>Try these experiments</h3>
          <ol>
            <li>Increase black-hole spin and compare the prograde and retrograde photon spheres.</li>
            <li>Switch the three-body mass system, then nudge the initial velocity sliders.</li>
            <li>Raise plasma particle energy and watch which paths enter the loss cone.</li>
          </ol>
        </div>
      </section>
    </div>
  );
}

const AI_NAVIGATION_LOG_KEY = "aether-ai-navigation-actions";
const AI_DRAWER_OPEN_KEY = "aether-ai-drawer-open";
const AI_VOICE_OUTPUT_KEY = "aether-ai-voice-output";
const AI_LANGUAGE_KEY = "aether-ai-language";

function readNavigationActions() {
  try {
    const actions = JSON.parse(window.sessionStorage.getItem(AI_NAVIGATION_LOG_KEY) ?? "[]");
    return Array.isArray(actions) ? actions : [];
  } catch {
    return [];
  }
}

function readSessionPreference(key, fallback) {
  try {
    return window.sessionStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

function AICoPilot({ page, telemetry }) {
  const navigate = useNavigate();
  const { chatHistory, historyLoaded, clearChatHistory, recordChatTurn } = useContext(DatabaseContext);
  const [open, setOpen] = useState(() => readSessionPreference(AI_DRAWER_OPEN_KEY, "false") === "true");
  const [question, setQuestion] = useState("");
  const [loading, setLoading] = useState(false);
  const [voiceOutput, setVoiceOutput] = useState(() => readSessionPreference(AI_VOICE_OUTPUT_KEY, "true") === "true");
  const [language, setLanguage] = useState(() => readSessionPreference(AI_LANGUAGE_KEY, "en-US"));
  const [listening, setListening] = useState(false);
  const [speechError, setSpeechError] = useState("");
  const [isSpeaking, setIsSpeaking] = useState(() => Boolean(window.speechSynthesis?.speaking));
  const [isPaused, setIsPaused] = useState(() => Boolean(window.speechSynthesis?.paused));
  const [messages, setMessages] = useState(() => [
    { role: "assistant", text: "Hi, I’m your Physics Co-Pilot. Ask me about the live simulation or try one of the prompts below." },
    ...readNavigationActions(),
  ]);
  const endOfMessages = useRef(null);
  const voiceOutputRef = useRef(voiceOutput);
  const previousVoiceOutputRef = useRef(voiceOutput);
  const recognitionRef = useRef(null);
  const recognitionTranscriptRef = useRef("");
  const historyHydratedRef = useRef(false);
  const suggestions = [
    "Explain what I am seeing right now",
    "Which slider changes this the most?",
    "Real-world space mission example",
  ];

  useEffect(() => {
    if (open) endOfMessages.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading, open]);

  useEffect(() => {
    if (!historyLoaded || historyHydratedRef.current) return;
    historyHydratedRef.current = true;
    const savedMessages = chatHistory.map((message) => ({ role: message.role, text: message.content }));
    setMessages(savedMessages.length
      ? savedMessages
      : [{ role: "assistant", text: "Hi, I’m your Physics Co-Pilot. Ask me about the live simulation or try one of the prompts below." }, ...readNavigationActions()]);
  }, [chatHistory, historyLoaded]);

  useEffect(() => {
    const onSpeechStatus = (event) => {
      const status = event.detail;
      setIsSpeaking(status === "speaking" || status === "paused");
      setIsPaused(status === "paused");
    };
    window.addEventListener("aether-speech-status", onSpeechStatus);
    return () => window.removeEventListener("aether-speech-status", onSpeechStatus);
  }, []);

  useEffect(() => {
    voiceOutputRef.current = voiceOutput;
    if (previousVoiceOutputRef.current && !voiceOutput) stopSpeaking();
    previousVoiceOutputRef.current = voiceOutput;
  }, [voiceOutput]);

  useEffect(() => () => {
    if (recognitionRef.current) {
      recognitionRef.current.onend = null;
      recognitionRef.current.stop();
    }
  }, []);

  const handleVoiceCommand = (transcript) => {
    const spoken = transcript.trim().toLowerCase();
    const pauseCommand = /\b(pause|stop speaking)\b|रोकिए|रोकें|बोलना बंद|विराम/.test(spoken);
    if (pauseCommand) {
      if (/stop speaking|बोलना बंद/.test(spoken)) {
        stopSpeaking();
        setMessages((current) => [...current, { role: "assistant", text: "Speech stopped." }]);
      } else if (window.speechSynthesis?.speaking) {
        window.speechSynthesis.pause();
        publishSpeechStatus("paused");
        setMessages((current) => [...current, { role: "assistant", text: "Speech paused. Use Resume to continue." }]);
      } else {
        setMessages((current) => [...current, { role: "assistant", text: "There is no speech playing to pause." }]);
      }
      return true;
    }

    const commands = [
      { route: "/", aliases: ["satellite", "satellites", "orbit", "उपग्रह", "कक्षा"], labels: { "en-US": "Live Satellites", "hi-IN": "उपग्रह टेलीमेट्री", "es-ES": "Satélites en directo", "fr-FR": "Satellites en direct" } },
      { route: "/blackhole", aliases: ["black hole", "blackhole", "lensing", "ब्लैक होल", "काला छिद्र"], labels: { "en-US": "Black Hole Lensing", "hi-IN": "ब्लैक होल लेंसिंग", "es-ES": "Lentes de agujeros negros", "fr-FR": "Lentille de trou noir" } },
      { route: "/three-body", aliases: ["three body", "three-body", "lagrange", "तीन पिंड", "लैग्रेंज"], labels: { "en-US": "Three-Body Orbits", "hi-IN": "तीन-पिंड कक्षाएँ", "es-ES": "Órbitas de tres cuerpos", "fr-FR": "Orbites à trois corps" } },
      { route: "/plasma", aliases: ["plasma", "aurora", "solar wind", "प्लाज्मा", "प्लाज़्मा", "अरोरा", "सौर हवा"], labels: { "en-US": "Space Plasma", "hi-IN": "अंतरिक्ष प्लाज़्मा", "es-ES": "Plasma espacial", "fr-FR": "Plasma spatial" } },
    ];
    const navigationIntent = /^(go to|open|switch to|navigate to|show|take me to)\b/.test(spoken)
      || /^(खोलो|दिखाओ|जाओ|ले चलो)/.test(spoken);
    const commandText = spoken
      .replace(/^(go to|open|switch to|navigate to|show|take me to)\s*/, "")
      .replace(/^(खोलो|दिखाओ|जाओ|ले चलो)\s*/, "");
    const command = commands.find(({ aliases }) =>
      aliases.some((alias) => commandText === alias || (navigationIntent && commandText.includes(alias))),
    );
    if (!command) return false;

    const confirmations = {
      "en-US": `Switching to ${command.labels["en-US"]}.`,
      "hi-IN": `अब ${command.labels["hi-IN"]} पेज पर जा रही हूँ।`,
      "es-ES": `Abriendo ${command.labels["es-ES"]}.`,
      "fr-FR": `Ouverture : ${command.labels["fr-FR"]}.`,
    };
    const confirmation = confirmations[language] ?? confirmations["en-US"];
    const action = { role: "assistant", text: confirmation, action: true };
    setMessages((current) => [...current, action]);
    try {
      window.sessionStorage.setItem(
        AI_NAVIGATION_LOG_KEY,
        JSON.stringify([...readNavigationActions(), action].slice(-8)),
      );
      window.sessionStorage.setItem(AI_DRAWER_OPEN_KEY, "true");
    } catch {
      // The current drawer still logs the action if session storage is unavailable.
    }
    speakText(confirmation, language);
    navigate(command.route);
    return true;
  };

  const sendQuestion = async (suggestedQuestion = question) => {
    const text = suggestedQuestion.trim();
    if (!text || loading) return;
    setMessages((current) => [...current, { role: "user", text }]);
    setQuestion("");
    setLoading(true);
    try {
      const response = await axios.post(`${API}/ai/ask`, {
        question: text,
        page,
        telemetry,
        language,
      });
      const answer = response.data.answer;
      setMessages((current) => [
        ...current,
        { role: "assistant", text: answer, mode: response.data.mode },
      ]);
      recordChatTurn([
        { role: "user", content: text, page, language },
        { role: "assistant", content: answer, page, language },
      ]);
      if (voiceOutputRef.current) speakText(answer, language);
    } catch {
      const fallbackText = "I can’t reach the lab server right now. Check that the Python backend is running, then try again.";
      setMessages((current) => [
        ...current,
        { role: "assistant", text: fallbackText, mode: "fallback" },
      ]);
      if (voiceOutputRef.current) speakText(fallbackText, language);
    } finally {
      setLoading(false);
    }
  };

  const startVoiceCapture = () => {
    if (window.speechSynthesis?.speaking || window.speechSynthesis?.paused) stopSpeaking();
    if (listening) {
      recognitionRef.current?.stop();
      return;
    }
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) {
      setSpeechError("Speech recognition is not available in this browser.");
      return;
    }
    setSpeechError("");
    recognitionTranscriptRef.current = "";
    setQuestion("");
    const recognition = new Recognition();
    recognition.lang = language;
    recognition.continuous = false;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;
    recognition.onstart = () => setListening(true);
    recognition.onresult = (event) => {
      let transcript = "";
      for (let index = 0; index < event.results.length; index += 1) {
        transcript += event.results[index][0]?.transcript ?? "";
      }
      transcript = transcript.trim();
      recognitionTranscriptRef.current = transcript;
      setQuestion(transcript);
    };
    recognition.onerror = (event) => {
      if (event.error === "not-allowed" || event.error === "no-speech") recognitionTranscriptRef.current = "";
      setSpeechError(event.error === "not-allowed"
        ? "Microphone access was blocked. Allow it in your browser settings to use push-to-talk."
        : event.error === "no-speech"
          ? "I didn’t hear speech. Try again when you’re ready."
          : "I couldn’t hear that clearly. Please try again.");
    };
    recognition.onend = () => {
      setListening(false);
      recognitionRef.current = null;
      const transcript = recognitionTranscriptRef.current.trim();
      recognitionTranscriptRef.current = "";
      if (transcript && !handleVoiceCommand(transcript)) void sendQuestion(transcript);
    };
    recognitionRef.current = recognition;
    try {
      recognition.start();
    } catch {
      setSpeechError("The microphone could not start. Please try again.");
      setListening(false);
      recognitionRef.current = null;
    }
  };

  const setDrawerOpen = (nextOpen) => {
    setOpen(nextOpen);
    if (!nextOpen) recognitionRef.current?.stop();
    try { window.sessionStorage.setItem(AI_DRAWER_OPEN_KEY, String(nextOpen)); } catch {}
  };

  const toggleVoiceOutput = () => {
    setVoiceOutput((current) => {
      const next = !current;
      try { window.sessionStorage.setItem(AI_VOICE_OUTPUT_KEY, String(next)); } catch {}
      return next;
    });
  };

  const changeLanguage = (nextLanguage) => {
    setLanguage(nextLanguage);
    try { window.sessionStorage.setItem(AI_LANGUAGE_KEY, nextLanguage); } catch {}
  };

  const clearHistory = async () => {
    const cleared = await clearChatHistory();
    if (cleared) setMessages([{ role: "assistant", text: "Chat history cleared. Ask me about the live simulation whenever you’re ready." }]);
  };

  const togglePauseSpeech = () => {
    const synthesis = window.speechSynthesis;
    if (!synthesis) return;
    if (isPaused || synthesis.paused) {
      synthesis.resume();
      setIsPaused(false);
      if (synthesis.speaking) setIsSpeaking(true);
    } else if (synthesis.speaking) {
      synthesis.pause();
      setIsPaused(true);
      setIsSpeaking(true);
    }
  };

  useEffect(() => {
    const startProjectOverview = () => {
      const overviewByLanguage = {
        "en-US": "Welcome to AETHER, your hands-on space physics lab. Track satellites around Earth, explore how black holes bend light, test spacecraft paths between two worlds, and watch charged particles move through Earth's magnetic field. Change a control to see how gravity, motion, and magnetism shape each result.",
        "hi-IN": "AETHER में आपका स्वागत है, यह अंतरिक्ष भौतिकी को समझने की आपकी प्रयोगशाला है। पृथ्वी के चारों ओर उपग्रहों को देखें, जानें कि ब्लैक होल प्रकाश को कैसे मोड़ते हैं, दो खगोलीय पिंडों के बीच अंतरिक्ष यान की कक्षाएँ जाँचें, और पृथ्वी के चुंबकीय क्षेत्र में आवेशित कणों की गति देखें। नियंत्रण बदलकर समझें कि गुरुत्वाकर्षण, गति और चुंबकत्व परिणामों को कैसे बदलते हैं।",
        "es-ES": "Te damos la bienvenida a AETHER, un laboratorio interactivo de física espacial. Sigue satélites alrededor de la Tierra, explora cómo los agujeros negros curvan la luz, prueba rutas de naves entre dos mundos y observa partículas cargadas en el campo magnético terrestre. Cambia un control para ver cómo la gravedad, el movimiento y el magnetismo afectan cada resultado.",
        "fr-FR": "Bienvenue dans AETHER, un laboratoire interactif de physique spatiale. Suivez des satellites autour de la Terre, découvrez comment les trous noirs dévient la lumière, testez les trajectoires d’un engin entre deux astres et observez les particules chargées dans le champ magnétique terrestre. Modifiez un réglage pour voir comment la gravité, le mouvement et le magnétisme influencent chaque résultat.",
      };
      const overview = overviewByLanguage[language] ?? overviewByLanguage["en-US"];
      setDrawerOpen(true);
      setMessages((current) => [...current, { role: "assistant", text: overview, action: true }]);
      speakText(overview, language);
    };
    window.addEventListener("aether-project-voice-overview", startProjectOverview);
    return () => window.removeEventListener("aether-project-voice-overview", startProjectOverview);
  }, [language]);

  return createPortal(
    <div className="ai-copilot-root">
      {open && (
        <section className="ai-copilot-drawer hud-panel" role="dialog" aria-label="AI Physics Co-Pilot chat">
          <header className="ai-copilot-header">
            <div className="ai-copilot-title-row">
              <div className="ai-copilot-avatar" aria-hidden="true">✦</div>
              <div className="ai-copilot-heading"><strong>AI Physics Co-Pilot</strong><span>{page} · live context connected</span></div>
              <button
                type="button"
                className="ai-voice-mute-toggle"
                onClick={toggleVoiceOutput}
                aria-label={voiceOutput ? "Mute voice responses" : "Unmute voice responses"}
                aria-pressed={voiceOutput}
                title={voiceOutput ? "Mute voice responses" : "Unmute voice responses"}
              >
                {voiceOutput ? <Volume2 size={16} strokeWidth={1.8} /> : <VolumeX size={16} strokeWidth={1.8} />}
              </button>
              <button type="button" className="ai-clear-history" onClick={clearHistory} aria-label="Clear chat history" title="Clear chat history">
                <Trash2 size={15} />
              </button>
              <button type="button" className="ai-copilot-close" onClick={() => setDrawerOpen(false)} aria-label="Close chat">×</button>
            </div>
            <div className="ai-copilot-voice-controls">
              <label className="ai-language-picker">
                <Languages size={15} aria-hidden="true" />
                <select value={language} onChange={(event) => changeLanguage(event.target.value)} aria-label="Assistant speech language" title="Assistant speech language">
                  <option value="en-US">English</option>
                  <option value="hi-IN">हिन्दी</option>
                  <option value="es-ES">Español</option>
                  <option value="fr-FR">Français</option>
                </select>
              </label>
            </div>
          </header>
          <div className="ai-copilot-suggestions" aria-label="Suggested questions">
            {suggestions.map((suggestion) => (
              <button key={suggestion} type="button" disabled={loading} onClick={() => sendQuestion(suggestion)}>{suggestion}</button>
            ))}
          </div>
          <div className="ai-copilot-messages" aria-live="polite">
            {messages.map((message, index) => (
              <div className={`ai-copilot-message ${message.role}${message.action ? " action" : ""}`} key={`${message.role}-${index}`}>
                <p>{message.text}</p>
                {message.mode === "fallback" && <small>Offline field note · based on current telemetry</small>}
              </div>
            ))}
            {loading && <div className="ai-copilot-thinking" role="status"><i /> Thinking…</div>}
            {speechError && <p className="ai-speech-error" role="status">{speechError}</p>}
            <div ref={endOfMessages} />
          </div>
          <form className="ai-copilot-input" onSubmit={(event) => { event.preventDefault(); sendQuestion(); }}>
            <input
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              placeholder="Ask about this simulation…"
              aria-label="Ask the Physics Co-Pilot"
              maxLength={2000}
            />
            <button
              type="button"
              className={`ai-composer-mic${listening ? " listening" : ""}`}
              onClick={startVoiceCapture}
              aria-label={listening ? "Stop listening" : "Start voice input"}
              title={listening ? "Stop listening" : "Start voice input"}
              aria-pressed={listening}
            >
              {listening ? <Square size={13} fill="currentColor" /> : <Mic size={16} />}
            </button>
            <button
              type="button"
              className={`ai-speech-pause-toggle${isPaused ? " paused" : ""}`}
              onClick={togglePauseSpeech}
              disabled={!isSpeaking}
              aria-label={isPaused ? "Resume speech" : "Pause speech"}
              aria-pressed={isPaused}
              title={isPaused ? "Resume speech" : "Pause speech"}
            >
              {isPaused ? <Play size={16} /> : <Pause size={16} />}
            </button>
            <button type="submit" disabled={loading || !question.trim()} aria-label="Send question">↑</button>
          </form>
        </section>
      )}
      <button
        className={`ai-copilot-launcher${open ? " open" : ""}`}
        type="button"
        aria-expanded={open}
        onClick={() => setDrawerOpen(!open)}
      >
        <span aria-hidden="true">✨</span> AI Physics Co-Pilot
      </button>
    </div>,
    document.body,
  );
}

function PhysicsTabs({ telemetry, equations, solver, constants }) {
  const [activeTab, setActiveTab] = useState("telemetry");
  const [activeSection, setActiveSection] = useState("equations");
  const physicsSections = [
    { id: "equations", label: "Governing Equations", content: equations },
    { id: "solver", label: "Numerical Solver", content: solver },
    { id: "constants", label: "Constants & Parameters", content: constants },
  ];
  const activePhysicsSection = physicsSections.find(
    (section) => section.id === activeSection,
  );

  return (
    <aside className="mission-telemetry-drawer physics-tabs-drawer hud-panel">
      <div
        className="physics-primary-tabs"
        role="tablist"
        aria-label="Simulation information"
      >
        <button
          id="live-telemetry-tab"
          className="physics-primary-tab"
          type="button"
          role="tab"
          aria-selected={activeTab === "telemetry"}
          aria-controls="physics-primary-panel"
          onClick={() => setActiveTab("telemetry")}
        >
          📊 Live Telemetry
        </button>
        <button
          id="physics-equations-tab"
          className="physics-primary-tab"
          type="button"
          role="tab"
          aria-selected={activeTab === "physics"}
          aria-controls="physics-primary-panel"
          onClick={() => setActiveTab("physics")}
        >
          📐 Physics &amp; Equations
        </button>
      </div>
      <section
        id="physics-primary-panel"
        key={activeTab}
        className="physics-primary-panel"
        role="tabpanel"
        aria-labelledby={
          activeTab === "telemetry" ? "live-telemetry-tab" : "physics-equations-tab"
        }
        tabIndex={0}
      >
        {activeTab === "telemetry" ? (
          telemetry
        ) : (
          <>
            <div
              className="physics-subtabs"
              role="tablist"
              aria-label="Physics details"
            >
              {physicsSections.map((section) => (
                <button
                  key={section.id}
                  id={`physics-${section.id}-tab`}
                  className="physics-subtab"
                  type="button"
                  role="tab"
                  aria-selected={activeSection === section.id}
                  aria-controls="physics-subpanel"
                  onClick={() => setActiveSection(section.id)}
                >
                  {section.label}
                </button>
              ))}
            </div>
            <div
              id="physics-subpanel"
              key={activeSection}
              className="physics-subpanel"
              role="tabpanel"
              aria-labelledby={`physics-${activeSection}-tab`}
              tabIndex={0}
            >
              {activePhysicsSection?.content}
            </div>
          </>
        )}
      </section>
    </aside>
  );
}

function csvCell(value) {
  const text = value == null ? "" : String(value);
  const safeText = typeof value === "string" && /^[=+\-@\t\r]/.test(text)
    ? `'${text}`
    : text;
  return /[",\r\n]/.test(safeText)
    ? `"${safeText.replaceAll('"', '""')}"`
    : safeText;
}

function downloadCsv(filename, headers, rows) {
  const csv = [headers, ...rows]
    .map((row) => row.map(csvCell).join(","))
    .join("\r\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

function CsvDownloadButton({ filename, headers, rows, downloaded, onDownloaded }) {
  return (
    <button
      className={`lab-action-button${downloaded ? " csv-downloaded" : ""}`}
      type="button"
      disabled={rows.length === 0}
      onClick={() => {
        downloadCsv(filename, headers, rows);
        onDownloaded();
      }}
    >
      {downloaded ? <><span aria-hidden="true">✓</span> CSV Downloaded</> : "Download CSV Data"}
    </button>
  );
}

function GhostOrbitButton({ active, disabled, onClick, amber = false, className = "" }) {
  return (
    <button
      className={`lab-action-button${active ? " ghost-active" : ""}${amber ? " ghost-amber" : ""}${className ? ` ${className}` : ""}`}
      type="button"
      aria-pressed={active}
      disabled={disabled}
      onClick={onClick}
    >
      {active ? "Clear Ghost Orbit" : "Freeze Ghost Orbit"}
    </button>
  );
}

function PulsingSatelliteMarker({ position }) {
  const marker = useRef(null);

  useFrame(({ clock }) => {
    if (marker.current) {
      marker.current.scale.setScalar(1 + 0.3 * Math.sin(clock.elapsedTime * 4));
    }
  });

  return (
    <mesh ref={marker} position={position}>
      <sphereGeometry args={[0.07, 20, 20]} />
      <meshBasicMaterial color="#facc15" toneMapped={false} />
    </mesh>
  );
}

function splitGroundTrackAtDateLine(points) {
  const segments = [];
  let segment = [];

  points.forEach((point, index) => {
    if (
      index > 0 &&
      Math.abs(point.longitude_deg - points[index - 1].longitude_deg) > 180
    ) {
      if (segment.length > 1) segments.push(segment);
      segment = [point];
    } else {
      segment.push(point);
    }
  });

  if (segment.length > 1) segments.push(segment);
  return segments;
}

function groundMapX(longitude) {
  return 36 + ((longitude + 180) / 360) * 648;
}

function groundMapY(latitude) {
  return 20 + ((90 - latitude) / 180) * 260;
}

function getPhotonSpherePath(progradeRadius, retrogradeRadius) {
  return Array.from({ length: 181 }, (_, index) => {
    const angle = (2 * Math.PI * index) / 180;
    const radius =
      progradeRadius +
      ((retrogradeRadius - progradeRadius) * (1 + Math.cos(angle))) / 2;
    return `${index === 0 ? "M" : "L"}${radius * Math.cos(angle)},${radius * Math.sin(angle)}`;
  }).join(" ");
}

function SatellitesPage() {
  const [sats, setSats] = useState([]);
  const [group, setGroup] = useState("stations");
  const [conjunction, setConjunction] = useState(null);
  const [selectedSatelliteName, setSelectedSatelliteName] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    const refreshSatellites = () => {
      axios
        .get(`${API}/satellites?group=${group}`)
        .then((response) => {
          if (!active) return;
          const satellites = response.data.satellites;
          setSats(satellites);
          setConjunction(response.data.conjunction);
          setError("");
          setLoading(false);
          setSelectedSatelliteName((currentName) =>
            satellites.some((satellite) => satellite.name === currentName)
              ? currentName
              : satellites[0]?.name ?? "",
          );
        })
        .catch((requestError) => {
          if (active) {
            setError(getApiErrorMessage("Unable to load satellite telemetry", requestError));
            setLoading(false);
          }
        });
    };

    refreshSatellites();
    const intervalId = window.setInterval(refreshSatellites, 30_000);
    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, [group]);

  const selectedSatellite = sats.find(
    (satellite) => satellite.name === selectedSatelliteName,
  );
  return (
    <div className="satellite-page">
      <div className="satellite-visualization">
        <div className="telemetry-panel hud-panel">
          <h3>Orbital Telemetry</h3>
          <p className="page-subtitle">Track satellites, ground paths, and close approaches.</p>
          <label className="satellite-group-select">
            Satellite group
            <select
              value={group}
              onChange={(event) => {
                setError("");
                setLoading(true);
                setSats([]);
                setConjunction(null);
                setSelectedSatelliteName("");
                setGroup(event.target.value);
              }}
            >
              <option value="stations">Space stations</option>
              <option value="gps-ops">GPS operational</option>
              <option value="weather">Weather</option>
              <option value="starlink">Starlink</option>
            </select>
          </label>
          <p>Active satellites tracked: {sats.length}</p>
          {loading && <LoadingIndicator message="Loading satellite telemetry..." />}
          {sats.map((satellite, index) => (
            <button
              className={`satellite-select${satellite.name === selectedSatelliteName ? " selected" : ""}`}
              type="button"
              key={`${satellite.name}-${index}`}
              aria-pressed={satellite.name === selectedSatelliteName}
              onClick={() => setSelectedSatelliteName(satellite.name)}
            >
              {satellite.name}
            </button>
          ))}
          <ApiError message={error} />
        </div>
        {selectedSatellite && (
          <PhysicsTabs
            telemetry={
              <>
                <h3>{selectedSatellite.name}</h3>
                {selectedSatellite.telemetry ? (
                  <>
                    <p className="telemetry-caption">Current orbital telemetry</p>
                    <dl className="telemetry-metrics">
                      <div>
                        <dt>Altitude</dt>
                        <dd>{selectedSatellite.telemetry.altitude_km.toFixed(1)} km</dd>
                      </div>
                      <div>
                        <dt>Orbital speed</dt>
                        <dd>{selectedSatellite.telemetry.speed_km_s.toFixed(2)} km/s</dd>
                      </div>
                      <div>
                        <dt>Inclination</dt>
                        <dd>{selectedSatellite.telemetry.inclination_deg.toFixed(2)}°</dd>
                      </div>
                      <div>
                        <dt>Latitude</dt>
                        <dd>{selectedSatellite.telemetry.latitude_deg.toFixed(2)}°</dd>
                      </div>
                      <div>
                        <dt>Longitude</dt>
                        <dd>{selectedSatellite.telemetry.longitude_deg.toFixed(2)}°</dd>
                      </div>
                    </dl>
                    {conjunction && (
                      <div className="conjunction-alert" role="status">
                        <strong>Conjunction / Closest Approach</strong>
                        <span>{conjunction.satellite_names.join(" + ")}</span>
                        <span>
                          {conjunction.distance_km.toFixed(1)} km in{" "}
                          {conjunction.minutes_from_now} min
                        </span>
                        <small>
                          Minimum sampled separation across the ~90-minute
                          propagation window (5-minute steps).
                        </small>
                      </div>
                    )}
                  </>
                ) : (
                  <ApiError message="Telemetry is unavailable for this satellite." />
                )}
              </>
            }
            equations={
              <>
                <h4>SGP4 State Propagation</h4>
                <p>
                  A parsed TLE is propagated to a position and velocity in the
                  TEME reference frame, then converted to Earth-fixed coordinates
                  for the ground track.
                </p>
                <code className="physics-equation">
                  TLE + t → SGP4 → (r<sub>TEME</sub>, v<sub>TEME</sub>)
                </code>
                <p>
                  Geodetic latitude and longitude are derived from the transformed
                  position using the WGS84 Earth model.
                </p>
              </>
            }
            solver={
              <>
                <h4>Numerical Solver · SGP4</h4>
                <p>
                  SGP4 propagates the satellite's mean orbital elements from its
                  TLE and epoch. The backend samples 19 points from the current
                  epoch through a 90-minute window at five-minute intervals.
                </p>
                <p>
                  The two leading tracks are compared at corresponding sample
                  times for a minimum-separation estimate. Catalog requests use
                  short timeouts and cached results to keep group switching
                  responsive.
                </p>
              </>
            }
            constants={
              <>
                <h4>Earth Reference Parameters</h4>
                <dl className="physics-constants">
                  <div><dt>Mean Earth radius</dt><dd>6,371 km</dd></div>
                  <div><dt>WGS84 equatorial radius</dt><dd>6,378.137 km</dd></div>
                  <div><dt>WGS84 flattening</dt><dd>1 / 298.257223563</dd></div>
                  <div><dt>Orbit samples</dt><dd>19 · 5-minute spacing</dd></div>
                  <div><dt>Maximum tracked objects</dt><dd>8 satellites</dd></div>
                </dl>
              </>
            }
          />
        )}
        <div className="satellite-canvas">
          <Canvas camera={{ position: [0, 2, 6] }}>
            <ambientLight intensity={0.6} />
            <pointLight position={[10, 10, 10]} />
            <Stars />
            <Sphere args={[2, 32, 32]}>
              <meshStandardMaterial color="#1d4ed8" wireframe />
            </Sphere>
            {sats.map((satellite, index) => {
              const isSelected = satellite.name === selectedSatelliteName;
              return (
                <group key={`${satellite.name}-${index}`}>
                  <Line
                    points={satellite.orbit.map((point) => [point.x, point.y, point.z])}
                    color={isSelected ? "#facc15" : "#38bdf8"}
                    lineWidth={isSelected ? 2.5 : 1.5}
                  />
                  {isSelected ? (
                    <PulsingSatelliteMarker
                      position={[
                        satellite.current.x,
                        satellite.current.y,
                        satellite.current.z,
                      ]}
                    />
                  ) : (
                    <mesh
                      position={[
                        satellite.current.x,
                        satellite.current.y,
                        satellite.current.z,
                      ]}
                    >
                      <sphereGeometry args={[0.05, 16, 16]} />
                      <meshBasicMaterial color="#38bdf8" />
                    </mesh>
                  )}
                </group>
              );
            })}
            <OrbitControls />
          </Canvas>
        </div>
      </div>
      <section className="ground-track-card hud-panel" aria-labelledby="ground-track-title">
        <div className="ground-track-heading">
          <div>
            <h3 id="ground-track-title">2D Ground Track</h3>
            <p>
              {selectedSatellite
                ? `${selectedSatellite.name} · predicted path with current position`
                : "Select a satellite to view its ground track."}
            </p>
          </div>
          <div className="ground-track-legend">
            <span><i className="ground-track-legend-dot selected" /> Selected position</span>
            <span><i className="ground-track-legend-dot other" /> Other satellites</span>
          </div>
        </div>
        <svg
          className="ground-track-map"
          viewBox="0 0 720 300"
          role="img"
          aria-label="Satellite ground tracks plotted by longitude and latitude"
        >
          <rect x="36" y="20" width="648" height="260" rx="8" className="map-ocean" />
          {[-60, -30, 0, 30, 60].map((latitude) => (
            <line
              key={`lat-${latitude}`}
              x1="36"
              x2="684"
              y1={groundMapY(latitude)}
              y2={groundMapY(latitude)}
              className="map-graticule"
            />
          ))}
          {[-120, -60, 0, 60, 120].map((longitude) => (
            <line
              key={`lon-${longitude}`}
              x1={groundMapX(longitude)}
              x2={groundMapX(longitude)}
              y1="20"
              y2="280"
              className="map-graticule"
            />
          ))}
          {sats.map((satellite, index) => {
            const isSelected = satellite.name === selectedSatelliteName;
            const segments = splitGroundTrackAtDateLine(satellite.ground_track ?? []);
            return (
              <g key={`track-${satellite.name}-${index}`}>
                {segments.map((segment, segmentIndex) => (
                  <polyline
                    key={`segment-${segmentIndex}`}
                    points={segment
                      .map(
                        (point) =>
                          `${groundMapX(point.longitude_deg)},${groundMapY(point.latitude_deg)}`,
                      )
                      .join(" ")}
                    className={isSelected ? "ground-track-path selected" : "ground-track-path"}
                  />
                ))}
                <circle
                  cx={groundMapX(satellite.telemetry.longitude_deg)}
                  cy={groundMapY(satellite.telemetry.latitude_deg)}
                  r={isSelected ? 5 : 3}
                  className={isSelected ? "ground-track-marker selected" : "ground-track-marker"}
                />
              </g>
            );
          })}
        </svg>
        <div className="ground-track-axis-labels" aria-hidden="true">
          <span>180°W</span><span>90°W</span><span>0°</span><span>90°E</span><span>180°E</span>
        </div>
      </section>
      <AICoPilot
        page="Live Satellites"
        telemetry={{
          group,
          tracked_satellites: sats.length,
          selected_satellite: selectedSatellite?.name ?? null,
          ...(selectedSatellite?.telemetry ?? {}),
          conjunction_distance_km: conjunction?.distance_km ?? null,
          conjunction_minutes: conjunction?.minutes_from_now ?? null,
        }}
      />
    </div>
  );
}

function BlackHolePage() {
  const [mass, setMass] = useState(1.0);
  const [density, setDensity] = useState(22);
  const [spin, setSpin] = useState(0.0);
  const [probeRadius, setProbeRadius] = useState(1.5);
  const [data, setData] = useState({
    rs: 0.4,
    event_horizon: 0.4,
    photon_sphere: 0.6,
    photon_sphere_prograde: 0.6,
    photon_sphere_retrograde: 0.6,
    isco_radius: 1.2,
    rays: [],
    total_rays: 22,
    captured_count: 0,
    deflected_count: 22,
    captured_percentage: 0,
    deflected_percentage: 100,
    spin: 0,
  });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const timeDilationFactor = Math.sqrt(Math.max(0, 1 - 1 / probeRadius));
  const earthSecondsPerLocalSecond = 1 / timeDilationFactor;
  const photonSpherePath = getPhotonSpherePath(
    data.photon_sphere_prograde,
    data.photon_sphere_retrograde,
  );
  useEffect(() => {
    let active = true;
    axios
      .get(`${API}/blackhole?mass=${mass}&density=${density}&spin=${spin}`)
      .then((response) => {
        if (active) {
          setData(response.data);
          setLoading(false);
        }
      })
      .catch((requestError) => {
        if (active) {
          setError(getApiErrorMessage("Unable to load black hole simulation", requestError));
          setLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [mass, density, spin]);

  return (
    <main className="visualization-page mission-page blackhole-page">
      <h3>Black Hole Lensing <span className="page-subtitle">See how a spinning black hole bends nearby light.</span></h3>
      <div className="blackhole-controls">
        <label className="blackhole-slider">
          <span>Black Hole Mass: {mass.toFixed(1)} M☉</span>
          <input
            type="range"
            min="0.5"
            max="2.5"
            step="0.1"
            value={mass}
            onChange={(event) => {
              setError("");
              setLoading(true);
              setMass(Number(event.target.value));
            }}
          />
        </label>
        <label className="blackhole-slider">
          <span>Photon Beam Width / Density: {density} rays</span>
          <input
            type="range"
            min="10"
            max="80"
            step="2"
            value={density}
            onChange={(event) => {
              setError("");
              setLoading(true);
              setDensity(Number(event.target.value));
            }}
          />
        </label>
        <label className="blackhole-slider">
          <span>Black Hole Spin (a/M): {spin.toFixed(2)}</span>
          <input
            type="range"
            min="0"
            max="0.99"
            step="0.01"
            value={spin}
            onChange={(event) => {
              setError("");
              setLoading(true);
              setSpin(Number(event.target.value));
            }}
          />
        </label>
        <label className="blackhole-slider">
          <span>Probe Radius (r / rₛ): {probeRadius.toFixed(2)}</span>
          <input
            type="range"
            min="1.01"
            max="10"
            step="0.01"
            value={probeRadius}
            onChange={(event) => setProbeRadius(Number(event.target.value))}
          />
        </label>
      </div>
      {loading && <LoadingIndicator message="Tracing photon geodesics..." />}
      <ApiError message={error} />
      <PhysicsTabs
        telemetry={
          <>
            <h4>Live Relativistic Telemetry</h4>
            <dl className="blackhole-metrics" aria-live="polite">
              <div>
                <dt>Schwarzschild radius (rₛ)</dt>
                <dd>{data.rs.toFixed(3)} units</dd>
              </div>
              <div>
                <dt>Kerr event horizon</dt>
                <dd>{data.event_horizon.toFixed(3)} units</dd>
              </div>
              <div>
                <dt>Prograde photon sphere</dt>
                <dd>{data.photon_sphere_prograde.toFixed(3)} units</dd>
              </div>
              <div>
                <dt>Retrograde photon sphere</dt>
                <dd>{data.photon_sphere_retrograde.toFixed(3)} units</dd>
              </div>
              <div>
                <dt>Prograde ISCO</dt>
                <dd>{data.isco_radius.toFixed(3)} units</dd>
              </div>
              <div>
                <dt>Captured rays</dt>
                <dd>
                  {data.captured_percentage.toFixed(1)}%
                  <span>{data.captured_count} of {data.total_rays}</span>
                </dd>
              </div>
              <div>
                <dt>Deflected rays</dt>
                <dd>
                  {data.deflected_percentage.toFixed(1)}%
                  <span>{data.deflected_count} of {data.total_rays}</span>
                </dd>
              </div>
            </dl>
            <div className="time-dilation-metrics" aria-live="polite">
              <strong>Gravitational Time Dilation</strong>
              <span>
                At {probeRadius.toFixed(2)} rₛ, factor ={" "}
                {timeDilationFactor.toFixed(4)}
              </span>
              <span>
                {earthSecondsPerLocalSecond.toFixed(2)} seconds pass on Earth per
                1 second near the black hole.
              </span>
            </div>
          </>
        }
        equations={
          <>
            <h4>Kerr Null Geodesic</h4>
            <p>Equatorial photon paths use the Kerr radial potential:</p>
            <code className="physics-equation">
              R(r) = [r² + a² − ab]² − Δ(b − a)²
            </code>
            <code className="physics-equation">
              Δ = r² − 2Mr + a²
            </code>
            <p>
              The spin separates the prograde and retrograde photon spheres and
              shifts the innermost stable circular orbit.
            </p>
            <code className="physics-equation">
              α = √(1 − rₛ/r), &nbsp; dt/dτ = 1/α
            </code>
            <p>
              The time-dilation display uses the Schwarzschild static-observer
              approximation, even when the geodesic model has non-zero spin.
            </p>
          </>
        }
        solver={
          <>
            <h4>Numerical Solver · Null Geodesic ODE</h4>
            <p>
              SciPy integrates the radial and azimuthal geodesic equations for
              each impact parameter. Turning points and capture conditions
              determine whether a ray returns outward or crosses the horizon.
            </p>
            <p>
              The photon-beam density control sets the number of impact
              parameters sampled; captured and deflected percentages are
              calculated from the resulting ray set.
            </p>
          </>
        }
        constants={
          <>
            <h4>Simulation Parameters</h4>
            <dl className="physics-constants">
              <div><dt>Scaled Schwarzschild radius</dt><dd>rₛ = 0.4 × mass</dd></div>
              <div><dt>Kerr mass length</dt><dd>M = rₛ / 2</dd></div>
              <div><dt>Dimensionless spin</dt><dd>0 ≤ a/M ≤ 0.99</dd></div>
              <div><dt>Ray density</dt><dd>10–80 rays</dd></div>
              <div><dt>Probe radius</dt><dd>1.01–10 rₛ</dd></div>
            </dl>
          </>
        }
      />
      <div className="chart-container">
        <svg
          className="simulation-chart"
          viewBox="-8 -5 16 10"
          role="img"
          aria-label="Black hole gravitational lensing simulation"
        >
          <defs>
            <filter id="glow" x="-50%" y="-50%" width="200%" height="200%">
              <feGaussianBlur stdDeviation="0.09" result="softGlow" />
              <feMerge>
                <feMergeNode in="softGlow" />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
            <linearGradient id="accretion-disk-gradient" x1="0" y1="0.5" x2="1" y2="0.5">
              <stop offset="0%" stopColor="#eff6ff" stopOpacity="1" />
              <stop offset="22%" stopColor="#60a5fa" stopOpacity="0.95" />
              <stop offset="48%" stopColor="#2563eb" stopOpacity="0.76" />
              <stop offset="66%" stopColor="#7f1d1d" stopOpacity="0.62" />
              <stop offset="100%" stopColor="#450a0a" stopOpacity="0.78" />
            </linearGradient>
            <filter id="accretion-disk-glow">
              <feGaussianBlur stdDeviation="0.13" result="blur" />
              <feMerge>
                <feMergeNode in="blur" />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
          </defs>
          <path
            d={photonSpherePath}
            fill="none"
            stroke="#f97316"
            strokeDasharray="0.15"
            strokeWidth="0.05"
            filter="url(#glow)"
          />
          <ellipse
            cx="0"
            cy="0"
            rx={data.photon_sphere * 1.8}
            ry={data.photon_sphere * 0.48}
            fill="none"
            stroke="url(#accretion-disk-gradient)"
            strokeWidth={data.photon_sphere * 0.42}
            filter="url(#glow)"
          />
          <ellipse
            cx="0"
            cy="0"
            rx={data.photon_sphere * 1.8}
            ry={data.photon_sphere * 0.48}
            fill="none"
            stroke="url(#accretion-disk-gradient)"
            strokeWidth={data.photon_sphere * 0.12}
          />
          {data.rays.map((ray, index) => (
            <polyline
              key={index}
              fill="none"
              stroke={ray.captured ? "#ef4444" : "#38bdf8"}
              strokeWidth="0.04"
              filter="url(#glow)"
              points={ray.points.map((point) => `${point.x},${point.y}`).join(" ")}
            />
          ))}
          <circle
            cx="0"
            cy="0"
            r={data.event_horizon}
            fill="#000"
            stroke="#ef4444"
            strokeWidth="0.06"
          />
        </svg>
      </div>
      <div className="disk-legend" aria-label="Accretion disk Doppler colors">
        <span><i className="disk-swatch approaching" /> Approaching / blueshifted</span>
        <span><i className="disk-swatch receding" /> Receding / redshifted</span>
      </div>
      <AICoPilot
        page="Black Hole Lensing"
        telemetry={{
          mass_solar_masses: mass,
          ray_density: density,
          spin_a_over_M: spin,
          probe_radius_in_schwarzschild_radii: probeRadius,
          schwarzschild_radius: data.rs,
          photon_sphere_prograde: data.photon_sphere_prograde,
          photon_sphere_retrograde: data.photon_sphere_retrograde,
          captured_ray_percent: data.captured_percentage,
          deflected_ray_percent: data.deflected_percentage,
          time_dilation_factor: timeDilationFactor,
        }}
      />
    </main>
  );
}

const MASS_SYSTEMS = {
  earthMoon: {
    label: "Earth-Moon",
    mu: 0.01215,
    primary: "Earth",
    secondary: "Moon",
  },
  sunJupiter: {
    label: "Sun-Jupiter",
    mu: 0.00095,
    primary: "Sun",
    secondary: "Jupiter",
  },
  sunEarth: {
    label: "Sun-Earth",
    mu: 0.0000030034896149156,
    primary: "Sun",
    secondary: "Earth",
  },
};

function getPresetInitialState(preset, mu) {
  if (preset === "trojan") {
    return { x0: 0.5 - mu, y0: 0.866, vx0: 0.01, vy0: -0.01 };
  }
  if (preset === "chaotic") {
    return { x0: 0.75, y0: 0, vx0: 0, vy0: 0.48 };
  }
  if (preset === "jwst") {
    return {
      x0: 1.0105008723578779,
      y0: 0,
      vx0: 0,
      vy0: -0.0031952081848895812,
    };
  }
  return { x0: 0.8369, y0: 0, vx0: 0, vy0: 0.12 };
}

function getFineTuneBounds(center, lowerBound, upperBound, step) {
  const min = center + Math.ceil((lowerBound - center) / step) * step;
  const max = center + Math.floor((upperBound - center) / step) * step;
  return { min, max };
}

function ThreeBodyPage() {
  const [preset, setPreset] = useState("halo");
  const [massSystem, setMassSystem] = useState("earthMoon");
  const [initialState, setInitialState] = useState(() =>
    getPresetInitialState("halo", MASS_SYSTEMS.earthMoon.mu),
  );
  const [ghostTrajectory, setGhostTrajectory] = useState(null);
  const [csvDownloaded, setCsvDownloaded] = useState(false);
  const [data, setData] = useState({
    trajectory: [],
    lagrange: [],
    mu: MASS_SYSTEMS.earthMoon.mu,
    jacobi_constant: 0,
    grid_x: [],
    grid_y: [],
    grid_dx: 0,
    grid_dy: 0,
    effective_potential_grid: [],
    forbidden_grid: [],
  });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const system = MASS_SYSTEMS[massSystem];
  const presetInitialState = getPresetInitialState(preset, system.mu);
  const sliderBounds = {
    x0: getFineTuneBounds(presetInitialState.x0, -1.6, 1.6, 0.005),
    y0: getFineTuneBounds(presetInitialState.y0, -1.2, 1.2, 0.005),
    vx0: getFineTuneBounds(presetInitialState.vx0, -0.5, 0.5, 0.005),
    vy0: getFineTuneBounds(presetInitialState.vy0, -0.5, 0.5, 0.005),
  };

  useEffect(() => {
    setCsvDownloaded(false);
    let active = true;
    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => {
      const query = new URLSearchParams({
        preset,
        mu: String(system.mu),
        x0: String(initialState.x0),
        y0: String(initialState.y0),
        vx0: String(initialState.vx0),
        vy0: String(initialState.vy0),
      });
      axios
        .get(`${API}/three-body?${query}`, { signal: controller.signal })
        .then((response) => {
          if (active) {
            setData(response.data);
            setError("");
            setLoading(false);
          }
        })
        .catch((requestError) => {
          if (active) {
            setError(getApiErrorMessage("Unable to load three-body simulation", requestError));
            setLoading(false);
          }
        });
    }, 120);

    return () => {
      active = false;
      window.clearTimeout(timeoutId);
      controller.abort();
    };
  }, [preset, system.mu, initialState.x0, initialState.y0, initialState.vx0, initialState.vy0]);

  const trajectoryPath = data.trajectory
    .map((point, index) => `${index === 0 ? "M" : "L"}${point.x},${point.y}`)
    .join(" ");
  const ghostTrajectoryPath =
    ghostTrajectory
      ?.map((point, index) => `${index === 0 ? "M" : "L"}${point.x},${point.y}`)
      .join(" ") ?? "";
  const threeBodyCsvRows = data.trajectory.map((point, index) => [
    index,
    point.x,
    point.y,
  ]);

  const selectPreset = (nextPreset) => {
    const nextSystem = nextPreset === "jwst" ? "sunEarth" : massSystem;
    const nextInitialState = getPresetInitialState(
      nextPreset,
      MASS_SYSTEMS[nextSystem].mu,
    );
    if (
      preset === nextPreset &&
      massSystem === nextSystem &&
      Object.keys(nextInitialState).every(
        (coordinate) => initialState[coordinate] === nextInitialState[coordinate],
      )
    ) {
      return;
    }
    setError("");
    setLoading(true);
    setMassSystem(nextSystem);
    setPreset(nextPreset);
    setInitialState(nextInitialState);
  };

  const updateInitialState = (coordinate, value) => {
    const numericValue = Number(value);
    if (initialState[coordinate] === numericValue) return;
    setError("");
    setLoading(true);
    setInitialState((current) => ({ ...current, [coordinate]: numericValue }));
  };

  const changeMassSystem = (nextSystem) => {
    const nextPreset = preset === "jwst" && nextSystem !== "sunEarth" ? "halo" : preset;
    setError("");
    setLoading(true);
    setMassSystem(nextSystem);
    setPreset(nextPreset);
    setInitialState(
      getPresetInitialState(nextPreset, MASS_SYSTEMS[nextSystem].mu),
    );
  };

  return (
    <main className="visualization-page mission-page three-body-page">
      <h3>Three-Body Orbits <span className="page-subtitle">Explore spacecraft paths shaped by two large bodies.</span></h3>
      <label className="mass-system-select">
        <span>Mass ratio system</span>
        <select
          value={massSystem}
          onChange={(event) => changeMassSystem(event.target.value)}
        >
          <option value="earthMoon">Earth-Moon: μ = 0.01215</option>
          <option value="sunJupiter">Sun-Jupiter: μ = 0.00095</option>
          <option value="sunEarth">Sun-Earth: μ ≈ 0.000003</option>
        </select>
      </label>
      <div className="preset-controls">
        <button
          type="button"
          aria-pressed={preset === "halo"}
          onClick={() => selectPreset("halo")}
        >
          L1 Halo Orbit
        </button>
        <button
          type="button"
          aria-pressed={preset === "trojan"}
          onClick={() => selectPreset("trojan")}
        >
          L4 Trojan Stability
        </button>
        <button
          type="button"
          aria-pressed={preset === "chaotic"}
          onClick={() => selectPreset("chaotic")}
        >
          Chaotic Transfer
        </button>
        <button
          type="button"
          aria-pressed={preset === "jwst"}
          onClick={() => selectPreset("jwst")}
        >
          JWST L2 Halo Orbit
        </button>
      </div>
      <section className="orbit-finetune">
        <h4>Initial-state fine-tuning · step 0.005</h4>
        <div className="orbit-finetune-controls">
          <label>
            <span>x₀: {initialState.x0.toFixed(4)}</span>
            <input
              type="range"
              min={sliderBounds.x0.min}
              max={sliderBounds.x0.max}
              step="0.005"
              value={initialState.x0}
              onChange={(event) => updateInitialState("x0", event.target.value)}
            />
          </label>
          <label>
            <span>y₀: {initialState.y0.toFixed(4)}</span>
            <input
              type="range"
              min={sliderBounds.y0.min}
              max={sliderBounds.y0.max}
              step="0.005"
              value={initialState.y0}
              onChange={(event) => updateInitialState("y0", event.target.value)}
            />
          </label>
          <label>
            <span>vₓ₀: {initialState.vx0.toFixed(4)}</span>
            <input
              type="range"
              min={sliderBounds.vx0.min}
              max={sliderBounds.vx0.max}
              step="0.005"
              value={initialState.vx0}
              onChange={(event) => updateInitialState("vx0", event.target.value)}
            />
          </label>
          <label>
            <span>vᵧ₀: {initialState.vy0.toFixed(4)}</span>
            <input
              type="range"
              min={sliderBounds.vy0.min}
              max={sliderBounds.vy0.max}
              step="0.005"
              value={initialState.vy0}
              onChange={(event) => updateInitialState("vy0", event.target.value)}
            />
          </label>
        </div>
      </section>
      <div className="lab-actions">
        <CsvDownloadButton
          filename="three-body-trajectory.csv"
          headers={["sample_index", "x", "y"]}
          rows={threeBodyCsvRows}
          downloaded={csvDownloaded}
          onDownloaded={() => setCsvDownloaded(true)}
        />
        {ghostTrajectory?.length > 0 ? (
          <button
            className="lab-action-button clear-ghost-orbit"
            type="button"
            onClick={() => setGhostTrajectory([])}
          >
            Clear Ghost Orbit
          </button>
        ) : (
          <GhostOrbitButton
            active={false}
            disabled={data.trajectory.length === 0}
            amber
            onClick={() => setGhostTrajectory(data.trajectory)}
          />
        )}
      </div>
      {loading && <LoadingIndicator message="Integrating spacecraft trajectory..." />}
      <ApiError message={error} />
      <PhysicsTabs
        telemetry={
          <section className="jacobi-telemetry" aria-live="polite">
            <span>Live Jacobi Constant (C<sub>J</sub>)</span>
            <strong>{data.jacobi_constant.toFixed(6)}</strong>
            <small>
              {system.label} system · μ ={" "}
              {data.mu < 0.0001 ? data.mu.toExponential(3) : data.mu.toFixed(5)}
            </small>
            <dl className="physics-constants">
              <div><dt>x₀</dt><dd>{initialState.x0.toFixed(4)}</dd></div>
              <div><dt>y₀</dt><dd>{initialState.y0.toFixed(4)}</dd></div>
              <div><dt>vₓ₀</dt><dd>{initialState.vx0.toFixed(4)}</dd></div>
              <div><dt>vᵧ₀</dt><dd>{initialState.vy0.toFixed(4)}</dd></div>
            </dl>
          </section>
        }
        equations={
          <>
            <h4>Jacobi Integral &amp; Zero-Velocity Boundaries</h4>
            <code className="physics-equation">
              C<sub>J</sub> = 2Ω − (ẋ² + ẏ²)
            </code>
            <code className="physics-equation">
              Ω = ½(x² + y²) + (1 − μ)/r₁ + μ/r₂
            </code>
            <code className="physics-equation">
              v² = 2Ω − C<sub>J</sub>; forbidden where 2Ω &lt; C<sub>J</sub>
            </code>
            <p>
              The Jacobi constant is conserved in the ideal CR3BP. The shaded
              zero-velocity forbidden regions are evaluated on a sampled
              effective-potential grid.
            </p>
          </>
        }
        solver={
          <>
            <h4>Numerical Solver · CR3BP RK45</h4>
            <p>
              SciPy&apos;s adaptive <code>solve_ivp</code> solver integrates the
              rotating-frame equations over the nondimensional interval
              0 ≤ t ≤ 12. Five hundred output samples are used for plotting.
            </p>
            <p>
              The standard presets use RK45 with relative tolerance 10⁻⁹; the
              JWST-inspired Sun–Earth L2 seed uses tighter tolerances. The
              Lagrange points and Jacobi constant are returned with the
              trajectory for comparison.
            </p>
          </>
        }
        constants={
          <>
            <h4>Mass Ratios &amp; Normalization</h4>
            <dl className="physics-constants">
              <div><dt>Earth–Moon μ</dt><dd>0.01215</dd></div>
              <div><dt>Sun–Jupiter μ</dt><dd>0.00095</dd></div>
              <div><dt>Sun–Earth μ</dt><dd>3.00349 × 10⁻⁶</dd></div>
              <div><dt>Primary separation</dt><dd>1 normalized unit</dd></div>
              <div><dt>Initial-state slider step</dt><dd>0.005</dd></div>
              <div><dt>Potential grid</dt><dd>48 × 36</dd></div>
            </dl>
          </>
        }
      />
      <svg
        className="simulation-chart"
        viewBox="-1.6 -1.2 3.2 2.4"
        role="img"
        aria-label="Three-body trajectory, Lagrange points, and zero-velocity forbidden regions"
      >
        <defs>
          <filter id="glow" x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="0.025" result="softGlow" />
            <feMerge>
              <feMergeNode in="softGlow" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>
        {data.grid_y.map((y, rowIndex) =>
          data.forbidden_grid[rowIndex]?.map((forbidden, columnIndex) =>
            forbidden ? (
              <rect
                key={`forbidden-${rowIndex}-${columnIndex}`}
                x={data.grid_x[columnIndex] - data.grid_dx / 2}
                y={y - data.grid_dy / 2}
                width={data.grid_dx}
                height={data.grid_dy}
                className="forbidden-region-cell"
              />
            ) : null,
          ),
        )}
        <circle cx={-data.mu} cy="0" r="0.07" fill="#3b82f6" />
        <circle cx={1 - data.mu} cy="0" r="0.035" fill="#cbd5e1" />
        <text
          x={-data.mu}
          y="0.16"
          fill="#93c5fd"
          fontSize="0.08"
          textAnchor="middle"
        >
          {system.primary}
        </text>
        <text
          x={1 - data.mu}
          y="0.12"
          fill="#e2e8f0"
          fontSize="0.08"
          textAnchor="middle"
        >
          {system.secondary}
        </text>
        {data.lagrange.map((point) => (
          <g key={point.label} filter="url(#glow)">
            <circle cx={point.x} cy={point.y} r="0.02" fill="#facc15" />
            <text x={point.x + 0.03} y={point.y} fill="#facc15" fontSize="0.07">
              {point.label}
            </text>
          </g>
        ))}
        {ghostTrajectoryPath && (
          <path
            d={ghostTrajectoryPath}
            fill="none"
            stroke="#f59e0b"
            strokeWidth="0.018"
            strokeDasharray="0.03 0.02"
            strokeOpacity="0.85"
            filter="url(#glow)"
          />
        )}
        <path
          id="spacecraft-trajectory"
          d={trajectoryPath}
          fill="none"
          stroke="#38bdf8"
          strokeWidth="0.012"
          filter="url(#glow)"
        />
        <g className="orbit-canvas-legend" aria-hidden="true">
          <rect x="-1.54" y="-1.12" width="1.08" height="0.24" rx="0.035" />
          <line x1="-1.48" y1="-1.055" x2="-1.34" y2="-1.055" className="active-key" />
          <text x="-1.30" y="-1.035">Active Orbit</text>
          <line x1="-1.48" y1="-0.965" x2="-1.34" y2="-0.965" className="ghost-key" />
          <text x="-1.30" y="-0.945">Frozen Ghost Orbit</text>
        </g>
        {trajectoryPath && (
          <circle r="0.035" fill="#fb923c" stroke="#fff7ed" strokeWidth="0.012">
            <animateMotion
              path={trajectoryPath}
              dur="12s"
              repeatCount="indefinite"
              rotate="auto"
            />
          </circle>
        )}
      </svg>
      <div className="three-body-legend">
        <span>
          <i className="forbidden-region-swatch" />
          Zero-velocity forbidden region (2Ω &lt; C<sub>J</sub>)
        </span>
        <span>Unshaded regions are energetically accessible.</span>
      </div>
      <AICoPilot
        page="Three-Body Orbits"
        telemetry={{
          preset,
          mass_system: system.label,
          mass_ratio_mu: system.mu,
          jacobi_constant: data.jacobi_constant,
          initial_x: initialState.x0,
          initial_y: initialState.y0,
          initial_vx: initialState.vx0,
          initial_vy: initialState.vy0,
          trajectory_samples: data.trajectory.length,
          loading,
        }}
      />
    </main>
  );
}

function AuroraOval({ hemisphere, active }) {
  const aurora = useRef(null);
  const y = hemisphere === "north" ? 0.86 : -0.86;

  useFrame(({ clock }) => {
    if (aurora.current) {
      aurora.current.scale.setScalar(
        1 + 0.035 * Math.sin(clock.elapsedTime * 3),
      );
    }
  });

  return (
    <group ref={aurora} position={[0, y, 0]}>
      <mesh rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[0.48, 0.025, 10, 96]} />
        <meshStandardMaterial
          color="#4ade80"
          emissive="#22c55e"
          emissiveIntensity={active ? 2.8 : 1.4}
          toneMapped={false}
        />
      </mesh>
      <mesh rotation={[Math.PI / 2, 0, 0]}>
        <torusGeometry args={[0.52, 0.018, 10, 96]} />
        <meshStandardMaterial
          color="#c084fc"
          emissive="#a855f7"
          emissiveIntensity={active ? 2.4 : 1.2}
          toneMapped={false}
        />
      </mesh>
    </group>
  );
}

function MovingProton({ points, color, phase }) {
  const proton = useRef(null);
  const elapsed = useRef(0);

  useFrame((_, delta) => {
    if (!proton.current || points.length < 2) return;

    elapsed.current += delta;
    const duration = 6 + phase * 0.8;
    const progress =
      ((elapsed.current % duration) / duration) * (points.length - 1);
    const startIndex = Math.floor(progress);
    const endIndex = Math.min(startIndex + 1, points.length - 1);
    const fraction = progress - startIndex;
    const start = points[startIndex];
    const end = points[endIndex];

    proton.current.position.set(
      start.x + (end.x - start.x) * fraction,
      start.y + (end.y - start.y) * fraction,
      start.z + (end.z - start.z) * fraction,
    );
    proton.current.scale.setScalar(1 + 0.12 * Math.sin(elapsed.current * 8));
  });

  if (points.length < 2) return null;

  return (
    <group ref={proton}>
      <mesh>
        <sphereGeometry args={[0.07, 24, 24]} />
        <meshStandardMaterial
          color={color}
          emissive={color}
          emissiveIntensity={2}
          toneMapped={false}
        />
      </mesh>
      <mesh>
        <sphereGeometry args={[0.12, 24, 24]} />
        <meshBasicMaterial
          color={color}
          transparent
          opacity={0.2}
          depthWrite={false}
        />
      </mesh>
    </group>
  );
}

function PlasmaPage() {
  const [energy, setEnergy] = useState(1);
  const [particles, setParticles] = useState([]);
  const [fieldLines, setFieldLines] = useState([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [solarWindLoading, setSolarWindLoading] = useState(false);
  const [solarWindStatus, setSolarWindStatus] = useState("");
  const [solarWindFallback, setSolarWindFallback] = useState(false);

  useEffect(() => {
    let active = true;
    axios
      .get(`${API}/plasma?energy_kev=${energy}`)
      .then((response) => {
        if (active) {
          setParticles(response.data.particles ?? []);
          setFieldLines(response.data.field_lines ?? []);
          setError("");
          setLoading(false);
        }
      })
      .catch((requestError) => {
        if (active) {
          setError(getApiErrorMessage("Unable to load plasma simulation", requestError));
          setLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [energy]);

  async function loadLiveSolarWind() {
    setSolarWindLoading(true);
    setSolarWindStatus("");
    setError("");
    try {
      const response = await axios.get(`${API}/plasma/live-solar-wind`);
      const solarWind = response.data;
      const measuredEnergy = Number(solarWind.energy_kev);
      const appliedEnergy = Math.min(10, Math.max(0.1, measuredEnergy));
      if (energy !== appliedEnergy) setLoading(true);
      setEnergy(appliedEnergy);
      setSolarWindFallback(solarWind.is_fallback);
      setSolarWindStatus(
        solarWind.is_fallback
          ? `NOAA feed unavailable; using ${solarWind.speed_km_s.toFixed(1)} km/s fallback (${appliedEnergy.toFixed(2)} keV).`
          : `${solarWind.source}: ${solarWind.speed_km_s.toFixed(1)} km/s → ${appliedEnergy.toFixed(2)} keV${measuredEnergy !== appliedEnergy ? " (model energy limit applied)" : ""}.`,
      );
    } catch (requestError) {
      setError(
        getApiErrorMessage("Unable to load NOAA solar-wind data", requestError),
      );
    } finally {
      setSolarWindLoading(false);
    }
  }

  const lossConeCount = particles.filter(
    (particle) => particle.entered_loss_cone,
  ).length;
  return (
    <main className="visualization-page mission-page plasma-page">
      <div className="canvas-page">
        <div className="telemetry-panel plasma-controls hud-panel">
          <h3>Space Plasma</h3>
          <p className="page-subtitle">Follow charged particles through Earth’s magnetic field.</p>
          <label>
            <span>Particle Energy: {energy.toFixed(2)} keV</span>
            <input
              type="range"
              min="0.1"
              max="10"
              step="0.1"
              value={energy}
              onChange={(event) => {
                setError("");
                setLoading(true);
                setSolarWindStatus("");
                setSolarWindFallback(false);
                setEnergy(Number(event.target.value));
              }}
            />
          </label>
          <button
            className="solar-wind-button"
            type="button"
            onClick={loadLiveSolarWind}
            disabled={solarWindLoading}
          >
            {solarWindLoading
              ? "Loading NOAA observation..."
              : "Load Live NOAA Solar Wind"}
          </button>
          <div className="plasma-orbit-legend" aria-label="Plasma trajectory colors">
            <span><i className="plasma-legend-line active" /> Active Plasma Fan</span>
          </div>
          {loading && <LoadingIndicator message="Simulating particle fan..." />}
          <ApiError message={error} />
        </div>
        <Canvas className="plasma-canvas" camera={{ position: [0, 3, 7] }}>
          <ambientLight intensity={0.7} />
          <pointLight position={[5, 6, 5]} intensity={1.2} />
          <Stars />
          {fieldLines.map((fieldLine, index) => (
            <Line
              key={`field-line-${index}`}
              points={fieldLine.map((point) => [point.x, point.y, point.z])}
              color="#38bdf8"
              lineWidth={1}
            />
          ))}
          <Sphere args={[1, 32, 32]}>
            <meshStandardMaterial color="#2563eb" wireframe />
          </Sphere>
          <mesh position={[0, 1.01, 0]}>
            <sphereGeometry args={[0.045, 16, 16]} />
            <meshBasicMaterial color="#f87171" />
          </mesh>
          <mesh position={[0, -1.01, 0]}>
            <sphereGeometry args={[0.045, 16, 16]} />
            <meshBasicMaterial color="#60a5fa" />
          </mesh>
          <AuroraOval
            hemisphere="north"
            active={particles.some((particle) => particle.hemisphere === "north")}
          />
          <AuroraOval
            hemisphere="south"
            active={particles.some((particle) => particle.hemisphere === "south")}
          />
          {particles.map((particle, index) => {
            const color = PLASMA_PARTICLE_COLORS[index % PLASMA_PARTICLE_COLORS.length];
            return (
              <group key={particle.pitch_angle_deg}>
                {particle.points.length > 1 && (
                  <Line
                    points={particle.points.map((point) => [
                      point.x,
                      point.y,
                      point.z,
                    ])}
                    color={color}
                    lineWidth={particle.entered_loss_cone ? 2.5 : 1.5}
                    dashed={false}
                  />
                )}
                <MovingProton
                  points={particle.points}
                  color={color}
                  phase={index}
                />
              </group>
            );
          })}
          <OrbitControls />
        </Canvas>
      </div>
      <PhysicsTabs
        telemetry={
          <>
            <h4>Magnetosphere Telemetry</h4>
            <div className="plasma-fan-status">
              <strong>Five-particle pitch-angle fan</strong>
              <span>15° · 30° · 45° · 60° · 75°</span>
              <span>
                Aurora loss-cone entries: {lossConeCount}/{particles.length || 5}
              </span>
            </div>
            <div className="pole-legend" aria-label="Dipole field line poles">
              <span><i className="pole-swatch north" /> North aurora oval</span>
              <span><i className="pole-swatch south" /> South aurora oval</span>
            </div>
            {solarWindStatus && (
              <p
                className={`solar-wind-status${solarWindFallback ? " fallback" : ""}`}
                role="status"
                aria-live="polite"
              >
                {solarWindStatus}
              </p>
            )}
          </>
        }
        equations={
          <>
            <h4>Lorentz Force</h4>
            <code className="physics-equation">𝐅 = q(𝐯 × 𝐁)</code>
            <p>
              The magnetic force is perpendicular to velocity and does no work,
              so the magnetic-only motion preserves particle speed and kinetic
              energy.
            </p>
          </>
        }
        solver={
          <>
            <h4>Numerical Solver · Boris Pusher</h4>
            <p>
              The Boris integrator advances the particle in a magnetic field by
              rotating its velocity around the field direction, then updating
              position. This rotation-based update conserves speed for the
              magnetic-only model.
            </p>
            <code className="physics-equation">
              t = BΔt/2, &nbsp; s = 2t/(1 + |t|²)
            </code>
            <code className="physics-equation">
              v′ = v + v × t, &nbsp; v⁺ = v + v′ × s
            </code>
            <p>
              Five pitch angles are integrated in parallel; the animation
              follows their sampled paths while the 3D field lines and Earth
              remain mounted.
            </p>
          </>
        }
        constants={
          <>
            <h4>Particle &amp; Field Parameters</h4>
            <dl className="physics-constants">
              <div><dt>Proton mass</dt><dd>1.67262 × 10⁻²⁷ kg</dd></div>
              <div><dt>Elementary charge</dt><dd>1.60218 × 10⁻¹⁹ C</dd></div>
              <div><dt>Pitch-angle fan</dt><dd>15°, 30°, 45°, 60°, 75°</dd></div>
              <div><dt>Energy range</dt><dd>0.1–10 keV</dd></div>
              <div><dt>Time step</dt><dd>0.02 normalized units</dd></div>
              <div><dt>Loss-cone threshold</dt><dd>r ≤ 1.05 R⊕, |sin λ| ≥ 0.5</dd></div>
              <div><dt>NOAA fallback speed</dt><dd>450 km/s</dd></div>
            </dl>
          </>
        }
      />
      <AICoPilot
        page="Space Plasma"
        telemetry={{
          particle_energy_keV: energy,
          particle_count: particles.length,
          pitch_angles_degrees: particles.map((particle) => particle.pitch_angle_deg),
          loss_cone_entries: lossConeCount,
          solar_wind_status: solarWindStatus || "not loaded",
          solar_wind_fallback: solarWindFallback,
        }}
      />
    </main>
  );
}

function Navbar({ apiStatus }) {
  const location = useLocation();
  const [guideOpen, setGuideOpen] = useState(false);
  const openProjectTour = () => setGuideOpen(true);
  const startVoiceOverview = () => {
    setGuideOpen(false);
    window.dispatchEvent(new Event("aether-project-voice-overview"));
  };

  return (
    <>
    <nav className="navbar" aria-label="Space physics simulations">
      <div className="navbar-brand">AETHER</div>
      <div className="navbar-simulation-links">
        <Link className={location.pathname === "/" ? "active" : ""} to="/">1. Satellites</Link>
        <Link className={location.pathname === "/blackhole" ? "active" : ""} to="/blackhole">2. Black Hole</Link>
        <Link className={location.pathname === "/three-body" ? "active" : ""} to="/three-body">3. 3-Body</Link>
        <Link className={location.pathname === "/plasma" ? "active" : ""} to="/plasma">4. Plasma</Link>
      </div>
      <button className="quick-guide-trigger project-tour-trigger" type="button" onClick={openProjectTour} aria-label="Open project tour">
        <CircleHelp size={16} aria-hidden="true" /><span>Tour</span>
      </button>
      <span
        className={`api-status api-status-${apiStatus}`}
        role="status"
        aria-live="polite"
        title={`FastAPI at port 8000: ${apiStatus}`}
      >
        <i aria-hidden="true" />
        {apiStatus === "connected"
          ? "API + DB ONLINE · 8000"
          : apiStatus === "disconnected"
            ? "API + DB OFFLINE · 8000"
            : "CHECKING API + DB · 8000"}
      </span>
    </nav>
    {guideOpen && <QuickGuide onClose={() => setGuideOpen(false)} onStartVoice={startVoiceOverview} />}
    </>
  );
}

export default function App() {
  const [apiStatus, setApiStatus] = useState("checking");
  const [chatHistory, setChatHistory] = useState([]);
  const [historyLoaded, setHistoryLoaded] = useState(false);
  const [toast, setToast] = useState("");
  const toastTimerRef = useRef(null);
  const showToast = useCallback((message) => {
    setToast(message);
    window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => setToast(""), 2600);
  }, []);

  const clearChatHistory = useCallback(async () => {
    try {
      await axios.delete(`${API}/ai/history`);
      setChatHistory([]);
      showToast("Co-Pilot history cleared.");
      return true;
    } catch {
      showToast("Could not clear Co-Pilot history.");
      return false;
    }
  }, [showToast]);

  const recordChatTurn = useCallback((messages) => {
    setChatHistory((current) => [...current, ...messages].slice(-30));
  }, []);

  useEffect(() => {
    let active = true;
    const checkApi = () => {
      axios
        .get(API_HEALTH_URL, { timeout: 2500 })
        .then((response) => {
          if (active) setApiStatus(response.data?.status === "online" && response.data?.database === "connected" ? "connected" : "disconnected");
        })
        .catch(() => {
          if (active) setApiStatus("disconnected");
        });
    };

    checkApi();
    axios.get(`${API}/ai/history`, { timeout: 5000 })
      .then((response) => { if (active) setChatHistory(response.data.messages ?? []); })
      .catch(() => {})
      .finally(() => { if (active) setHistoryLoaded(true); });
    const intervalId = window.setInterval(checkApi, 15_000);
    return () => {
      active = false;
      window.clearInterval(intervalId);
    };
  }, []);

  useEffect(() => () => window.clearTimeout(toastTimerRef.current), []);

  const databaseContext = {
    chatHistory,
    historyLoaded,
    clearChatHistory,
    recordChatTurn,
  };

  return (
    <BrowserRouter>
      <div className="space-lab">
        <DatabaseContext.Provider value={databaseContext}>
          <Navbar apiStatus={apiStatus} />
          <Routes>
            <Route path="/" element={<SatellitesPage />} />
            <Route path="/blackhole" element={<BlackHolePage />} />
            <Route path="/three-body" element={<ThreeBodyPage />} />
            <Route path="/plasma" element={<PlasmaPage />} />
          </Routes>
        </DatabaseContext.Provider>
        {toast && <div className="database-toast" role="status" aria-live="polite">{toast}</div>}
      </div>
    </BrowserRouter>
  );
}
