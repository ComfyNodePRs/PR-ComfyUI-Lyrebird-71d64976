// Control builders for the Voice FX panel. Each builder registers its own
// refresh with panel.onRefresh, so panel.refresh() redraws every control.
import { drawEQ } from "./eq.js";

// key: [friendly label, technical term, plain-language tooltip]
export const TXT = {
 pitch_st:['Pitch','semitones','How high or low the voice is. −12 = one octave down.'],
 formant:['Size','formant','Body size of the voice: left = giant, right = tiny. Pitch stays the same.'],
 gender:['Gender','macro','Moves Pitch and Size together: left = masculine, right = feminine.'],
 age:['Age','macro','Left = child, right = elderly. Moves Pitch, Size, Wobble and Breath.'],
 robot:['Robot','monotone','Flattens the melody of the voice until it sounds like a machine.'],
 breath:['Breath','aperiodicity','Adds air to the voice: whispery, tired or ghostly.'],
 vibrato_depth:['Wobble','vibrato depth','Shaky voice, like an elderly person or a singer.'],
 vibrato_rate:['Wobble speed','vibrato rate','How fast the voice shakes.'],
 speed:['Speed','resample','Faster + higher (chipmunk) or slower + deeper, like a tape.'],
 stretch:['Tempo','time-stretch','Talk faster or slower without changing the pitch.'],
 reverse:['Reverse','','Plays the audio backwards.'],
 bass_db:['Bass','shelf 150 Hz','Boom and weight in the voice.'],
 presence_db:['Presence','peak 4 kHz','Clarity: makes words cut through.'],
 treble_db:['Treble','shelf 8 kHz','Brightness and air. Too much = hiss.'],
 low_cut_hz:['Low cut','high-pass','Removes lows below this frequency. Thin voice, like a phone.'],
 high_cut_hz:['High cut','low-pass','Removes highs above this frequency. Muffled, far away, underwater.'],
 drive_db:['Drive','saturation','Growl and distortion, like shouting into a broken speaker.'],
 bitcrush_bits:['Bitcrush','bit depth','Lo-fi digital crunch, like old video games.'],
 ring_mix:['Metal','ring mod','Metallic, robotic ring on the voice.'],
 ring_hz:['Metal tone','ring freq','Low = rough monster, high = alien bell.'],
 chorus_mix:['Chorus','','Sounds like several voices at once.'],
 chorus_rate:['Chorus speed','LFO rate','How fast the chorus voices drift.'],
 tremolo_depth:['Tremolo','amp LFO','Volume pulses up and down.'],
 tremolo_rate:['Tremolo speed','LFO rate','How fast the volume pulses.'],
 compress:['Punch','compression','Evens out loud and quiet parts. Radio-announcer voice.'],
 echo_mix:['Echo','delay mix','Repeats your voice, like shouting in a canyon.'],
 echo_ms:['Echo time','delay','Time between repeats.'],
 echo_feedback:['Repeats','feedback','How many times the echo comes back.'],
 reverb_mix:['Reverb','wet','Puts the voice in a room, hall or cave.'],
 reverb_size:['Room size','decay','Small bathroom up to a huge cathedral.'],
 reverb_damping:['Damping','HF damping','How dull the reflections are. High = soft walls.'],
 mix:['Effect amount','dry / wet','0 = original voice, 1 = fully processed.'],
 gain_db:['Volume','output gain','Final loudness. A limiter prevents clipping.'],
};

export const MACRO_SPEC = {
    gender: { min: -1, max: 1, step: 0.01, neutral: 0 },
    age: { min: -1, max: 1, step: 0.01, neutral: 0 },
};

export const STAGE_UI = {
    voice: { title: "Voice", icon: "🗣", color: "#a78bfa", main: ["robot", "breath"], more: ["vibrato_depth", "vibrato_rate"], summary: ["pitch_st", "formant"] },
    time: { title: "Time", icon: "⏱", color: "#60a5fa", main: ["speed", "reverse"], more: ["stretch"] },
    tone: { title: "Tone", icon: "🎚", color: "#34d399", main: ["eq"], more: ["low_cut_hz", "high_cut_hz"] },
    grit: { title: "Grit", icon: "🔥", color: "#fb923c", main: ["drive_db"], more: ["bitcrush_bits", "ring_mix", "ring_hz"] },
    modulation: { title: "Modulation", icon: "〰", color: "#f472b6", main: ["chorus_mix", "tremolo_depth"], more: ["chorus_rate", "tremolo_rate"] },
    dynamics: { title: "Dynamics", icon: "🗜", color: "#facc15", main: ["compress"], more: [] },
    space: { title: "Space", icon: "🏛", color: "#22d3ee", main: ["echo_mix", "reverb_mix"], more: ["echo_ms", "echo_feedback", "reverb_size", "reverb_damping"] },
};

const UNIT = { pitch_st: "st", formant: "×", speed: "×", stretch: "×", vibrato_depth: "st", vibrato_rate: "Hz",
    chorus_rate: "Hz", tremolo_rate: "Hz", ring_hz: "Hz", low_cut_hz: "Hz", high_cut_hz: "Hz", echo_ms: "ms", bitcrush_bits: "bit" };
const ENTITIES = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

export const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ENTITIES[c]);

// Mirrors presets.slugify, minus its hashed fallback: names with no ASCII letters only clash on the name itself.
const RESERVED = new Set(["con", "prn", "aux", "nul", ..."123456789".split("").flatMap((i) => [`com${i}`, `lpt${i}`])]);
export function slugify(name) {
    const slug = name.normalize("NFKD").replace(/[^\x00-\x7f]/g, "").toLowerCase()
        .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 80);
    return RESERVED.has(slug) ? `${slug}-preset` : slug || null;
}
const dec = (step) => (step >= 1 ? 0 : step >= 0.1 ? 1 : 2);

export function fmt(s, k, v) {
    if ((k === "low_cut_hz" && v === 0) || (k === "high_cut_hz" && v >= 20000) || (k === "bitcrush_bits" && v >= 16)) return "off";
    if (s.kind === "bool") return v ? "on" : "off";
    const u = k.endsWith("_db") ? "dB" : UNIT[k] ?? "";
    if (u === "Hz" && v >= 1000) return `${(v / 1000).toFixed(1)}k`;
    const sign = (k.endsWith("_db") || k === "pitch_st" || k in MACRO_SPEC) && v > 0 ? "+" : "";
    return sign + (+v).toFixed(dec(s.step ?? 1)) + (u === "×" ? "×" : u ? ` ${u}` : "");
}

const label = (k) => `${TXT[k][0]}${TXT[k][1] ? `<small>${TXT[k][1]}</small>` : ""}`;

function editable(panel, em, k) {
    em.title = "Click to type a value";
    em.onpointerdown = (e) => e.stopPropagation();
    em.onclick = (e) => {
        e.preventDefault(); e.stopPropagation();
        const input = document.createElement("input");
        input.type = "number"; input.className = "num"; input.step = panel.spec(k).step ?? 1; input.value = +panel.get(k);
        input.onpointerdown = input.ondblclick = (ev) => ev.stopPropagation();
        em.style.display = "none"; em.after(input); input.focus(); input.select();
        let done = false;
        const finish = (ok) => {
            if (done) return;
            done = true;
            const v = input.value;
            input.remove(); em.style.display = "";
            if (ok && v !== "") panel.set(k, +v);
        };
        input.onkeydown = (ev) => { if (ev.key === "Enter") finish(true); if (ev.key === "Escape") finish(false); };
        input.onblur = () => finish(true);
    };
}

const pol=(a,r=19)=>[25+r*Math.sin(a*Math.PI/180),25-r*Math.cos(a*Math.PI/180)];
function arc(a0,a1){const [x0,y0]=pol(a0),[x1,y1]=pol(a1);return `M${x0} ${y0}A19 19 0 ${Math.abs(a1-a0)>180?1:0} ${a1>a0?1:0} ${x1} ${y1}`}

export function knob(panel, k) {
    const s = panel.spec(k), range = s.max - s.min, el = document.createElement("div");
    el.className = `knob${k in MACRO_SPEC ? " macro" : ""}`;
    el.title = TXT[k][2];
    el.innerHTML = `<svg viewBox="0 0 50 50"><path class="trk" d="${arc(-135, 135)}"/><path class="val"/><circle class="cap" cx="25" cy="25" r="13"/><line class="ptr" x1="25" y1="25"/></svg><div class="kv"></div><div class="kl">${label(k)}</div>`;
    editable(panel, el.querySelector(".kv"), k);
    let y0 = null, v0 = 0;
    el.onpointerdown = (e) => { e.stopPropagation(); el.setPointerCapture(e.pointerId); y0 = e.clientY; v0 = panel.get(k); };
    el.onpointermove = (e) => { if (y0 !== null) panel.set(k, v0 + ((y0 - e.clientY) / 160) * range * (e.shiftKey ? 0.2 : 1)); };
    el.onpointerup = () => { y0 = null; };
    el.ondblclick = () => panel.set(k, s.neutral);
    el.onwheel = (e) => {
        e.preventDefault(); e.stopPropagation();
        panel.set(k, panel.get(k) - Math.sign(e.deltaY) * s.step * (range / s.step > 100 ? 5 : 1));
    };
    panel.onRefresh(() => {
        const ang = (x) => -135 + (270 * (x - s.min)) / range, a0 = ang(s.neutral), a1 = ang(panel.get(k));
        el.querySelector(".val").setAttribute("d", Math.abs(a1 - a0) < 0.5 ? "" : arc(a0, a1));
        const [x, y] = pol(a1, 11), ptr = el.querySelector(".ptr");
        ptr.setAttribute("x2", x); ptr.setAttribute("y2", y);
        el.querySelector(".kv").textContent = fmt(s, k, panel.get(k));
    });
    return el;
}

function rangeControl(panel, k, className, html) {
    const s = panel.spec(k), el = document.createElement("div");
    el.className = className; el.title = TXT[k][2]; el.innerHTML = html(s);
    const input = el.querySelector("input"), em = el.querySelector("em");
    input.oninput = () => panel.set(k, +input.value);
    input.onpointerdown = (e) => e.stopPropagation();
    el.ondblclick = () => panel.set(k, s.neutral);
    editable(panel, em, k);
    panel.onRefresh(() => {
        input.value = panel.get(k);
        em.textContent = fmt(s, k, panel.get(k));
        el.classList.toggle("dirty", panel.dirty(k));
    });
    return el;
}

export const slider = (panel, k) => rangeControl(panel, k, "sl", (s) =>
    `<span>${label(k)}</span><input type="range" min="${s.min}" max="${s.max}" step="${s.step}"><em></em>`);

export const fader = (panel, k) => rangeControl(panel, k, "vf", (s) =>
    `<em></em><input type="range" min="${s.min}" max="${s.max}" step="${s.step}"><span>${label(k)}</span>`);

export function segmented(panel, k) {
    const s = panel.spec(k), el = document.createElement("div");
    el.className = "seg";
    el.innerHTML = `<span title="${esc(TXT[k][2])}">${label(k)}</span><div class="opts">${s.choices.map((v) => `<button data-v="${v}">${fmt(s, k, v)}</button>`).join("")}</div>`;
    el.onclick = (e) => { if (e.target.dataset.v) panel.set(k, +e.target.dataset.v); };
    panel.onRefresh(() => {
        el.classList.toggle("dirty", panel.dirty(k));
        el.querySelectorAll("button").forEach((b) => b.classList.toggle("on", +b.dataset.v === panel.get(k)));
    });
    return el;
}

export function toggle(panel, k, text) {
    const el = document.createElement("button");
    el.className = "tb"; el.textContent = text; el.title = TXT[k][2];
    el.onclick = () => panel.set(k, !panel.get(k));
    panel.onRefresh(() => el.classList.toggle("on", !!panel.get(k)));
    return el;
}

function eqBlock(panel) {
    const el = document.createElement("div");
    el.innerHTML = '<canvas class="eqc" width="820" height="150"></canvas><div class="eq"></div>';
    ["bass_db", "presence_db", "treble_db"].forEach((k) => el.querySelector(".eq").append(fader(panel, k)));
    panel.onRefresh(() => drawEQ(el.querySelector("canvas"), panel.effective(), STAGE_UI.tone.color));
    return el;
}

export function control(panel, k) {
    if (k === "eq") return eqBlock(panel);
    if (k === "reverse") return toggle(panel, k, "⇆ Reverse");
    if (k === "bitcrush_bits") return segmented(panel, k);
    return slider(panel, k);
}
