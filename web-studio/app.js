/* AI HoloPet Web Studio - Simulator, Voice, Browser 3D Viewer, Wiring & BOM */

const state = {
  hunger: 35,
  fullness: 20,
  size_level: 1,
  stuck: false,
  mood: "happy",
  mode: 0,
  last_pc_cmd: "",
  last_caption: "",
  last_reply: "Tomi đã sẵn sàng đồng hành trên bàn làm việc!",
  sprite_left: "<o)))><",
  sprite_right: "><(((o>",
};

let mirrorMode = false;
let t = 0;
let fishX = 240;
let fishVx = 1.9;
let flakes = [];
const bubbles = Array.from({ length: 10 }, () => ({
  x: 130 + Math.random() * 220,
  y: 60 + Math.random() * 200,
  v: 0.6 + Math.random() * 1.1,
}));
const matrixCols = Array.from({ length: 11 }, (_, i) => ({
  x: 125 + i * 22,
  y: 60 + (i * 37) % 210,
  v: 1.4 + (i % 3) * 0.5,
}));

// ---- Tab Switching ----
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
  });
});

// ---- Backend Sync (HTTP + WebSocket) ----
const connPill = document.getElementById("connPill");
const chatLog = document.getElementById("chatLog");
const API_TOKEN_KEY = "holocore_api_token";
let activeWs = null;
let wsReconnectTimer = null;

function getApiToken() {
  try {
    return (localStorage.getItem(API_TOKEN_KEY) || "").trim();
  } catch (_) {
    return "";
  }
}

function setApiToken(tok) {
  try {
    const clean = (tok || "").trim();
    if (clean) localStorage.setItem(API_TOKEN_KEY, clean);
    else localStorage.removeItem(API_TOKEN_KEY);
  } catch (_) {}
}

(function captureUrlToken() {
  try {
    const u = new URL(location.href);
    const t = u.searchParams.get("token");
    if (t) {
      setApiToken(t);
      u.searchParams.delete("token");
      history.replaceState(null, "", u.toString());
    }
  } catch (_) {}
})();

function authHeaders(extra = {}) {
  const h = { ...extra };
  const tok = getApiToken();
  if (tok) h["Authorization"] = `Bearer ${tok}`;
  return h;
}

// Readable reason for a failed request: the server's own "detail" when it sent one, else the status.
// fetch() only rejects on network failure, so every caller has to check res.ok itself.
async function httpErrorText(res) {
  if (res.status === 401 || res.status === 403) {
    return "thiếu hoặc sai Token (bấm nút Token để nhập lại)";
  }
  let detail = "";
  try {
    const body = await res.json();
    if (body && body.detail) {
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    }
  } catch (_) {}
  return detail ? `${detail} (HTTP ${res.status})` : `server trả lỗi HTTP ${res.status}`;
}

function appendChat(role, text) {
  const div = document.createElement("div");
  div.className = `chat-msg ${role}`;
  div.textContent = text;
  chatLog.appendChild(div);
  chatLog.scrollTop = chatLog.scrollHeight;
}

function speakText(text) {
  if (!document.getElementById("chkSpeak").checked || !("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = "vi-VN";
  u.rate = 1.05;
  window.speechSynthesis.speak(u);
}

function syncModePills() {
  document.querySelectorAll("[data-holo-mode]").forEach((btn) => {
    btn.classList.toggle("active", Number(btn.dataset.holoMode) === Number(state.mode));
  });
}

function applyPetState(st, speak = false) {
  Object.assign(state, st);
  document.getElementById("badgeSize").textContent = `Size ${state.size_level}/5`;
  document.getElementById("badgeMood").textContent = state.mood;
  document.getElementById("aiReplyBox").textContent = state.last_reply;
  syncModePills();
  if (speak && state.last_reply) {
    appendChat("bot", state.last_reply);
    speakText(state.last_reply);
  }
}

async function sendEvent(type, extra = {}, speak = false) {
  try {
    const res = await fetch("/event", {
      method: "POST",
      headers: authHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ type, ...extra }),
    });
    if (res.status === 401 || res.status === 403) {
      connPill.textContent = "Cần nhập Token";
      connPill.classList.add("offline");
      if (type === "chat") appendChat("bot", `⚠️ Chưa gửi được tin nhắn: ${await httpErrorText(res)}.`);
      return;
    }
    if (!res.ok) {
      appendChat("bot", `⚠️ Server từ chối lệnh "${type}": ${await httpErrorText(res)}.`);
      return;
    }
    const data = await res.json();
    if (data.state) applyPetState(data.state, speak);
  } catch (err) {
    connPill.textContent = "Mất kết nối server";
    connPill.classList.add("offline");
    if (type === "chat") appendChat("bot", "⚠️ Chưa gửi được tin nhắn: mất kết nối tới server.");
  }
}

function initWebSocket() {
  if (wsReconnectTimer) {
    clearTimeout(wsReconnectTimer);
    wsReconnectTimer = null;
  }
  if (activeWs) {
    try { activeWs.onclose = null; activeWs.close(); } catch (_) {}
  }
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const tok = getApiToken();
  const qs = tok ? `?token=${encodeURIComponent(tok)}` : "";
  const ws = new WebSocket(`${proto}://${location.host}/ws${qs}`);
  activeWs = ws;
  ws.onopen = () => {
    connPill.textContent = "AI Server Đang Chạy";
    connPill.classList.remove("offline");
  };
  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    if (msg.state) applyPetState(msg.state, false);
  };
  ws.onclose = () => {
    connPill.textContent = tok ? "Mất WS / Sai Token" : "Đang kết nối lại...";
    connPill.classList.add("offline");
    wsReconnectTimer = setTimeout(initWebSocket, 2500);
  };
}
initWebSocket();

const btnApiToken = document.getElementById("btnApiToken");
if (btnApiToken) {
  btnApiToken.addEventListener("click", () => {
    const cur = getApiToken();
    const next = prompt("Nhập AGENT_API_TOKEN (để trống để xóa):", cur);
    if (next !== null) {
      setApiToken(next);
      initWebSocket();
      if (typeof refreshVoiceProfile === "function") refreshVoiceProfile();
    }
  });
}
appendChat("bot", "Chào bạn! Mình là Tomi. Hãy bấm 🎙️ Đăng ký giọng hoặc nói chuyện với mình nhé!");

// ---- Tab 1 Controls & Voice ----
document.getElementById("btnFeed").onclick = () => {
  for (let i = 0; i < 6; i++) {
    flakes.push({ x: 165 + Math.random() * 150, y: 55, v: 1.4 + Math.random() * 1.1 });
  }
  sendEvent("feed", { flakes: 1 }, false);
};
document.getElementById("btnTouch").onclick = () => {
  sendEvent("touch", {}, false);
  sendEvent("mode", { mode: (Number(state.mode) + 1) % 3 }, false);
};
document.getElementById("btnMirror").onclick = () => { mirrorMode = !mirrorMode; };
document.getElementById("btnReset").onclick = () => { flakes = []; sendEvent("reset", {}, false); };

document.querySelectorAll("[data-holo-mode]").forEach((btn) => {
  btn.addEventListener("click", () => {
    sendEvent("mode", { mode: Number(btn.dataset.holoMode) }, false);
  });
});

document.querySelectorAll("[data-pc-cmd]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const cmd = btn.dataset.pcCmd;
    try {
      const res = await fetch("/api/pc/action", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ cmd }),
      });
      if (!res.ok) throw new Error(await httpErrorText(res));
      const data = await res.json();
      if (data.state) applyPetState(data.state, false);
      appendChat("bot", `⚡ USB HID → Laptop: ${cmd}`);
    } catch (err) {
      appendChat("bot", `⚠️ Chưa gửi được lệnh "${cmd}" tới laptop: ${err.message || err}`);
    }
  });
});

function handleChatSubmit() {
  const input = document.getElementById("chatInput");
  const txt = input.value.trim();
  if (!txt) return;
  input.value = "";
  appendChat("user", txt);
  sendEvent("chat", { message: txt }, true);
}
document.getElementById("btnSend").onclick = handleChatSubmit;
document.getElementById("chatInput").addEventListener("keydown", (e) => {
  if (e.key === "Enter") handleChatSubmit();
});

const btnMic = document.getElementById("btnMic");
const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
if (SpeechRec) {
  const rec = new SpeechRec();
  rec.lang = "vi-VN";
  rec.interimResults = false;
  btnMic.onclick = () => {
    btnMic.classList.add("listening");
    btnMic.textContent = "🎙️ Đang nghe...";
    rec.start();
  };
  rec.onresult = (ev) => {
    const transcript = ev.results[0][0].transcript;
    appendChat("user", transcript);
    sendEvent("chat", { message: transcript }, true);
  };
  rec.onend = () => {
    btnMic.classList.remove("listening");
    btnMic.textContent = "🎤 Bấm để Nói (Tiếng Việt)";
  };
} else {
  btnMic.disabled = true;
  btnMic.textContent = "🎤 Trình duyệt không hỗ trợ Mic (dùng Chrome/Edge)";
}

// ---- Tab 1 Canvas Animation ----
const simCanvas = document.getElementById("simCanvas");
const sctx = simCanvas.getContext("2d");

function drawSim() {
  t += 0.06;
  if (!state.stuck) {
    fishX += fishVx;
    if (fishX > 330) { fishX = 330; fishVx = -Math.abs(fishVx); }
    if (fishX < 150) { fishX = 150; fishVx = Math.abs(fishVx); }
  } else {
    fishX = 240;
  }
  const fishY = 175 + Math.sin(t) * (state.stuck ? 2 : 9);

  flakes = flakes.filter((f) => { f.y += f.v; return f.y < 280; });
  bubbles.forEach((b) => {
    b.y -= b.v;
    if (b.y < 60) { b.y = 278; b.x = 135 + Math.random() * 210; }
  });

  sctx.clearRect(0, 0, simCanvas.width, simCanvas.height);

  // Pastel box & 2 legs
  sctx.fillStyle = "#8ab8c9";
  sctx.strokeStyle = "#5c8c9e";
  sctx.lineWidth = 2;
  sctx.fillRect(102, 376, 46, 46);
  sctx.strokeRect(102, 376, 46, 46);
  sctx.fillRect(332, 376, 46, 46);
  sctx.strokeRect(332, 376, 46, 46);

  sctx.fillStyle = "#9ccbd9";
  sctx.fillRect(72, 286, 336, 94);
  sctx.strokeRect(72, 286, 336, 94);
  sctx.fillStyle = "#16333f";
  sctx.font = "bold 13px Segoe UI";
  sctx.textAlign = "center";
  sctx.fillText("AI HOLOCORE V3  •  DODECAHEDRON + USB HID", 240, 338);

  // Beam-splitter cube
  sctx.fillStyle = "#0e1726";
  sctx.strokeStyle = "#38bdf8";
  sctx.fillRect(110, 48, 260, 238);
  sctx.strokeRect(110, 48, 260, 238);
  sctx.setLineDash([6, 6]);
  sctx.strokeStyle = "#1e3a5f";
  sctx.beginPath();
  sctx.moveTo(110, 286);
  sctx.lineTo(370, 48);
  sctx.stroke();
  sctx.setLineDash([]);

  const mode = Number(state.mode || 0);
  if (mode === 0) {
    // Mode 0: 3D Hologram Jellyfish
    const jy = 142 + Math.sin(t) * 9;
    const pulseX = 48 + Math.sin(t * 1.4) * 7;
    const pulseY = 34 - Math.sin(t * 1.4) * 4;
    sctx.save();
    if (mirrorMode) {
      sctx.translate(480, 0);
      sctx.scale(-1, 1);
    }
    const grad = sctx.createRadialGradient(240, jy - 8, 4, 240, jy, pulseX);
    grad.addColorStop(0, "rgba(103, 232, 249, 0.92)");
    grad.addColorStop(0.6, "rgba(56, 189, 248, 0.42)");
    grad.addColorStop(1, "rgba(168, 85, 247, 0.14)");
    sctx.fillStyle = grad;
    sctx.strokeStyle = "#67e8f9";
    sctx.lineWidth = 2;
    sctx.beginPath();
    sctx.ellipse(240, jy, pulseX, pulseY, 0, Math.PI, 0);
    sctx.quadraticCurveTo(240, jy + 12, 240 - pulseX, jy);
    sctx.fill();
    sctx.stroke();

    for (let k = -3; k <= 3; k++) {
      sctx.strokeStyle = k % 2 === 0 ? "#22d3ee" : "#e879f9";
      sctx.lineWidth = 1.8;
      sctx.beginPath();
      const sx = 240 + k * 10;
      const sy = jy + 5;
      sctx.moveTo(sx, sy);
      for (let seg = 1; seg <= 6; seg++) {
        const nx = sx + Math.sin(t * 1.8 + seg * 0.75 + k) * 9;
        const ny = sy + seg * 16;
        sctx.lineTo(nx, ny);
      }
      sctx.stroke();
    }
    sctx.restore();
  } else if (mode === 1) {
    // Mode 1: Rotating AI HoloCore Wireframe Orb
    sctx.save();
    const cx = 240, cy = 166;
    const pts = [];
    for (let i = 0; i < 10; i++) {
      const a = t * 0.7 + (i * Math.PI * 2) / 10;
      pts.push([cx + Math.cos(a) * 66, cy + Math.sin(a) * 66 * (0.62 + 0.32 * Math.sin(t * 0.5))]);
    }
    sctx.strokeStyle = "#38bdf8";
    sctx.lineWidth = 1.8;
    for (let i = 0; i < pts.length; i++) {
      const n = (i + 1) % pts.length;
      sctx.beginPath();
      sctx.moveTo(pts[i][0], pts[i][1]);
      sctx.lineTo(pts[n][0], pts[n][1]);
      sctx.stroke();
      sctx.beginPath();
      sctx.strokeStyle = "rgba(34, 211, 238, 0.35)";
      sctx.moveTo(pts[i][0], pts[i][1]);
      sctx.lineTo(cx, cy);
      sctx.stroke();
      sctx.strokeStyle = "#38bdf8";
    }
    const coreR = 18 + Math.abs(Math.sin(t * 1.9)) * 10;
    sctx.beginPath();
    sctx.strokeStyle = "#67e8f9";
    sctx.arc(cx, cy, coreR, 0, Math.PI * 2);
    sctx.stroke();
    sctx.fillStyle = "#22d3ee";
    sctx.beginPath();
    sctx.arc(cx, cy, 10, 0, Math.PI * 2);
    sctx.fill();
    sctx.restore();
  } else {
    // Mode 2: Tomi ASCII Fish + Matrix Rain
    sctx.font = "11px Consolas, monospace";
    sctx.fillStyle = "#22c55e";
    matrixCols.forEach((m, idx) => {
      m.y += m.v;
      if (m.y > 272) m.y = 64;
      sctx.fillText(idx % 2 === 0 ? "01" : "10", m.x, m.y);
    });

    // Seaweed
    sctx.strokeStyle = "#22d3ee";
    sctx.lineWidth = 2.5;
    [165, 315].forEach((sx) => {
      const sw = Math.sin(t + sx) * 5;
      sctx.beginPath();
      sctx.moveTo(sx, 282);
      sctx.quadraticCurveTo(sx + sw, 260, sx - sw, 238);
      sctx.stroke();
    });

    // Bubbles & food flakes
    sctx.lineWidth = 1.4;
    sctx.strokeStyle = "#67e8f9";
    bubbles.forEach((b) => {
      sctx.beginPath();
      sctx.arc(b.x, b.y, 3.2, 0, Math.PI * 2);
      sctx.stroke();
    });
    sctx.fillStyle = "#fbbf24";
    flakes.forEach((f) => {
      sctx.fillRect(f.x - 2, f.y - 2, 4, 4);
    });

    // ASCII Fish
    let sprite = fishVx >= 0 ? state.sprite_right : state.sprite_left;
    if (mirrorMode) sprite = [...sprite].reverse().join("");
    const fSize = 18 + state.size_level * 5;
    sctx.font = `bold ${fSize}px Consolas, monospace`;
    sctx.fillStyle = state.stuck ? "#fb7185" : "#22d3ee";
    sctx.fillText(sprite, fishX, fishY);
  }

  if (state.last_caption) {
    sctx.font = "italic 14px Consolas";
    sctx.fillStyle = "#bae6fd";
    sctx.fillText(state.last_caption, 240, 88);
  }
  sctx.font = "12px Consolas";
  sctx.fillStyle = "#94a3b8";
  sctx.fillText(mirrorMode ? "MIRROR 45° ON (Lật ngang cho lăng kính)" : "NORMAL VIEW", 240, 28);

  requestAnimationFrame(drawSim);
}
drawSim();

// ---- Tab 2: Smooth Rounded Studio 3D Viewer ----
const vCanvas = document.getElementById("viewer3dCanvas");
const vctx = vCanvas.getContext("2d");
let yaw = 0.42;
let pitch = -0.30;
let zoom = 4.15;
let explode = 0.0;
let shakerAnim = 0.0;
let paletteKey = "ceramic_aero";
let dragging = false;
let lastMouse = { x: 0, y: 0 };

const PALETTES = {
  ceramic_aero: {
    chassis: "#eef2f6", base: "#18202c", halo: "#38bdf8", trim: "#f97316", crown: "#18202c", wing: "#1e293b",
  },
  obsidian_cyber: {
    chassis: "#161d29", base: "#0b0f17", halo: "#22d3ee", trim: "#22d3ee", crown: "#0f172a", wing: "#334155",
  },
  gunmetal_gold: {
    chassis: "#334155", base: "#111827", halo: "#fbbf24", trim: "#f59e0b", crown: "#1e293b", wing: "#475569",
  },
  sunset_mecha: {
    chassis: "#e2e8f0", base: "#1e293b", halo: "#fb923c", trim: "#ea580c", crown: "#0f172a", wing: "#f97316",
  },
};

vCanvas.addEventListener("mousedown", (e) => { dragging = true; lastMouse = { x: e.clientX, y: e.clientY }; });
window.addEventListener("mouseup", () => { dragging = false; });
window.addEventListener("mousemove", (e) => {
  if (!dragging) return;
  yaw += (e.clientX - lastMouse.x) * 0.01;
  pitch = Math.max(-1.35, Math.min(1.35, pitch + (e.clientY - lastMouse.y) * 0.01));
  lastMouse = { x: e.clientX, y: e.clientY };
});
vCanvas.addEventListener("wheel", (e) => {
  e.preventDefault();
  zoom = Math.max(2.2, Math.min(7.5, zoom - e.deltaY * 0.002));
}, { passive: false });

document.getElementById("explodeSlider").addEventListener("input", (e) => {
  explode = Number(e.target.value) / 100;
  document.getElementById("explodeVal").textContent = `${e.target.value}%`;
});
document.getElementById("btnResetCam").onclick = () => { yaw = 0.38; pitch = -0.32; zoom = 4.35; };
document.getElementById("btnToggleShaker").onclick = () => { shakerAnim = 1.0; };
document.querySelectorAll("[data-palette]").forEach((btn) => {
  btn.onclick = () => {
    document.querySelectorAll("[data-palette]").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    paletteKey = btn.dataset.palette;
  };
});

function hexToRgb(hex) {
  return [parseInt(hex.slice(1, 3), 16), parseInt(hex.slice(3, 5), 16), parseInt(hex.slice(5, 7), 16)];
}

function shadeRgb(rgb, factor, spec = 0) {
  const r = Math.min(255, Math.max(0, Math.round(rgb[0] * factor + spec * 255)));
  const g = Math.min(255, Math.max(0, Math.round(rgb[1] * factor + spec * 255)));
  const b = Math.min(255, Math.max(0, Math.round(rgb[2] * factor + spec * 255)));
  return `rgb(${r},${g},${b})`;
}

function roundedRectXZ(hx, hz, r, segs) {
  const rr = Math.min(r, hx - 0.1, hz - 0.1);
  const corners = [
    [hx - rr, hz - rr, 0, Math.PI * 0.5],
    [-hx + rr, hz - rr, Math.PI * 0.5, Math.PI],
    [-hx + rr, -hz + rr, Math.PI, Math.PI * 1.5],
    [hx - rr, -hz + rr, Math.PI * 1.5, Math.PI * 2],
  ];
  const pts = [];
  for (const [cx, cz, a0, a1] of corners) {
    for (let i = 0; i <= segs; i++) {
      const a = a0 + (a1 - a0) * (i / segs);
      pts.push([cx + rr * Math.cos(a), cz + rr * Math.sin(a)]);
    }
  }
  return pts;
}

function makeRoundedLoft(cx, cy, cz, sx, sy, sz, rxy, rz, segs, bevelSteps, color, alpha = 1.0, label = "", strokeMode = "none") {
  const hx = sx / 2, hy = sy / 2, hz = sz / 2;
  const effRz = Math.min(rz, hy * 0.44);
  const rings = [];
  for (let k = 0; k <= bevelSteps; k++) {
    const a = (Math.PI * 0.5) * (k / bevelSteps);
    const inset = effRz * (1 - Math.sin(a));
    const y = -hy + effRz * (1 - Math.cos(a));
    rings.push({ y, pts: roundedRectXZ(hx - inset, hz - inset, Math.max(0.8, rxy - inset), segs) });
  }
  for (let k = 0; k <= bevelSteps; k++) {
    const a = (Math.PI * 0.5) * (k / bevelSteps);
    const inset = effRz * (1 - Math.cos(a));
    const y = hy - effRz + effRz * Math.sin(a);
    rings.push({ y, pts: roundedRectXZ(hx - inset, hz - inset, Math.max(0.8, rxy - inset), segs) });
  }
  const verts = [];
  const faces = [];
  const ringLen = rings[0].pts.length;
  rings.forEach((r) => {
    r.pts.forEach(([px, pz]) => verts.push([cx + px, cy + r.y, cz + pz]));
  });
  const botCenterIdx = verts.length;
  verts.push([cx, cy - hy, cz]);
  const topCenterIdx = verts.length;
  verts.push([cx, cy + hy, cz]);

  for (let rIdx = 0; rIdx < rings.length - 1; rIdx++) {
    const o0 = rIdx * ringLen;
    const o1 = (rIdx + 1) * ringLen;
    for (let i = 0; i < ringLen; i++) {
      const j = (i + 1) % ringLen;
      faces.push([o0 + i, o1 + i, o1 + j, o0 + j]);
    }
  }
  const topOff = (rings.length - 1) * ringLen;
  for (let i = 0; i < ringLen; i++) {
    const j = (i + 1) % ringLen;
    faces.push([botCenterIdx, i, j]);
    faces.push([topCenterIdx, topOff + j, topOff + i]);
  }
  return { verts, faces, rgb: hexToRgb(color), alpha, label, center: [cx, cy, cz], strokeMode };
}

function makeCylinder(cx, cy, cz, rBot, rTop, h, segs, color, alpha = 1.0, label = "", strokeMode = "none") {
  const hy = h / 2;
  const verts = [];
  for (let i = 0; i < segs; i++) {
    const a = (Math.PI * 2 * i) / segs;
    verts.push([cx + rBot * Math.cos(a), cy - hy, cz + rBot * Math.sin(a)]);
  }
  for (let i = 0; i < segs; i++) {
    const a = (Math.PI * 2 * i) / segs;
    verts.push([cx + rTop * Math.cos(a), cy + hy, cz + rTop * Math.sin(a)]);
  }
  const bC = verts.length;
  verts.push([cx, cy - hy, cz]);
  const tC = verts.length;
  verts.push([cx, cy + hy, cz]);
  const faces = [];
  for (let i = 0; i < segs; i++) {
    const j = (i + 1) % segs;
    faces.push([i, segs + i, segs + j, j]);
    faces.push([bC, i, j]);
    faces.push([tC, segs + j, segs + i]);
  }
  return { verts, faces, rgb: hexToRgb(color), alpha, label, center: [cx, cy, cz], strokeMode };
}

function makePolygonPrism(cx, cy, cz, ptsXZ, h, color, alpha = 1.0, label = "", strokeMode = "edge") {
  const hy = h / 2;
  const n = ptsXZ.length;
  const verts = [];
  ptsXZ.forEach(([px, pz]) => verts.push([cx + px, cy - hy, cz + pz]));
  ptsXZ.forEach(([px, pz]) => verts.push([cx + px, cy + hy, cz + pz]));
  const botIdx = [];
  const topIdx = [];
  for (let i = 0; i < n; i++) {
    botIdx.push(i);
    topIdx.push(2 * n - 1 - i);
  }
  const faces = [botIdx, topIdx];
  for (let i = 0; i < n; i++) {
    const j = (i + 1) % n;
    faces.push([i, i + n, j + n, j]);
  }
  const normFaces = faces.map((idxs) => {
    const a = verts[idxs[0]], b = verts[idxs[1]], c = verts[idxs[2]];
    const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2];
    const vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
    const cr = [uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx];
    const toF = [a[0] - cx, a[1] - cy, a[2] - cz];
    return cr[0] * toF[0] + cr[1] * toF[1] + cr[2] * toF[2] < 0 ? [...idxs].reverse() : idxs;
  });
  return { verts, faces: normFaces, rgb: hexToRgb(color), alpha, label, center: [cx, cy, cz], strokeMode };
}

function makePentagonPrism(cx, cy, cz, r, h, color, alpha = 1.0, label = "", strokeMode = "edge", degs = [234, 306, 18, 90, 162]) {
  const ptsXZ = degs.map((d) => {
    const rad = (d * Math.PI) / 180;
    return [r * Math.cos(rad), r * Math.sin(rad)];
  });
  return makePolygonPrism(cx, cy, cz, ptsXZ, h, color, alpha, label, strokeMode);
}

function makeChamferedPentagonPts(rCircum, bevelApothem) {
  const dEdge = rCircum * Math.cos((36 * Math.PI) / 180);
  const planes = [];
  for (let i = 0; i < 10; i++) {
    const deg = 18 + i * 36;
    const rad = (deg * Math.PI) / 180;
    const dist = i % 2 === 0 ? bevelApothem : dEdge;
    planes.push([Math.cos(rad), Math.sin(rad), dist]);
  }
  const pts = [];
  for (let i = 0; i < 10; i++) {
    const [n1x, n1z, d1] = planes[i];
    const [n2x, n2z, d2] = planes[(i + 1) % 10];
    const det = n1x * n2z - n1z * n2x;
    pts.push([(d1 * n2z - n1z * d2) / det, (n1x * d2 - d1 * n2x) / det]);
  }
  return pts;
}

function makeFacetPlaneQuad(cx, cy, cz, rIn, deg, isUpper, w, h, inset, color, alpha = 1.0, strokeMode = "edge") {
  const s = 2 / Math.sqrt(5), c = 1 / Math.sqrt(5);
  const rad = (deg * Math.PI) / 180;
  const n = [s * Math.cos(rad), isUpper ? c : -c, s * Math.sin(rad)];
  const normV = (v) => { const l = Math.hypot(v[0], v[1], v[2]) || 1; return [v[0] / l, v[1] / l, v[2] / l]; };
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const u = normV(cross([0, 1, 0], n));
  const v = normV(cross(n, u));
  const fC = [cx + n[0] * (rIn + inset), cy + n[1] * (rIn + inset), cz + n[2] * (rIn + inset)];
  const hw = w / 2, hh = h / 2;
  const verts = [
    [fC[0] - u[0] * hw - v[0] * hh, fC[1] - u[1] * hw - v[1] * hh, fC[2] - u[2] * hw - v[2] * hh],
    [fC[0] + u[0] * hw - v[0] * hh, fC[1] + u[1] * hw - v[1] * hh, fC[2] + u[2] * hw - v[2] * hh],
    [fC[0] + u[0] * hw + v[0] * hh, fC[1] + u[1] * hw + v[1] * hh, fC[2] + u[2] * hw + v[2] * hh],
    [fC[0] - u[0] * hw + v[0] * hh, fC[1] - u[1] * hw + v[1] * hh, fC[2] - u[2] * hw + v[2] * hh],
  ];
  const a = verts[0], b = verts[1], cpt = verts[2];
  const cr = cross([b[0] - a[0], b[1] - a[1], b[2] - a[2]], [cpt[0] - a[0], cpt[1] - a[1], cpt[2] - a[2]]);
  const face = cr[0] * n[0] + cr[1] * n[1] + cr[2] * n[2] < 0 ? [3, 2, 1, 0] : [0, 1, 2, 3];
  return { verts, faces: [face], rgb: hexToRgb(color), alpha, label: "", center: fC, strokeMode };
}

function makeFacetInlayTile(cx, cy, cz, rIn, deg, isUpper, scale, inset, color, alpha = 1.0) {
  const s = 2 / Math.sqrt(5), c = 1 / Math.sqrt(5);
  const phi = (1 + Math.sqrt(5)) / 2;
  const rFace = ((rIn / phi) / Math.cos((36 * Math.PI) / 180)) * scale;
  const normV = (v) => { const l = Math.hypot(v[0], v[1], v[2]) || 1; return [v[0] / l, v[1] / l, v[2] / l]; };
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];

  let n, fC, verts = [];
  if (deg === "top") {
    n = [0, 1, 0];
    fC = [cx, cy + rIn + inset, cz];
    [54, 126, 198, 270, 342].forEach((d) => {
      const rad = (d * Math.PI) / 180;
      verts.push([fC[0] + rFace * Math.cos(rad), fC[1], fC[2] + rFace * Math.sin(rad)]);
    });
  } else {
    const rad = (deg * Math.PI) / 180;
    n = [s * Math.cos(rad), isUpper ? c : -c, s * Math.sin(rad)];
    fC = [cx + n[0] * (rIn + inset), cy + n[1] * (rIn + inset), cz + n[2] * (rIn + inset)];
    const u = normV(cross([0, 1, 0], n));
    const v = normV(cross(n, u));
    const degs = isUpper ? [54, 126, 198, 270, 342] : [-54, 18, 90, 162, 234];
    degs.forEach((d) => {
      const dr = (d * Math.PI) / 180;
      const ca = rFace * Math.cos(dr), sa = rFace * Math.sin(dr);
      verts.push([fC[0] + u[0] * ca + v[0] * sa, fC[1] + u[1] * ca + v[1] * sa, fC[2] + u[2] * ca + v[2] * sa]);
    });
  }
  const a = verts[0], b = verts[1], cpt = verts[2];
  const cr = cross([b[0] - a[0], b[1] - a[1], b[2] - a[2]], [cpt[0] - a[0], cpt[1] - a[1], cpt[2] - a[2]]);
  const face = cr[0] * n[0] + cr[1] * n[1] + cr[2] * n[2] < 0 ? [4, 3, 2, 1, 0] : [0, 1, 2, 3, 4];
  return { verts, faces: [face], rgb: hexToRgb(color), alpha, label: "", center: fC, strokeMode: "edge" };
}

function makeDodecahedronHalf(cx, cy, cz, rIn, half, color, alpha = 0.88, label = "") {
  const s = 2 / Math.sqrt(5), c = 1 / Math.sqrt(5);
  const phi = (1 + Math.sqrt(5)) / 2;
  const rFace = (rIn / phi) / Math.cos((36 * Math.PI) / 180);
  const norms = [];
  if (half === "lower" || half === "all") {
    norms.push([0, -1, 0]);
    [90, 162, 234, 306, 18].forEach((d) => {
      const a = (d * Math.PI) / 180;
      norms.push([s * Math.cos(a), -c, s * Math.sin(a)]);
    });
  }
  if (half === "upper" || half === "all") {
    norms.push([0, 1, 0]);
    [270, 342, 54, 126, 198].forEach((d) => {
      const a = (d * Math.PI) / 180;
      norms.push([s * Math.cos(a), c, s * Math.sin(a)]);
    });
  }

  const verts = [];
  const faces = [];
  const norm = (v) => { const l = Math.hypot(v[0], v[1], v[2]) || 1; return [v[0] / l, v[1] / l, v[2] / l]; };
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];

  norms.forEach((n) => {
    const fC = [cx + n[0] * rIn, cy + n[1] * rIn, cz + n[2] * rIn];
    const idxs = [];
    if (Math.abs(n[1]) > 0.99) {
      const degs = n[1] > 0 ? [234, 306, 18, 90, 162] : [54, 126, 198, 270, 342];
      degs.forEach((d) => {
        const rad = (d * Math.PI) / 180;
        idxs.push(verts.length);
        verts.push([fC[0] + rFace * Math.cos(rad), fC[1], fC[2] + rFace * Math.sin(rad)]);
      });
    } else {
      const u = norm(cross([0, 1, 0], n));
      const v = norm(cross(n, u));
      const degs = n[1] < 0 ? [-54, 18, 90, 162, 234] : [54, 126, 198, 270, 342];
      degs.forEach((d) => {
        const rad = (d * Math.PI) / 180;
        const ca = rFace * Math.cos(rad), sa = rFace * Math.sin(rad);
        idxs.push(verts.length);
        verts.push([fC[0] + u[0] * ca + v[0] * sa, fC[1] + u[1] * ca + v[1] * sa, fC[2] + u[2] * ca + v[2] * sa]);
      });
    }
    const a = verts[idxs[0]], b = verts[idxs[1]], cpt = verts[idxs[2]];
    const cr = cross([b[0] - a[0], b[1] - a[1], b[2] - a[2]], [cpt[0] - a[0], cpt[1] - a[1], cpt[2] - a[2]]);
    faces.push(cr[0] * n[0] + cr[1] * n[1] + cr[2] * n[2] < 0 ? [...idxs].reverse() : idxs);
  });
  return { verts, faces, rgb: hexToRgb(color), alpha, label, center: [cx, cy, cz], strokeMode: "edge" };
}

function transformCam([x, y, z]) {
  const cy = Math.cos(yaw), sy = Math.sin(yaw);
  const cp = Math.cos(pitch), sp = Math.sin(pitch);
  const x1 = x * cy - z * sy;
  const z1 = x * sy + z * cy;
  const y2 = y * cp - z1 * sp;
  const z2 = y * sp + z1 * cp;
  const dist = 265;
  const scale = (dist / (dist + z2)) * zoom;
  return {
    cam: [x1, y2, z2],
    sx: vCanvas.width / 2 + x1 * scale,
    sy: vCanvas.height / 2 - y2 * scale + 14,
    depth: z2,
  };
}

function draw3DScene() {
  if (shakerAnim > 0) shakerAnim = Math.max(0, shakerAnim - 0.025);
  const ex = explode;
  const shakeX = shakerAnim > 0 ? Math.sin(shakerAnim * 28) * 3.5 : 0;
  const pal = PALETTES[paletteKey] || PALETTES.ceramic_aero;
  const shellAlpha = ex > 0.05 ? 0.35 : 0.97;

  // Dual-Screen Aero-Core: Top 30mm Hologram Prism + Front 270deg (-Z) Obsidian OLED Visor + Halo Ring
  const pinY = -18 - ex * 28;
  const dowelPins = [234, 306, 18, 90, 162].map((d) => {
    const r = (d * Math.PI) / 180;
    return makeCylinder(43.2 * Math.cos(r) + shakeX, pinY, 43.2 * Math.sin(r), 1.5, 1.5, 6.0, 10, "#94a3b8", 0.95);
  });

  // Floating Equatorial Halo Ring between Gunmetal Base and Ceramic Upper Shell
  const haloWaist = makePentagonPrism(shakeX, -15.5 + ex * 4, 0, 42.4, 2.1, pal.halo, 0.92, ex > 0.05 ? "Vòng Sáng Halo Cyan" : "");

  // Front angled Screen #2: Obsidian OLED Visor HUD + Sunset-Orange hairline bezel on upper 270 deg (-Z) facet
  const oledTrim = makeFacetPlaneQuad(shakeX, ex * 24, 0, 45.0, 270, true, 35.4, 22.4, 0.45, pal.trim, 0.98, "edge");
  const oledGlass = makeFacetPlaneQuad(shakeX, ex * 24, 0, 45.0, 270, true, 33.0, 20.0, 0.72, "#070b14", 0.99, "edge");
  const wingLeft = makeFacetPlaneQuad(shakeX, ex * 24, 0, 45.0, 198, true, 17.5, 3.2, 0.45, pal.trim, shellAlpha, "edge");
  const wingBack = makeFacetPlaneQuad(shakeX, ex * 24, 0, 45.0, 54, true, 15.5, 2.8, 0.45, pal.wing, shellAlpha, "edge");

  // Top Screen #1: Sculpted Pentagonal Cyber-Crown + 30mm Crystal Pentagonal Prism (matching Aero-Core CAD)
  const topCrown = makePentagonPrism(shakeX, 46.2 + ex * 24, 0, 31.8, 3.2, pal.crown, 0.98, "", "edge");
  const topCrownRing = makePentagonPrism(shakeX, 48.0 + ex * 24, 0, 29.0, 1.0, pal.halo, 0.98, "", "none");
  const topPrism = makePentagonPrism(shakeX, 64.5 + ex * 40, 0, 26.5, 31.0, pal.halo, 0.34, "Màn #1: Lăng Kính Holo", "glass");

  // 3x Blind Top-Down M3 PCB Standoffs (matching CAD STANDOFF_XY for H1..H3) + LiPo cradle + brass M3 spacers
  const pcbStandoffXZ = [
    [-31.0, 7.5],
    [10.5, -26.8],
    [31.0, 7.5],
  ];
  const pcbStandoffs = pcbStandoffXZ.map(([sx, sz], idx) =>
    makeCylinder(
      shakeX + sx,
      -26.5 - ex * 28,
      sz,
      3.7,
      3.7,
      16.5,
      12,
      "#475569",
      1.0,
      ex > 0.05 && idx === 1 ? "3 Trụ Đỡ PCB (M3)" : "",
      "edge"
    )
  );
  const m3PadsAndSpacers = pcbStandoffXZ.flatMap(([sx, sz], idx) => [
    makeCylinder(shakeX + sx, -17.0 - ex * 4, sz, 2.8, 2.8, 2.0, 10, "#f59e0b", 1.0, "", "none"),
    makeCylinder(
      shakeX + sx,
      -10.5 + ex * 4,
      sz,
      2.8,
      2.8,
      11.0,
      6,
      "#eab308",
      1.0,
      ex > 0.05 && idx === 0 ? "Trụ Đồng M3 + Khung Giữa" : "",
      "edge"
    ),
  ]);
  const chamferPcbPts = makeChamferedPentagonPts(41.0, 36.6);

  const parts = [
    // Solid Closed Lower Gunmetal Base + Interlocking 5 Dowel Pins + LiPo + 3x M3 PCB Standoffs
    makeDodecahedronHalf(shakeX, -ex * 28, 0, 45.0, "lower", pal.base, ex > 0.05 ? 0.58 : 1.0, ex > 0.05 ? "Đế Kín + Khay LiPo" : ""),
    ...dowelPins,
    ...pcbStandoffs,
    makeRoundedLoft(shakeX, -31 - ex * 22, 0, 44, 7.0, 35, 1.5, 0.5, 2, 1, "#64748b", 1.0, ex > 0.05 ? "Pin LiPo 103040 3.7V" : "", "edge"),

    // Internal 2-layer chamfered pentagon PCB (62 BOM parts + 3 M3 holes) + Wing boards + Brass M3 Spacers
    makePolygonPrism(shakeX, -17 - ex * 4, 0, chamferPcbPts, 1.8, "#1e4d3b", 1.0, ex > 0.05 ? "PCB Gọt Góc 2L (62 LK)" : "", "edge"),
    ...m3PadsAndSpacers,
    makeRoundedLoft(shakeX, -14.5 - ex * 4, -17, 18, 3.3, 25, 1.0, 0.5, 2, 1, "#94a3b8", 1.0),
    makeRoundedLoft(shakeX, -14.6 - ex * 4, 29, 9.2, 3.2, 7.5, 0.8, 0.4, 2, 1, "#cbd5e1", 1.0, ex > 0.05 ? "Cánh USB-C (J1)" : "", "edge"),
    makeRoundedLoft(14.5 + shakeX, -14.6 - ex * 4, 25, 14.5, 2.2, 13.5, 0.6, 0.4, 2, 1, "#94a3b8", 1.0, ex > 0.05 ? "Cánh MicroSD (J7)" : "", "edge"),

    // Floating Halo Waist + Ceramic Upper Aero Shell + Accents + Dual Screens
    haloWaist,
    makeDodecahedronHalf(shakeX, ex * 24, 0, 45.0, "upper", pal.chassis, shellAlpha, ex > 0.05 ? "Vỏ Ceramic Aero-Core" : ""),
    wingLeft,
    wingBack,
    topCrown,
    topCrownRing,
    oledTrim,
    oledGlass,
    topPrism,
  ];

  // Key directional light in camera space (upper-left-front) + fill light
  const lx = -0.45, ly = 0.68, lz = -0.58;
  const allFaces = [];
  parts.forEach((p) => {
    const tv = p.verts.map(transformCam);
    p.faces.forEach((idxs) => {
      const pts = idxs.map((i) => tv[i]);
      const a = pts[0].cam, b = pts[1].cam, c = pts[2].cam;
      const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2];
      const vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
      const nx = uy * vz - uz * vy;
      const ny = uz * vx - ux * vz;
      const nz = ux * vy - uy * vx;
      const nLen = Math.hypot(nx, ny, nz);
      if (nLen < 1e-6) return;
      const inv = 1 / nLen;
      const nnx = nx * inv, nny = ny * inv, nnz = nz * inv;
      // Backface culling for opaque rounded meshes (camera looks toward +z, outward facing faces have nnz < 0)
      if (p.alpha >= 0.97 && nnz >= 0.04) return;
      const nDotL = Math.max(0, nnx * lx + nny * ly + nnz * lz);
      const spec = p.alpha >= 0.95 ? Math.pow(nDotL, 14) * 0.14 : 0;
      const shade = 0.44 + 0.56 * nDotL;
      const avgDepth = pts.reduce((acc, v) => acc + v.depth, 0) / pts.length;
      allFaces.push({
        pts,
        depth: avgDepth,
        fill: shadeRgb(p.rgb, shade, spec),
        alpha: p.alpha,
        strokeMode: p.strokeMode,
      });
    });
  });
  allFaces.sort((a, b) => b.depth - a.depth);

  vctx.clearRect(0, 0, vCanvas.width, vCanvas.height);

  // Soft studio desk shadow under box
  const shPos = transformCam([0, -45 - ex * 28, 0]);
  const shGrad = vctx.createRadialGradient(shPos.sx, shPos.sy, 12, shPos.sx, shPos.sy, 185);
  shGrad.addColorStop(0, "rgba(2, 6, 23, 0.55)");
  shGrad.addColorStop(1, "rgba(2, 6, 23, 0)");
  vctx.fillStyle = shGrad;
  vctx.beginPath();
  vctx.ellipse(shPos.sx, shPos.sy, 185, 58, 0, 0, Math.PI * 2);
  vctx.fill();

  allFaces.forEach((f) => {
    vctx.save();
    vctx.globalAlpha = f.alpha;
    vctx.fillStyle = f.fill;
    vctx.beginPath();
    vctx.moveTo(f.pts[0].sx, f.pts[0].sy);
    for (let i = 1; i < f.pts.length; i++) vctx.lineTo(f.pts[i].sx, f.pts[i].sy);
    vctx.closePath();
    vctx.fill();
    if (f.strokeMode === "glass") {
      vctx.strokeStyle = "rgba(186, 230, 253, 0.48)";
      vctx.lineWidth = 1.1;
      vctx.stroke();
    } else if (f.strokeMode === "edge") {
      vctx.strokeStyle = "rgba(15, 23, 42, 0.25)";
      vctx.lineWidth = 0.6;
      vctx.stroke();
    } else {
      // Micro anti-seam stroke matching fill eliminates hairline gaps without showing triangle grids
      vctx.strokeStyle = f.fill;
      vctx.lineWidth = 0.7;
      vctx.stroke();
    }
    vctx.restore();
  });

  // Screen #1: Floating Hologram 3D Avatar inside top crystal prism
  const holoPos = transformCam([shakeX, 64.5 + ex * 40 + Math.sin(t * 0.08) * 2.0, 0]);
  vctx.save();
  vctx.font = "bold 17px Consolas, monospace";
  vctx.textAlign = "center";
  vctx.fillStyle = pal.halo;
  vctx.shadowColor = pal.halo;
  vctx.shadowBlur = 14;
  vctx.fillText(Math.sin(t * 0.03) >= 0 ? "><(((o>" : "<o)))><", holoPos.sx, holoPos.sy + 5);
  vctx.restore();

  // Screen #2: Live OLED Status HUD projected flush onto front angled 270deg (-Z) visor
  const scrProj = transformCam(oledGlass.center);
  const scrCamA = transformCam(oledGlass.verts[0]).cam;
  const scrCamB = transformCam(oledGlass.verts[1]).cam;
  const scrCamC = transformCam(oledGlass.verts[2]).cam;
  const sux = scrCamB[0] - scrCamA[0], suy = scrCamB[1] - scrCamA[1];
  const svx = scrCamC[0] - scrCamA[0], svy = scrCamC[1] - scrCamA[1];
  const snz = sux * svy - suy * svx;
  if (snz < 0.05) {
    vctx.save();
    vctx.font = "bold 13px Consolas, monospace";
    vctx.textAlign = "center";
    vctx.fillStyle = "#67e8f9";
    vctx.shadowColor = "#06b6d4";
    vctx.shadowBlur = 10;
    const nowStr = new Date().toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
    vctx.fillText(`${nowStr} • AERO CORE`, scrProj.sx, scrProj.sy);
    vctx.font = "10px Consolas, monospace";
    vctx.fillStyle = pal.trim;
    vctx.fillText("LOCAL AI • HID OK", scrProj.sx, scrProj.sy + 14);
    vctx.restore();
  }

  // Labels on key components
  vctx.font = "bold 11px Segoe UI";
  vctx.fillStyle = "#e2e8f0";
  vctx.textAlign = "center";
  parts.forEach((p) => {
    if (!p.label) return;
    const pt = transformCam(p.center);
    vctx.fillText(p.label, pt.sx, pt.sy);
  });

  requestAnimationFrame(draw3DScene);
}
draw3DScene();

// ---- Tab 3: Interactive PCB Header Wiring (synced with firmware/include/pinout.h) ----
const WIRES = [
  { mod: "tft", modName: "IPS 2.0\" ST7789 (J2)", pin: "VCC", esp: "+3V3", color: "#ef4444", colorName: "Đỏ" },
  { mod: "tft", modName: "IPS 2.0\" ST7789 (J2)", pin: "GND", esp: "GND", color: "#64748b", colorName: "Đen" },
  { mod: "tft", modName: "IPS 2.0\" ST7789 (J2)", pin: "SCLK (33Ω)", esp: "GPIO 9", color: "#f59e0b", colorName: "Vàng" },
  { mod: "tft", modName: "IPS 2.0\" ST7789 (J2)", pin: "MOSI", esp: "GPIO 10", color: "#3b82f6", colorName: "Xanh dương" },
  { mod: "tft", modName: "IPS 2.0\" ST7789 (J2)", pin: "RST", esp: "GPIO 11", color: "#a855f7", colorName: "Tím" },
  { mod: "tft", modName: "IPS 2.0\" ST7789 (J2)", pin: "DC", esp: "GPIO 12", color: "#10b981", colorName: "Xanh lá" },
  { mod: "tft", modName: "IPS 2.0\" ST7789 (J2)", pin: "CS", esp: "GPIO 14", color: "#ec4899", colorName: "Hồng" },
  { mod: "tft", modName: "IPS 2.0\" ST7789 (J2)", pin: "BLK", esp: "GPIO 21", color: "#f97316", colorName: "Cam" },

  { mod: "oled", modName: "OLED 0.96\" HUD (J8 + R14/R15 4.7k)", pin: "VCC", esp: "+3V3", color: "#ef4444", colorName: "Đỏ" },
  { mod: "oled", modName: "OLED 0.96\" HUD (J8 + R14/R15 4.7k)", pin: "GND", esp: "GND", color: "#64748b", colorName: "Đen" },
  { mod: "oled", modName: "OLED 0.96\" HUD (J8 + R14/R15 4.7k)", pin: "SDA", esp: "GPIO 6", color: "#22d3ee", colorName: "Xanh ngọc" },
  { mod: "oled", modName: "OLED 0.96\" HUD (J8 + R14/R15 4.7k)", pin: "SCL", esp: "GPIO 7", color: "#eab308", colorName: "Vàng" },

  { mod: "mic", modName: "Micro INMP441 (J3 + SW3)", pin: "VDD (qua SW3)", esp: "+3V3", color: "#ef4444", colorName: "Đỏ" },
  { mod: "mic", modName: "Micro INMP441 (J3 + SW3)", pin: "GND & L/R", esp: "GND", color: "#64748b", colorName: "Đen" },
  { mod: "mic", modName: "Micro INMP441 (J3 + SW3)", pin: "SCK", esp: "GPIO 42", color: "#f59e0b", colorName: "Vàng" },
  { mod: "mic", modName: "Micro INMP441 (J3 + SW3)", pin: "WS", esp: "GPIO 41", color: "#3b82f6", colorName: "Xanh dương" },
  { mod: "mic", modName: "Micro INMP441 (J3 + SW3)", pin: "SD (qua công tắc đáy)", esp: "GPIO 40", color: "#a855f7", colorName: "Tím" },

  { mod: "amp", modName: "Loa MAX98357A (J4 + J6)", pin: "VIN", esp: "VSYS", color: "#ef4444", colorName: "Đỏ" },
  { mod: "amp", modName: "Loa MAX98357A (J4 + J6)", pin: "GND", esp: "GND", color: "#64748b", colorName: "Đen" },
  { mod: "amp", modName: "Loa MAX98357A (J4 + J6)", pin: "BCLK", esp: "GPIO 38", color: "#f59e0b", colorName: "Vàng" },
  { mod: "amp", modName: "Loa MAX98357A (J4 + J6)", pin: "LRC", esp: "GPIO 39", color: "#10b981", colorName: "Xanh lá" },
  { mod: "amp", modName: "Loa MAX98357A (J4 + J6)", pin: "DIN", esp: "GPIO 48", color: "#f97316", colorName: "Cam" },

  { mod: "wing", modName: "Cánh USB-C (J1) & SD (J7)", pin: "USB D+/D-", esp: "GPIO 20/19", color: "#38bdf8", colorName: "Xanh cyan" },
  { mod: "wing", modName: "Cánh MicroSD HSPI (J7)", pin: "CS / MOSI / CLK / MISO", esp: "GPIO 15/16/17/18", color: "#a855f7", colorName: "Tím" },
  { mod: "wing", modName: "Touch (J9) & Halo LED1..4", pin: "TOUCH / HALO", esp: "GPIO 5 / GPIO 4", color: "#ec4899", colorName: "Hồng" },
  { mod: "wing", modName: "Hall 3.3V (J5) & Đo nguồn (R12/R13)", pin: "HALL / VSYS÷2", esp: "GPIO 1 / GPIO 3", color: "#84cc16", colorName: "Xanh chanh" },
];

function renderWiring(filterMod = "all") {
  const tbody = document.querySelector("#wiringTable tbody");
  tbody.innerHTML = "";
  const list = filterMod === "all" ? WIRES : WIRES.filter((w) => w.mod === filterMod);
  list.forEach((w) => {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${w.modName}</td><td><code>${w.pin}</code></td><td><code>${w.esp}</code></td><td><span class="wire-dot" style="background:${w.color}"></span>${w.colorName}</td>`;
    tbody.appendChild(tr);
  });

  const svg = document.getElementById("wiringSvg");
  const modNodes = {
    tft: { x: 35, y: 20, w: 185, h: 155, title: "IPS 2.0\" ST7789 (J2)", fill: "#0f2942" },
    oled: { x: 35, y: 195, w: 185, h: 95, title: "OLED 0.96\" I2C (J8)", fill: "#0e332c" },
    wing: { x: 35, y: 310, w: 185, h: 115, title: "USB-C / SD / Touch (J1/J7/J9)", fill: "#1e293b" },
    mic: { x: 500, y: 35, w: 185, h: 155, title: "Micro INMP441 (J3)", fill: "#2b1947" },
    amp: { x: 500, y: 225, w: 185, h: 175, title: "Loa MAX98357A (J4)", fill: "#3b1721" },
  };
  let html = `
    <rect x="275" y="65" width="170" height="330" rx="12" fill="#172554" stroke="#38bdf8" stroke-width="2" />
    <text x="360" y="96" fill="#fff" font-size="14" font-weight="bold" text-anchor="middle">ESP32-S3-WROOM-1</text>
    <text x="360" y="116" fill="#93c5fd" font-size="11" text-anchor="middle">(PCB Ngũ Giác • 2 Lớp)</text>
  `;
  Object.entries(modNodes).forEach(([k, m]) => {
    const dim = filterMod !== "all" && filterMod !== k ? 0.25 : 1.0;
    html += `<g class="svg-mod" data-mod="${k}" style="cursor:pointer;opacity:${dim}">
      <rect x="${m.x}" y="${m.y}" width="${m.w}" height="${m.h}" rx="10" fill="${m.fill}" stroke="#64748b" stroke-width="1.5"/>
      <text x="${m.x + m.w / 2}" y="${m.y + 22}" fill="#f8fafc" font-size="11.5" font-weight="bold" text-anchor="middle">${m.title}</text>
    </g>`;
  });

  const counters = { tft: 0, oled: 0, wing: 0, mic: 0, amp: 0 };
  WIRES.forEach((w) => {
    const idx = counters[w.mod]++;
    const m = modNodes[w.mod];
    const isLeft = m.x < 275;
    const x1 = isLeft ? m.x + m.w : m.x;
    const x2 = isLeft ? 275 : 445;
    const y1 = m.y + 40 + idx * 14;
    const y2 = isLeft
      ? (w.mod === "tft" ? 132 + idx * 14 : w.mod === "oled" ? 255 + idx * 14 : 335 + idx * 16)
      : (w.mod === "mic" ? 140 + idx * 16 : 250 + idx * 16);
    const dim = filterMod !== "all" && filterMod !== w.mod ? 0.12 : 0.95;
    const cx = (x1 + x2) / 2;
    html += `<path d="M ${x1} ${y1} C ${cx} ${y1}, ${cx} ${y2}, ${x2} ${y2}" fill="none" stroke="${w.color}" stroke-width="2.2" opacity="${dim}"/>`;
    if (filterMod === "all" || filterMod === w.mod) {
      html += `<text x="${isLeft ? x1 - 6 : x1 + 6}" y="${y1 + 3}" fill="#cbd5e1" font-size="9.5" text-anchor="${isLeft ? "end" : "start"}">${w.pin}</text>`;
      html += `<text x="${isLeft ? x2 + 6 : x2 - 6}" y="${y2 + 3}" fill="#7ee8fa" font-size="9.5" text-anchor="${isLeft ? "start" : "end"}">${w.esp}</text>`;
    }
  });
  svg.innerHTML = html;
  svg.querySelectorAll(".svg-mod").forEach((g) => {
    g.onclick = () => selectWiringFilter(g.dataset.mod);
  });
}

function selectWiringFilter(mod) {
  document.querySelectorAll("#wiringFilters .pill").forEach((p) => {
    p.classList.toggle("active", p.dataset.mod === mod);
  });
  renderWiring(mod);
}
document.querySelectorAll("#wiringFilters .pill").forEach((p) => {
  p.onclick = () => selectWiringFilter(p.dataset.mod);
});
renderWiring("all");

// ---- Tab 4: Shopping Checklist (synced with hardware procurement Excel) ----
const BOM_ITEMS = [
  { id: "pcb_2l", name: "Đặt PCB 2 Lớp + Hàn SMT cơ bản (Chính + USB-C + SD Wing)", kw: "JLCPCB 2-layer ENIG/HASL + LCSC BOM (gerbers.zip)", qty: 3, price: 280000, note: "Gửi 3 file Gerber: chính + USB-C + SD wing" },
  { id: "esp32", name: "Module ESP32-S3-WROOM-1 (N16R8)", kw: "ESP32-S3-WROOM-1-N16R8 C2913202", qty: 1, price: 85000, note: "Hàn sẵn trên bo chính (U1)" },
  { id: "prism", name: "Lăng kính bán mạ 30×30×30 mm (hoặc in SLA trong + phim)", kw: "Beam splitter cube 30mm / lăng kính tách chùm 30x30", qty: 1, price: 120000, note: "Màn #1 đỉnh vương miện" },
  { id: "tft", name: "Màn hình IPS 2.0\" 320×240 ST7789 SPI (8 pin)", kw: "Màn hình IPS 2.0 inch 240x320 ST7789 8 pin", qty: 1, price: 105000, note: "Gắn lên header J2 (có 33Ω chống nhiễu SCLK)" },
  { id: "oled", name: "Màn hình OLED 0.96\" SSD1306 I2C (4 pin)", kw: "OLED 0.96 inch I2C SSD1306 128x64", qty: 1, price: 55000, note: "Màn #2 mặt trước J8 (có R14/R15 4.7k pull-up)" },
  { id: "mic", name: "Module Micro I2S INMP441", kw: "INMP441 MEMS I2S module đã hàn chân", qty: 1, price: 45000, note: "Cắm header J3 (qua công tắc gạt SW3). Bo mic nằm sau bo OLED: dán vòng mút 0,5 mm vào đầu ống dẫn âm rồi ép bo lên" },
  { id: "mic_sw", name: "Công tắc gạt mini SS12D00G4 (tắt mic, đặt chìm dưới đáy đế)", kw: "Công tắc gạt SS12D00G4 3 chân", qty: 1, price: 10000, note: "Chân giữa → J3 chân 5 (MIC_SD); chân ngoài phía dấu | → SD của INMP441; chân ngoài phía dấu o → GND. SW3 trên bo để ON" },
  { id: "amp", name: "Module Ampli I2S MAX98357A + Loa 28mm 4Ω 3W", kw: "MAX98357A I2S + loa 4ohm 3W 28mm", qty: 1, price: 65000, note: "Cắm J4 và loa vào J6" },
  { id: "lipo", name: "Pin LiPo 103040 3.7V 1200mAh + Cáp JST-PH 2.0", kw: "Pin LiPo 103040 3.7V jack PH 2.0", qty: 1, price: 75000, note: "Sạc TP4056 (~500mA) gắn vào J10. Dò dây đỏ (+) trùng dấu + trên bo trước khi cắm" },
  { id: "hall", name: "Cảm biến Hall chạy được 3.3V (DRV5023 / A3213 / AH180) + nam châm nhỏ", kw: "Cảm biến Hall DRV5023 TO-92 / AH180", qty: 1, price: 15000, note: "Cắm J5. Không dùng A3144 (cần ≥ 4.5V, J5 chỉ cấp 3.3V)" },
  { id: "print3d", name: "In 3D Vỏ Aero-Core + Đế Gunmetal + Đai Halo trong + Nắp giữ pin (6 STL Tab 2)", kw: "Dịch vụ in 3D PLA Ceramic / PETG trong suốt", qty: 1, price: 150000, note: "Kèm 3 ốc M2.5×12 đáy + 3 trụ đồng M3 đực-cái 10mm + 3 ốc M3 bắt khung giữa. Đai halo in nhựa trong, không sơn" },
];

function renderBom() {
  const saved = JSON.parse(localStorage.getItem("holopet_bom_v1") || "{}");
  const tbody = document.querySelector("#bomTable tbody");
  tbody.innerHTML = "";
  let checkedCount = 0;
  let totalCost = 0;
  BOM_ITEMS.forEach((item) => {
    const isChecked = !!saved[item.id];
    if (isChecked) checkedCount++;
    totalCost += item.price;
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><input type="checkbox" data-id="${item.id}" ${isChecked ? "checked" : ""}/></td>
      <td><strong>${item.name}</strong></td>
      <td><code>${item.kw}</code></td>
      <td>${item.qty}</td>
      <td>${item.price.toLocaleString("vi-VN")}đ</td>
      <td>${item.note}</td>
    `;
    tr.querySelector("input").onchange = (e) => {
      saved[item.id] = e.target.checked;
      localStorage.setItem("holopet_bom_v1", JSON.stringify(saved));
      renderBom();
    };
    tbody.appendChild(tr);
  });
  document.getElementById("bomProgress").textContent = `${checkedCount}/${BOM_ITEMS.length}`;
  document.getElementById("bomCost").textContent = `${totalCost.toLocaleString("vi-VN")}đ`;
}
renderBom();

// ---- Tab 5: Live PCB Viewer & Re-router ----
let activePcbLayer = "/pcb/ai_holopet_2d.svg";
let lastPcbUpdated = -1;

function applyPcbZoom() {
  const slider = document.getElementById("pcbZoom");
  const img = document.getElementById("pcbLive2dImg");
  const label = document.getElementById("pcbZoomVal");
  if (!slider || !img || !label) return;
  label.textContent = `${slider.value}%`;
  img.style.width = `${slider.value}%`;
}

function refreshPcbImages(ts) {
  const suffix = ts ? `?t=${ts}` : "";
  const live2d = document.getElementById("pcbLive2dImg");
  if (live2d) live2d.src = `${activePcbLayer}${suffix}`;
  const iso = document.getElementById("pcbImgIso");
  const top = document.getElementById("pcbImgTop");
  const bot = document.getElementById("pcbImgBottom");
  if (iso) iso.src = `/pcb/ai_holopet_3d_iso.png${suffix}`;
  if (top) top.src = `/pcb/ai_holopet_3d_top.png${suffix}`;
  if (bot) bot.src = `/pcb/ai_holopet_3d_bottom.png${suffix}`;
}

document.querySelectorAll("[data-pcb-layer]").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("[data-pcb-layer]").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    activePcbLayer = btn.dataset.pcbLayer;
    refreshPcbImages(lastPcbUpdated > 0 ? lastPcbUpdated : Date.now());
  });
});

const pcbZoomEl = document.getElementById("pcbZoom");
if (pcbZoomEl) {
  pcbZoomEl.addEventListener("input", applyPcbZoom);
  applyPcbZoom();
}

const rebuildBtn = document.getElementById("btnRebuildPcb");
if (rebuildBtn) {
  rebuildBtn.addEventListener("click", async () => {
    const sure = window.confirm(
      "Chạy lại AI đi dây PCB?\n\n" +
      "Thao tác này dựng lại sơ đồ và bo mạch từ đầu, đi dây lại, rồi GHI ĐÈ file PCB, Gerber, STEP và ảnh 3D " +
      "đang có trong hardware/pcb. Bản hiện tại sẽ mất nếu bạn chưa sao lưu, và quá trình chạy nhiều phút."
    );
    if (!sure) return;
    rebuildBtn.disabled = true;
    rebuildBtn.textContent = "Đang khởi chạy AI...";
    let problem = "";
    try {
      const res = await fetch("/api/pcb/rebuild", { method: "POST", headers: authHeaders() });
      if (!res.ok) {
        problem = await httpErrorText(res);
      } else {
        const data = await res.json();
        if (data.already_running) problem = "AI đi dây đang chạy sẵn — hãy chờ lượt hiện tại xong.";
        else if (!data.started) problem = data.error || "server không khởi chạy được pipeline PCB.";
      }
    } catch (err) {
      problem = `mất kết nối tới server (${err.message || err}).`;
    }
    if (problem) window.alert(`Chưa chạy lại được AI đi dây:\n${problem}`);
    setTimeout(() => {
      rebuildBtn.disabled = false;
      rebuildBtn.textContent = "▶ Chạy lại AI Đi Dây (Xem Trực Tiếp)";
    }, 1500);
  });
}

async function pollPcbLive() {
  const badgeEl = document.getElementById("pcbDrcBadge");
  try {
    const res = await fetch("/api/pcb/live", { headers: authHeaders() });
    if (!res.ok) {
      if (badgeEl) {
        badgeEl.textContent = (res.status === 401 || res.status === 403)
          ? "Cần nhập Token để xem trạng thái PCB"
          : `Lỗi đọc trạng thái PCB (HTTP ${res.status})`;
      }
      return;
    }
    const data = await res.json();
    const stageEl = document.getElementById("pcbStageText");
    const progEl = document.getElementById("pcbProgressBar");
    const pctEl = document.getElementById("pcbProgressLabel");
    const logEl = document.getElementById("pcbLiveLogs");

    if (stageEl) stageEl.textContent = data.stage || "Chờ lệnh";
    const pct = Math.max(0, Math.min(100, Number(data.progress || 0)));
    if (progEl) progEl.style.width = `${pct}%`;
    if (pctEl) pctEl.textContent = `${pct}%`;
    if (logEl && Array.isArray(data.logs)) {
      logEl.textContent = data.logs.join("\n") || "Chưa có log.";
      logEl.scrollTop = logEl.scrollHeight;
    }
    if (badgeEl) {
      const drc = data.drc || {};
      const erc = data.erc || {};
      if (typeof drc.violation_count === "number") {
        const ercText = typeof erc.violation_count === "number" ? `ERC: ${erc.violation_count} • ` : "";
        const parText = typeof drc.schematic_parity_count === "number" ? ` • Parity: ${drc.schematic_parity_count}` : "";
        badgeEl.textContent = `${ercText}DRC: ${drc.violation_count} • Unconn: ${drc.unconnected_count ?? 0}${parText}`;
      } else {
        badgeEl.textContent = data.state === "running" ? "Đang đi dây trực tiếp..." : "Chưa kiểm tra DRC";
      }
    }
    if (rebuildBtn) {
      const busy = data.state === "running" || data.process_running;
      rebuildBtn.disabled = !!busy;
      rebuildBtn.textContent = busy ? "Đang đi dây trực tiếp..." : "▶ Chạy lại AI Đi Dây (Xem Trực Tiếp)";
    }
    if (typeof data.updated_at === "number" && data.updated_at !== lastPcbUpdated) {
      lastPcbUpdated = data.updated_at;
      refreshPcbImages(lastPcbUpdated || Date.now());
    }
  } catch (_) {
    if (badgeEl) badgeEl.textContent = "Mất kết nối server — trạng thái PCB chưa cập nhật";
  }
}

// Sample-rate conversion with a windowed-sinc low-pass (Blackman window, 32 zero crossings a side).
// Dropping samples (the old 48 kHz -> 16 kHz code kept every third one) folds everything above
// 8 kHz back into the speech band as noise, which hurts both speech-to-text and the voice lock.
// The cutoff sits just under the new Nyquist so the stop band starts at it; done in plain JS so
// the result is the same in every browser (Web Audio leaves its own resampling quality unspecified).
function _resampleLowPass(input, srcRate, dstRate) {
  if (!input || input.length === 0) return new Float32Array(1);
  if (srcRate === dstRate) return input;
  const step = srcRate / dstRate;                                 // input samples per output sample
  const cutoff = 0.5 * Math.min(1, dstRate / srcRate) * 0.92;     // cycles per input sample
  const half = Math.ceil(32 / (2 * cutoff));                      // kernel half-width in input samples
  const weightAt = (d) => {                                       // kernel value d input samples from the output instant
    if (Math.abs(d) >= half) return 0;
    const x = 2 * Math.PI * cutoff * d;
    const t = (Math.PI * d) / half;
    return (Math.abs(x) < 1e-9 ? 1 : Math.sin(x) / x) * (0.42 + 0.5 * Math.cos(t) + 0.08 * Math.cos(2 * t));
  };
  // Output instants land on a repeating set of sub-sample offsets (1 for 48 kHz -> 16 kHz, 160 for
  // 44.1 kHz), so each offset's kernel is built once instead of running sin/cos for every tap.
  const whole = Number.isInteger(srcRate) && Number.isInteger(dstRate);
  let g = srcRate;
  for (let b = dstRate; whole && b; ) [g, b] = [b, g % b];        // greatest common divisor
  const offsets = whole ? dstRate / g : 0;
  const stride = whole ? srcRate / g : 0;
  const cache = whole && offsets <= 4096 ? new Array(offsets) : null;
  const scratch = new Float64Array(2 * half);
  const kernelFor = (frac, slot) => {
    if (cache && cache[slot]) return cache[slot];
    const k = cache ? (cache[slot] = new Float64Array(2 * half)) : scratch;
    for (let j = 0; j < k.length; j++) k[j] = weightAt(j - half + 1 - frac);
    return k;
  };
  const outLen = Math.max(1, Math.round(input.length / step));
  const out = new Float32Array(outLen);
  for (let i = 0; i < outLen; i++) {
    let base;                                                     // last input sample at or before the output instant
    let frac;                                                     // how far past it the instant lies (0..1)
    let slot = 0;
    if (cache) {
      const pos = i * stride;
      slot = pos % offsets;
      base = (pos - slot) / offsets;
      frac = slot / offsets;
    } else {
      base = Math.floor(i * step);
      frac = i * step - base;
    }
    const kernel = kernelFor(frac, slot);
    const n0 = base - half + 1;                                   // input index of kernel[0]
    const kFirst = Math.max(0, -n0);
    const kLast = Math.min(kernel.length - 1, input.length - 1 - n0);
    let acc = 0;
    let weightSum = 0;
    for (let k = kFirst; k <= kLast; k++) {
      acc += input[n0 + k] * kernel[k];
      weightSum += kernel[k];
    }
    out[i] = weightSum !== 0 ? acc / weightSum : 0;               // unity gain at DC, also at the clip edges
  }
  return out;
}

function _encodeWav16kMono(floatSamples, srcRate) {
  const targetRate = 16000;
  const pcm = _resampleLowPass(floatSamples, srcRate, targetRate);
  const outLen = pcm.length;
  const buf = new ArrayBuffer(44 + outLen * 2);
  const view = new DataView(buf);
  const wrStr = (off, s) => { for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i)); };
  wrStr(0, "RIFF");
  view.setUint32(4, 36 + outLen * 2, true);
  wrStr(8, "WAVE");
  wrStr(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, targetRate, true);
  view.setUint32(28, targetRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  wrStr(36, "data");
  view.setUint32(40, outLen * 2, true);
  for (let i = 0; i < outLen; i++) {
    const s = Math.max(-1, Math.min(1, pcm[i]));
    view.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([buf], { type: "audio/wav" });
}

async function recordWav16k(durationMs = 3000) {
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    throw new Error("Trình duyệt không hỗ trợ ghi âm micro (cần HTTPS hoặc localhost).");
  }
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  const AudioCtx = window.AudioContext || window.webkitAudioContext;
  const ctx = new AudioCtx();
  const src = ctx.createMediaStreamSource(stream);
  const proc = ctx.createScriptProcessor(4096, 1, 1);
  const chunks = [];
  let totalLen = 0;
  proc.onaudioprocess = (ev) => {
    const ch = ev.inputBuffer.getChannelData(0);
    chunks.push(new Float32Array(ch));
    totalLen += ch.length;
  };
  src.connect(proc);
  proc.connect(ctx.destination);
  await new Promise((r) => setTimeout(r, durationMs));
  try { proc.disconnect(); src.disconnect(); } catch (_) {}
  stream.getTracks().forEach((tr) => tr.stop());
  const sampleRate = ctx.sampleRate || 48000;
  try { await ctx.close(); } catch (_) {}
  const merged = new Float32Array(totalLen);
  let off = 0;
  for (const c of chunks) { merged.set(c, off); off += c.length; }
  return _encodeWav16kMono(merged, sampleRate);
}

async function refreshVoiceProfile() {
  const badge = document.getElementById("voiceLockBadge");
  if (!badge) return;
  try {
    const res = await fetch("/api/voice/profile", { headers: authHeaders() });
    if (res.status === 401 || res.status === 403) {
      badge.textContent = "Khóa giọng: Cần Token";
      return;
    }
    if (!res.ok) {
      badge.textContent = `Khóa giọng: Lỗi server (HTTP ${res.status})`;
      return;
    }
    const p = await res.json();
    const be = p.active_backend || p.backend || "auto";
    if (!p.neural_ready) {
      badge.textContent = `Khóa giọng: Thiếu model neural (${be})`;
    } else if (!p.enrolled) {
      badge.textContent = `Khóa giọng: Chưa có mẫu (${be} • ngưỡng ${p.threshold})`;
    } else {
      const lockState = p.verify_enabled ? "ĐANG BẬT" : "ĐÃ LƯU (tắt lọc)";
      badge.textContent = `Khóa giọng: ${p.sample_count} mẫu • ${be} (ngưỡng ${p.threshold}) • ${lockState}`;
    }
  } catch (_) {
    badge.textContent = "Khóa giọng: Lỗi kết nối";
  }
}

const btnEnrollVoice = document.getElementById("btnEnrollVoice");
const btnTestVoice = document.getElementById("btnTestVoice");
const btnResetVoice = document.getElementById("btnResetVoice");
if (btnEnrollVoice) {
  btnEnrollVoice.addEventListener("click", async () => {
    btnEnrollVoice.disabled = true;
    btnEnrollVoice.textContent = "🎙️ Đang thu 3s...";
    try {
      const wavBlob = await recordWav16k(3000);
      const res = await fetch("/api/voice/enroll", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "audio/wav" }),
        body: wavBlob,
      });
      if (!res.ok) throw new Error(await httpErrorText(res));
      const data = await res.json();
      appendChat("bot", `Đã lưu mẫu giọng #${data.sample_count} (${data.backend}). Hãy thu 2–3 lần để ổn định nhất nhé!`);
      await refreshVoiceProfile();
    } catch (err) {
      appendChat("bot", `Lỗi đăng ký giọng: ${err.message || err}`);
    } finally {
      btnEnrollVoice.disabled = false;
      btnEnrollVoice.textContent = "🎙️ Đăng ký giọng (3s)";
    }
  });
}
if (btnTestVoice) {
  btnTestVoice.addEventListener("click", async () => {
    btnTestVoice.disabled = true;
    btnTestVoice.textContent = "🧪 Đang thu 2.5s...";
    try {
      const wavBlob = await recordWav16k(2500);
      const res = await fetch("/api/voice/verify", {
        method: "POST",
        headers: authHeaders({ "Content-Type": "audio/wav" }),
        body: wavBlob,
      });
      if (!res.ok) throw new Error(await httpErrorText(res));
      const data = await res.json();
      if (data.reason === "speaker_neural_model_unavailable") {
        appendChat("bot", "⚠️ Thiếu model neural CAM++ ONNX — hãy chạy `python scripts/download_speaker_model.py` trong agent-server.");
      } else if (data.reason === "voice_profile_not_enrolled") {
        appendChat("bot", "Chưa có mẫu giọng nào được đăng ký. Bấm 'Đăng ký giọng (3s)' trước nhé.");
      } else if (data.verified) {
        const marginNote = (typeof data.score === "number" && data.score < (data.threshold || 0.55) + 0.08) ? " (biên mỏng — hãy thu thêm 1–2 mẫu trong môi trường thực tế)" : "";
        appendChat("bot", `✅ KHỚP CHỦ MÁY — điểm=${data.score} / ngưỡng=${data.threshold} (${data.duration_s || "?"}s • 0 token LLM)${marginNote}`);
      } else {
        appendChat("bot", `❌ BỊ CHẶN (${data.reason}) — điểm=${data.score} / ngưỡng=${data.threshold}`);
      }
    } catch (err) {
      appendChat("bot", `Lỗi thử nhận diện: ${err.message || err}`);
    } finally {
      btnTestVoice.disabled = false;
      btnTestVoice.textContent = "🧪 Thử nhận diện";
    }
  });
}
if (btnResetVoice) {
  btnResetVoice.addEventListener("click", async () => {
    const sure = window.confirm(
      "Xóa toàn bộ mẫu giọng đã đăng ký?\n\n" +
      "Không khôi phục được. Nếu đang bật khóa giọng, Tomi sẽ bỏ qua mọi lệnh giọng nói cho tới khi bạn đăng ký lại."
    );
    if (!sure) return;
    try {
      const res = await fetch("/api/voice/profile", { method: "DELETE", headers: authHeaders() });
      if (!res.ok) throw new Error(await httpErrorText(res));
      appendChat("bot", "Đã xóa toàn bộ mẫu giọng đã đăng ký.");
      await refreshVoiceProfile();
    } catch (err) {
      appendChat("bot", `Lỗi xóa mẫu: ${err.message || err}`);
    }
  });
}
refreshVoiceProfile();

pollPcbLive();
setInterval(pollPcbLive, 1000);
