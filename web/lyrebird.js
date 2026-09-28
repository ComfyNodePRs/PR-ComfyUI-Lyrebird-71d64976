import { app } from "../../scripts/app.js";

import { getSchema } from "./api.js";
import { applyMacro, blendParams, clampParam, neutral, rebase } from "./blend.js";
import { MACRO_SPEC, STAGE_UI, TXT, control, fmt, knob, slider } from "./controls.js";
import { LivePreview } from "./loop.js";
import { PresetBar } from "./presets-ui.js";

const stylesheet = document.createElement("link");
stylesheet.rel = "stylesheet";
stylesheet.href = new URL("./lyrebird.css", import.meta.url).href;
document.head.append(stylesheet);

let schemaRequest = null;
const loadSchema = () => (schemaRequest ??= getSchema());
const NO_MACROS = { gender: 0, age: 0 };

class Panel {
    constructor(node, schema) {
        this.node = node;
        this.schema = schema;
        this.S = neutral(schema);
        this.bypass = new Set();
        this.macros = { ...NO_MACROS };
        this.cur = null;
        this.base = null;
        this.blendP = null;
        this.blendT = 0.3;
        this.refreshers = [];
        this.paramsW = node.widgets.find((w) => w.name === "params");
        this.root = document.createElement("div");
        this.root.className = "lyrebird";
        // Keys typed into the panel must not reach ComfyUI's shortcuts (Delete removes the node).
        this.root.addEventListener("keydown", (e) => e.stopPropagation());
        this.build();
    }

    spec(k) { return this.schema.params[k] ?? MACRO_SPEC[k]; }
    get(k) { return k in MACRO_SPEC ? this.macros[k] : this.S[k]; }

    differs(k, a, b) {
        const s = this.spec(k);
        return typeof a === "boolean" ? a !== b : Math.abs(a - b) > (s.step ?? 0) / 2 + 1e-9;
    }
    dirty(k) { return this.differs(k, this.get(k), this.spec(k).neutral); }
    modified() {
        const base = this.base ?? neutral(this.schema), heard = this.effective();
        return Object.keys(this.schema.params).some((k) => this.differs(k, heard[k], base[k]));
    }

    effective() {
        const p = { ...this.S };
        for (const [k, s] of Object.entries(this.schema.params)) if (this.bypass.has(s.stage)) p[k] = s.neutral;
        return p;
    }

    liveId() {
        if (this.node.lyrebirdKey) return this.node.lyrebirdKey;
        // A key restored from a saved workflow may have been copied from another node or workflow.
        const id = this.node.properties?.lyrebird_id, wf = app.rootGraph?.id;
        const ours = typeof id === "string" && (id === String(this.node.id) || id.endsWith(`:${this.node.id}`));
        return ours && (!wf || id.startsWith(`${wf}:`)) ? id : null;
    }

    onRefresh(fn) { this.refreshers.push(fn); }
    refresh() { for (const fn of this.refreshers) fn(); }

    changed() {
        this.paramsW.value = JSON.stringify({ ...this.S, bypass: [...this.bypass] });
        this.node.properties.lyrebird_ui = { name: this.cur?.name ?? null, blend_with: this.blendP?.name ?? null, blend: this.blendT, macros: this.macros };
        this.refresh();
        this.live.paramsChanged();
        this.node.setDirtyCanvas(true, true);
    }

    set(k, v) {
        if (k in MACRO_SPEC) {
            const s = MACRO_SPEC[k], nv = Math.min(s.max, Math.max(s.min, Math.round(v / s.step) * s.step));
            this.S = applyMacro(this.schema, this.S, k, nv - this.macros[k]);
            this.macros = { ...this.macros, [k]: nv };
        } else {
            this.S = { ...this.S, [k]: clampParam(this.schema, k, v) };
        }
        this.changed();
    }

    setBypass(stage, off) {
        off ? this.bypass.add(stage) : (this.bypass.delete(stage), this.bypass.delete("output"));
        this.changed();
    }

    target() {
        const a = { ...neutral(this.schema), ...(this.cur?.params ?? {}) };
        return this.blendP ? blendParams(this.schema, a, this.blendP.params, this.blendT) : a;
    }

    load(preset) {
        this.cur = preset;
        this.blendP = null;
        this.base = this.target();
        this.S = { ...this.base };
        this.macros = { ...NO_MACROS };
        this.changed();
    }

    reblend() {
        const next = this.target();
        this.S = rebase(this.schema, this.S, this.base ?? next, next);
        this.base = next;
        this.changed();
    }

    reset() {
        this.S = { ...(this.base ?? neutral(this.schema)) };
        this.macros = { ...NO_MACROS };
        this.changed();
    }

    bypassAll() {
        const stages = [...Object.keys(STAGE_UI), "output"], all = stages.every((s) => this.bypass.has(s));
        this.bypass = new Set(all ? [] : stages);
        this.changed();
    }

    randomize() {
        for (const k of ["pitch_st", "formant", "drive_db", "reverb_mix", "echo_mix", "chorus_mix", "bass_db", "treble_db"]) {
            const s = this.schema.params[k];
            this.S = { ...this.S, [k]: clampParam(this.schema, k, this.S[k] + (Math.random() - 0.5) * (s.max - s.min) * 0.15) };
        }
        this.changed();
    }

    // Reads the saved state back. Deliberately no changed(): opening a
    // workflow must not rewrite it.
    async restore() {
        const parse = (w) => {
            try {
                const v = JSON.parse(w.value || "{}");
                return v && typeof v === "object" ? v : {};
            } catch {
                return {};
            }
        };
        const raw = parse(this.paramsW), ui = this.node.properties?.lyrebird_ui ?? {};
        this.S = Object.fromEntries(Object.entries(this.schema.params)
            .map(([k, s]) => [k, !(k in raw) ? s.neutral
                : s.kind === "bool" || s.kind === "choice" ? clampParam(this.schema, k, raw[k])
                    : Number.isFinite(raw[k]) ? Math.min(s.max, Math.max(s.min, raw[k])) : s.neutral]));
        this.bypass = new Set(Array.isArray(raw.bypass) ? raw.bypass.filter((s) => s in STAGE_UI || s === "output") : []);
        await this.bar.ready;
        const find = (name) => (name && this.bar.all().find((p) => p.name.toLowerCase() === String(name).toLowerCase())) || null;
        this.cur = find(ui.name);
        this.blendP = find(ui.blend_with);
        this.blendT = typeof ui.blend === "number" ? ui.blend : 0.3;
        this.macros = Object.fromEntries(Object.entries(MACRO_SPEC).map(([k, s]) =>
            [k, Number.isFinite(ui.macros?.[k]) ? Math.min(s.max, Math.max(s.min, ui.macros[k])) : s.neutral]));
        this.base = this.cur ? this.target() : null;
        this.refresh();
    }

    resize() {
        this.node.setSize([this.node.size[0], this.node.computeSize()[1]]);
        this.node.setDirtyCanvas(true, true);
    }

    card(stage) {
        const ui = STAGE_UI[stage], el = document.createElement("div");
        el.className = "card";
        el.style.setProperty("--sc", ui.color);
        el.innerHTML = `<div class="ch"><span class="car">▸</span><span>${ui.icon}</span><span class="ct">${ui.title}</span><span class="sum"></span><label class="tog" title="Turn this stage on or off"><input type="checkbox" checked><i></i></label></div><div class="cb"></div>`;
        const body = el.querySelector(".cb");
        ui.main.forEach((k) => body.append(control(this, k)));
        if (ui.more.length) {
            const adv = document.createElement("div");
            adv.className = "adv";
            ui.more.forEach((k) => adv.append(control(this, k)));
            body.append(adv);
        }
        el.querySelector(".ch").onclick = (e) => {
            if (e.target.closest(".tog")) return;
            const wasOpen = el.classList.contains("open");
            this.root.querySelectorAll(".card").forEach((c) => c.classList.remove("open"));
            if (!wasOpen) el.classList.add("open");
            this.resize();
        };
        const toggleInput = el.querySelector(".tog input");
        toggleInput.onchange = () => this.setBypass(stage, !toggleInput.checked);
        const keys = [...(ui.summary ?? []), ...ui.main.flatMap((k) => (k === "eq" ? ["bass_db", "presence_db", "treble_db"] : [k])), ...ui.more];
        this.onRefresh(() => {
            const changed = keys.filter((k) => this.dirty(k));
            el.querySelector(".sum").textContent = changed.map((k) => `${TXT[k][0]} ${fmt(this.spec(k), k, this.get(k))}`).join(" · ") || "—";
            el.classList.toggle("active", changed.length > 0);
            el.classList.toggle("off", this.bypass.has(stage));
            toggleInput.checked = !this.bypass.has(stage);
        });
        return el;
    }

    build() {
        const title = (text) => Object.assign(document.createElement("div"), { className: "sec-title", textContent: text });
        const identity = document.createElement("div");
        identity.className = "idk";
        ["pitch_st", "formant", "gender", "age"].forEach((k) => identity.append(knob(this, k)));
        const cards = document.createElement("div");
        cards.className = "cards";
        Object.keys(STAGE_UI).forEach((s) => cards.append(this.card(s)));
        const output = document.createElement("div");
        output.className = "outs2";
        output.append(slider(this, "mix"), slider(this, "gain_db"));
        this.onRefresh(() => output.classList.toggle("off", this.bypass.has("output")));
        this.bar = new PresetBar(this);
        this.live = new LivePreview(this);
        this.root.append(this.bar.el, title("Voice identity"), identity,
            title("Effects chain (processed top → bottom)"), cards, output, this.live.el);
    }
}

app.registerExtension({
    name: "lyrebird.voicefx",
    async beforeRegisterNodeDef(nodeType, nodeData) {
        if (nodeData.name !== "LyrebirdVoiceFX") return;

        const onNodeCreated = nodeType.prototype.onNodeCreated;
        nodeType.prototype.onNodeCreated = function () {
            const result = onNodeCreated?.apply(this, arguments);
            const params = this.widgets?.find((w) => w.name === "params");
            if (params) params.hidden = true;
            loadSchema().then((schema) => {
                this.lyrebird = new Panel(this, schema);
                this.addDOMWidget("lyrebird", "lyrebird-panel", this.lyrebird.root, {
                    serialize: false,
                    getMinHeight: () => this.lyrebird.root.scrollHeight + 10,
                });
                this.lyrebird.restore();
                // A node restored from a workflow keeps its saved width. The height follows the
                // panel: its early layout passes measure it too tall, and a node never shrinks
                // back on its own.
                if (!this.lyrebirdConfigured) this.setSize([470, this.size[1]]);
                this.lyrebird.sizer = new ResizeObserver(() => this.lyrebird.resize());
                this.lyrebird.sizer.observe(this.lyrebird.root);
            }).catch((err) => console.error("lyrebird: could not load the schema", err));
            return result;
        };

        const onConfigure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function () {
            const result = onConfigure?.apply(this, arguments);
            this.lyrebirdConfigured = true;
            this.lyrebird?.restore();
            return result;
        };

        const onExecuted = nodeType.prototype.onExecuted;
        nodeType.prototype.onExecuted = function (output) {
            onExecuted?.apply(this, arguments);
            if (!output?.lyrebird) return;
            this.properties.lyrebird_id = this.lyrebirdKey = output.lyrebird[0]?.id;
            this.lyrebird?.live.inputReady();
        };

        const onRemoved = nodeType.prototype.onRemoved;
        nodeType.prototype.onRemoved = function () {
            this.lyrebird?.live.stop();
            this.lyrebird?.live.ctx?.close();
            this.lyrebird?.bar.listeners.abort();
            this.lyrebird?.sizer.disconnect();
            return onRemoved?.apply(this, arguments);
        };
    },
});
