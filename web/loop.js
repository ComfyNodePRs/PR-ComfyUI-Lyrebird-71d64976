// Live loop: plays the loop region on repeat and swaps in re-rendered audio at
// the playhead with a short crossfade, so tweaks are heard without re-queuing.
import { fetchInput, fetchPreview } from "./api.js";

const DEFAULT_S = 10;
const MIN_REGION_S = 0.2;
const XFADE_S = 0.01;
const DEBOUNCE_MS = 150;
const NO_INPUT = "Run the workflow once to enable live preview.";

function slice(ctx, buffer, start, end) {
    const a = Math.floor(start * buffer.sampleRate), b = Math.floor(end * buffer.sampleRate);
    const out = ctx.createBuffer(buffer.numberOfChannels, Math.max(1, b - a), buffer.sampleRate);
    for (let c = 0; c < buffer.numberOfChannels; c++) out.copyToChannel(buffer.getChannelData(c).subarray(a, b), c);
    return out;
}

function fadeOut(voice, t) {
    voice.gain.gain.setValueAtTime(voice.gain.gain.value, t);
    voice.gain.gain.linearRampToValueAtTime(0, t + XFADE_S);
    voice.src.stop(t + XFADE_S);
}

function peaks(buffer, width) {
    const data = buffer.getChannelData(0), out = new Float32Array(Math.max(1, width)), step = data.length / out.length;
    for (let i = 0; i < out.length; i++) {
        let m = 0;
        for (let j = Math.floor(i * step); j < Math.min(data.length, Math.floor((i + 1) * step)); j++) m = Math.max(m, Math.abs(data[j]));
        out[i] = m;
    }
    return out;
}

export class LivePreview {
    constructor(panel) {
        this.panel = panel;
        this.ctx = null;
        this.original = null;
        this.region = [0, DEFAULT_S];
        this.loopOriginal = null;
        this.processed = null;
        this.ab = "processed";
        this.playing = false;
        this.voice = null;
        this.el = document.createElement("div");
        this.el.innerHTML = `
          <div class="wrow">
            <div class="wave"><canvas width="760" height="112"></canvas><div class="lbl"></div></div>
            <div class="meters" title="Input / output level at the playhead. Red LED = clipping.">
              <div class="m" data-m="in"><span class="led"></span><div class="bar"><i></i></div><em>-∞</em><b>IN</b></div>
              <div class="m" data-m="out"><span class="led"></span><div class="bar"><i></i></div><em>-∞</em><b>OUT</b></div>
            </div>
          </div>
          <div class="actions">
            <button class="ib pri" data-act="loop" disabled>🔁 Loop</button>
            <button class="ib" data-act="ab">A/B: <b>Processed</b></button>
            <button class="ib" data-act="reset">↺ Reset</button>
            <span class="sp"></span>
            <button class="ib" data-act="bypass">⌀ Bypass all</button>
          </div>
          <div class="msg err" data-role="error"></div>
          <div class="foot">${NO_INPUT}</div>`;
        this.canvas = this.el.querySelector("canvas");
        this.wire();
        this.inputReady();
    }

    $(selector) { return this.el.querySelector(selector); }
    nodeId() { return this.panel.liveId(); }
    error(message) { this.$('[data-role="error"]').textContent = message || ""; }

    wire() {
        this.el.addEventListener("click", (e) => {
            const act = e.target.closest("[data-act]")?.dataset.act;
            ({
                loop: () => this.toggle(),
                ab: () => this.flipAB(),
                reset: () => this.panel.reset(),
                bypass: () => this.panel.bypassAll(),
            })[act]?.();
        });
        const cv = this.canvas;
        const timeAt = (e) => {
            const r = cv.getBoundingClientRect();
            return Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * this.original.duration;
        };
        cv.onpointerdown = (e) => {
            if (!this.original) return;
            e.stopPropagation();
            cv.setPointerCapture(e.pointerId);
            this.anchor = timeAt(e);
            this.region = [this.anchor, this.anchor];
            this.draw();
        };
        cv.onpointermove = (e) => {
            if (this.anchor == null) return;
            const t = timeAt(e);
            this.region = [Math.min(this.anchor, t), Math.max(this.anchor, t)];
            this.draw();
        };
        cv.onpointerup = () => {
            if (this.anchor == null) return;
            this.anchor = null;
            if (this.region[1] - this.region[0] < MIN_REGION_S) this.region = [0, Math.min(DEFAULT_S, this.original.duration)];
            this.newRegion();
        };
    }

    async inputReady() {
        let wav = null;
        try {
            if (this.nodeId()) wav = await fetchInput(this.nodeId());
        } catch (e) {
            this.error(e.message);
            return;
        }
        const loop = this.$('[data-act="loop"]');
        if (!wav) {
            loop.disabled = true;
            loop.title = NO_INPUT;
            this.$(".foot").textContent = NO_INPUT;
            return;
        }
        this.ctx ??= new AudioContext();
        try {
            this.original = await this.ctx.decodeAudioData(wav);
        } catch (e) {
            this.error(`Could not decode the cached input: ${e.message}`);
            return;
        }
        loop.disabled = false;
        loop.title = "Play the loop region on repeat; changes are heard live";
        this.$(".foot").textContent = "Drag on the waveform to set the loop region (max 30 s, the cached input). Nothing is re-queued.";
        this.region = [Math.min(this.region[0], this.original.duration), Math.min(this.region[1], this.original.duration)];
        if (this.region[1] - this.region[0] < MIN_REGION_S) this.region = [0, Math.min(DEFAULT_S, this.original.duration)];
        this.newRegion();
    }

    newRegion() {
        this.abort?.abort();
        clearTimeout(this.timer);
        this.loopOriginal = slice(this.ctx, this.original, ...this.region);
        this.processed = null;
        if (this.playing) {
            this.play(this.loopOriginal, 0);
            this.render();
        }
        this.draw();
    }

    current() {
        return this.ab === "processed" && this.processed ? this.processed : this.loopOriginal;
    }

    play(buffer, offset) {
        const t = this.ctx.currentTime, src = this.ctx.createBufferSource(), gain = this.ctx.createGain();
        const start = offset % buffer.duration;
        src.buffer = buffer;
        src.loop = true;
        src.connect(gain).connect(this.ctx.destination);
        gain.gain.setValueAtTime(0, t);
        gain.gain.linearRampToValueAtTime(1, t + XFADE_S);
        src.start(t, start);
        if (this.voice) fadeOut(this.voice, t);
        this.voice = { src, gain, buffer, startedAt: t - start };
    }

    position() {
        const v = this.voice;
        return v ? (this.ctx.currentTime - v.startedAt) % v.buffer.duration : 0;
    }

    swap(buffer) {
        if (this.playing) this.play(buffer, Math.min(this.position(), buffer.duration - 0.001));
    }

    async toggle() {
        if (this.playing) { this.stop(); return; }
        await this.ctx.resume();
        this.playing = true;
        this.$('[data-act="loop"]').textContent = "⏹ Stop";
        this.play(this.current(), 0);
        if (!this.processed) this.render();
        this.tick();
    }

    stop() {
        if (this.voice) {
            fadeOut(this.voice, this.ctx.currentTime);
            this.voice = null;
        }
        this.playing = false;
        this.$('[data-act="loop"]').textContent = "🔁 Loop";
        this.draw();
    }

    flipAB() {
        this.ab = this.ab === "processed" ? "original" : "processed";
        this.$('[data-act="ab"] b').textContent = this.ab === "processed" ? "Processed" : "Original";
        if (this.loopOriginal) this.swap(this.current());
        this.draw();
    }

    paramsChanged() {
        if (!this.playing) {
            this.abort?.abort();
            this.processed = null;
            return;
        }
        clearTimeout(this.timer);
        this.timer = setTimeout(() => this.render(), DEBOUNCE_MS);
    }

    async render() {
        this.abort?.abort();
        const ctl = (this.abort = new AbortController());
        const p = this.panel;
        try {
            const wav = await fetchPreview({ node_id: this.nodeId(), params: { ...p.S, bypass: [...p.bypass] },
                start: this.region[0], end: this.region[1] }, ctl.signal);
            if (!wav || ctl.signal.aborted) return;
            const processed = await this.ctx.decodeAudioData(wav);
            if (ctl.signal.aborted) return;
            this.processed = processed;
            this.el.querySelectorAll(".m").forEach((m) => m.classList.remove("clip"));
            this.error("");
            if (this.ab === "processed") this.swap(this.processed);
            this.draw();
        } catch (e) {
            if (e.name !== "AbortError") this.error(`Live preview: ${e.message}`);
        }
    }

    tick() {
        if (!this.playing) return;
        const pos = this.position();
        this.meter("in", this.loopOriginal, pos);
        this.meter("out", this.processed, pos);
        this.draw(pos);
        requestAnimationFrame(() => this.tick());
    }

    meter(which, buffer, pos) {
        const el = this.$(`[data-m="${which}"]`);
        let peak = 0;
        if (buffer && pos < buffer.duration) {
            const i0 = Math.floor(pos * buffer.sampleRate);
            for (let c = 0; c < buffer.numberOfChannels; c++) {
                const d = buffer.getChannelData(c);
                for (let i = i0; i < Math.min(d.length, i0 + 1024); i++) peak = Math.max(peak, Math.abs(d[i]));
            }
        }
        const db = peak > 1e-5 ? 20 * Math.log10(peak) : -Infinity;
        const bar = el.querySelector("i");
        bar.style.height = `${Math.max(0, Math.min(100, ((db + 60) / 60) * 100))}%`;
        bar.style.background = db > -1 ? "#ef4444" : db > -12 ? "#eab308" : "#22c55e";
        el.querySelector("em").textContent = Number.isFinite(db) ? db.toFixed(0) : "-∞";
        if (db >= -0.1) el.classList.add("clip");
    }

    draw(pos = null) {
        const c = this.canvas.getContext("2d"), W = this.canvas.width, H = this.canvas.height, mid = H / 2;
        c.clearRect(0, 0, W, H);
        const label = this.$(".wave .lbl");
        if (!this.original) { label.textContent = ""; return; }
        const dur = this.original.duration, x = (t) => (t / dur) * W;
        c.fillStyle = "#ffffff12";
        c.fillRect(x(this.region[0]), 0, x(this.region[1]) - x(this.region[0]), H);
        this.peakCache ??= new WeakMap();
        const peaksOf = (buffer, width) => {
            const hit = this.peakCache.get(buffer);
            if (hit && hit.length === Math.max(1, width)) return hit;
            const fresh = peaks(buffer, width);
            this.peakCache.set(buffer, fresh);
            return fresh;
        };
        const bars = (arr, x0, fill) => {
            c.fillStyle = fill;
            arr.forEach((v, i) => { const h = Math.min(1, v) * mid * 0.92; c.fillRect(x0 + i, mid - h, 1, h * 2); });
        };
        const orig = { arr: peaksOf(this.original, W), x0: 0 };
        const proc = this.processed ? { arr: peaksOf(this.processed, Math.round(x(this.processed.duration))), x0: x(this.region[0]) } : null;
        const gradient = c.createLinearGradient(0, 0, W, 0);
        gradient.addColorStop(0, "#a78bfa");
        gradient.addColorStop(1, "#22d3ee");
        const front = this.ab === "processed" && proc ? proc : orig, back = front === orig ? proc : orig;
        if (back) bars(back.arr, back.x0, "#4a4a4a55");
        bars(front.arr, front.x0, front === orig ? "#9ca3af" : gradient);
        if (pos !== null) { c.fillStyle = "#fff"; c.fillRect(x(this.region[0] + pos), 0, 2, H); }
        label.innerHTML = this.ab === "processed" ? "<b>Processed</b> over original" : "Original over <b>processed</b>";
    }
}
