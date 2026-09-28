// Preset bar: ◀ ▶ stepping, the preset popover (tabs, search, tiles, blend ⊕,
// delete 🗑), the blend bar, the save dialog and import/export.
import { deletePreset, getPresets, savePreset } from "./api.js";
import { esc, slugify } from "./controls.js";

export const CATS = ["All", "★ Mine", "Creatures", "Characters", "Sci-fi", "Spooky", "Devices", "Places", "Fun"];
const ICONS = ['⭐','🎤','🤖','👹','🐉','👻','👽','🦊','🐺','🦁','🐸','🐱','🧙','🧛','🧟','🦸','🎭','🎃','💀','🔥','⚡','🌊','🌙','🎸','📻','🚀','👾','🍄','🐍','🗿'];

const byCategory = (a, b) => CATS.indexOf(a.category) - CATS.indexOf(b.category);

export class PresetBar {
    constructor(panel) {
        this.panel = panel;
        this.list = { builtin: [], user: [] };
        this.cat = "All";
        this.query = "";
        this.el = document.createElement("div");
        this.el.innerHTML = `
          <div class="rackhdr">
            <button class="ib" data-act="prev" title="Previous preset">◀</button>
            <button class="pbtn"><span class="big"></span><span><span class="nm"></span> <span class="mod"></span><br><span class="cat"></span></span><span class="cv">▾</span></button>
            <button class="ib" data-act="next" title="Next preset">▶</button>
            <button class="ib" data-act="save" title="Save as my preset">💾</button>
            <button class="ib" data-act="rand" title="Randomize">🎲</button>
          </div>
          <div class="msg err" data-role="error"></div>
          <div class="blend hidden"><span data-bl="a"></span><input type="range" min="0" max="100" step="1"><span data-bl="b"></span><em></em><button title="Remove blend">✕</button></div>
          <div class="pop hidden">
            <div class="tabs"></div>
            <input class="search" placeholder="🔍  Search presets…">
            <div class="grid"></div>
            <div class="actions"><button class="ib" data-act="import">⤒ Import</button><button class="ib" data-act="export">⤓ Export current</button><span class="hint">Hover a tile, <b>⊕</b> = blend with current</span></div>
          </div>`;
        this.pop = this.el.querySelector(".pop");
        this.grid = this.el.querySelector(".grid");
        this.wire();
        this.ready = this.reload();
        panel.onRefresh(() => this.render());
    }

    $(selector) { return this.el.querySelector(selector); }

    all() {
        return [...[...this.list.builtin].sort(byCategory), ...this.list.user];
    }

    error(message) {
        if (message) this.close();
        this.$('[data-role="error"]').textContent = message || "";
    }

    async reload() {
        try {
            this.list = await getPresets();
            this.error("");
        } catch (e) {
            this.error(`Could not load presets: ${e.message}`);
        }
        const p = this.panel, same = (o) => (o && this.all().find((x) => x.slug === o.slug && x.builtin === o.builtin)) || null;
        p.cur = same(p.cur);
        p.blendP = same(p.blendP);
        this.render();
        return this.list;
    }

    close() { this.pop.classList.add("hidden"); }

    wire() {
        const p = this.panel;
        this.$(".pbtn").onclick = () => { this.pop.classList.toggle("hidden"); this.render(); };
        // composedPath: the tabs re-render on click, so e.target may already be detached.
        this.listeners = new AbortController();
        document.addEventListener("click", (e) => {
            if (!e.composedPath().some((n) => n === this.pop || n === this.$(".pbtn"))) this.close();
        }, { signal: this.listeners.signal });
        this.$(".tabs").onclick = (e) => { if (e.target.dataset.cat) { this.cat = e.target.dataset.cat; this.render(); } };
        this.$(".search").oninput = (e) => { this.query = e.target.value; this.render(); };
        this.grid.onclick = (e) => {
            const tile = e.target.closest(".tile");
            if (!tile) return;
            const preset = this.all()[+tile.dataset.i];
            if (e.target.classList.contains("del")) { this.remove(preset); return; }
            if (e.target.classList.contains("bl")) { p.blendP = preset; p.reblend(); } else p.load(preset);
            this.close();
        };
        const blend = this.$(".blend");
        blend.querySelector("input").oninput = (e) => { p.blendT = e.target.value / 100; p.reblend(); };
        blend.querySelector("button").onclick = () => { p.blendP = null; p.reblend(); };
        this.el.addEventListener("click", (e) => {
            const act = e.target.closest("[data-act]")?.dataset.act;
            const list = this.all(), i = list.indexOf(p.cur), n = list.length;
            ({
                prev: () => n && p.load(list[(Math.max(i, 0) - 1 + n) % n]),
                next: () => n && p.load(list[(i + 1) % n]),
                save: () => this.openSave(),
                rand: () => p.randomize(),
                import: () => this.importFile(),
                export: () => this.exportCurrent(),
            })[act]?.();
        });
    }

    render() {
        const p = this.panel, c = p.cur;
        this.$(".pbtn .big").textContent = c ? c.icon : "🎙";
        this.$(".pbtn .nm").textContent = c ? c.name : "No preset";
        this.$(".pbtn .mod").textContent = p.modified() ? "● modified" : "";
        this.$(".pbtn .cat").textContent = !c ? "" : c.builtin ? `${c.category} · built-in, read-only`
            : `★ Mine${c.based_on ? ` · based on ${c.based_on}` : ""}`;
        const blend = this.$(".blend");
        blend.classList.toggle("hidden", !(c && p.blendP));
        if (c && p.blendP) {
            blend.querySelector('[data-bl="a"]').textContent = `${c.icon} ${c.name}`;
            blend.querySelector('[data-bl="b"]').textContent = `${p.blendP.icon} ${p.blendP.name}`;
            blend.querySelector("input").value = Math.round(p.blendT * 100);
            blend.querySelector("em").textContent = `${Math.round(p.blendT * 100)}%`;
        }
        if (!this.pop.classList.contains("hidden")) this.renderGrid();
    }

    renderGrid() {
        const p = this.panel, q = this.query.trim().toLowerCase(), list = this.all();
        this.$(".tabs").innerHTML = CATS.map((c) => `<span class="tab${c === this.cat ? " on" : ""}" data-cat="${c}">${c}</span>`).join("");
        const shown = list.filter((x) => (q ? `${x.name} ${x.category}`.toLowerCase().includes(q)
            : this.cat === "All" || (this.cat === "★ Mine" ? !x.builtin : x.category === this.cat)));
        this.grid.innerHTML = shown.map((x) => {
            const tip = x.builtin ? "Built-in (read-only)" : x.based_on ? `Based on ${x.based_on}` : "Your preset";
            return `<div class="tile${x === p.cur ? " on" : ""}${x === p.blendP ? " blend" : ""}" data-i="${list.indexOf(x)}" title="${esc(tip)}">`
                + (p.cur && x !== p.cur ? '<span class="bl" title="Blend with current preset">⊕</span>' : "")
                + (x.builtin ? "" : '<span class="del" title="Delete my preset">🗑</span>')
                + `<span class="e">${esc(x.icon)}</span><span class="n">${esc(x.name)}</span></div>`;
        }).join("") || '<div class="empty">No presets here yet. Tweak the dials and hit 💾.</div>';
    }

    async remove(preset) {
        if (!confirm(`Delete your preset "${preset.name}"?`)) return;
        const p = this.panel;
        try {
            await deletePreset(preset.slug);
        } catch (e) {
            this.error(`Delete failed: ${e.message}`);
            return;
        }
        if (p.cur === preset) { p.cur = null; p.base = null; }
        if (p.blendP === preset) p.blendP = null;
        await this.reload();
        p.changed();
    }

    heard() {
        const p = this.panel, params = p.effective();
        return Object.fromEntries(Object.keys(p.schema.params)
            .filter((k) => p.differs(k, params[k], p.spec(k).neutral)).map((k) => [k, params[k]]));
    }

    exportCurrent() {
        const c = this.panel.cur, name = c ? c.name : "My voice";
        const data = { name, category: "Mine", icon: c ? c.icon : "⭐", params: this.heard() };
        const a = document.createElement("a");
        a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
        a.download = `${slugify(name) ?? "voice"}.json`;
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href));
    }

    importFile() {
        const input = Object.assign(document.createElement("input"), { type: "file", accept: ".json,application/json" });
        input.onchange = async () => {
            let data;
            try {
                data = JSON.parse(await input.files[0].text());
                const saved = await savePreset({ name: data.name, icon: data.icon, params: data.params || {}, based_on: data.based_on });
                this.cat = "★ Mine";
                await this.reload();
                this.panel.load(this.all().find((x) => !x.builtin && x.slug === saved.slug) ?? null);
            } catch (e) {
                const name = String(data?.name ?? "").trim().toLowerCase();
                const mine = e.status === 409 && this.all().some((x) => !x.builtin && x.name.toLowerCase() === name);
                this.error(mine ? `Import failed: you already have "${data.name.trim()}". Rename the preset in the file, or delete yours first.`
                    : `Import failed: ${e.message}`);
            }
        };
        input.click();
    }

    openSave() {
        const p = this.panel, c = p.cur, b = p.blendP;
        const based = !c ? "" : b ? `${c.name} + ${b.name} ${Math.round(p.blendT * 100)}%` : c.builtin ? c.name : c.based_on || c.name;
        let icon = c ? c.icon : "⭐";
        const wrap = document.createElement("div");
        wrap.className = "lyrebird";
        wrap.innerHTML = `<div class="modal"><div class="box">
            <h3>💾 Save as my preset</h3>
            <label>Name<input type="text" maxlength="64"></label>
            <div style="color:#aaa">Icon</div>
            <div class="icons">${ICONS.map((i) => `<span class="${i === icon ? "on" : ""}">${i}</span>`).join("")}</div>
            <div class="based"></div><div class="msg"></div>
            <div class="actions"><span class="sp"></span><button class="ib" data-x="cancel">Cancel</button><button class="ib pri" data-x="ok">Save</button></div>
          </div></div>`;
        wrap.addEventListener("keydown", (e) => e.stopPropagation());
        const $ = (s) => wrap.querySelector(s), nameInput = $("input"), msg = $(".msg"), ok = $('[data-x="ok"]');
        nameInput.value = !c ? "My voice" : b ? `${c.name}-${b.name}` : c.builtin ? `${c.name} (mine)` : c.name;
        $(".based").textContent = based ? `Based on: ${based}` : "Built from scratch";
        const validate = () => {
            const n = nameInput.value.trim(), lc = n.toLowerCase(), slug = slugify(n);
            const clash = (x) => x.name.toLowerCase() === lc || x.slug === slug;
            const builtIn = this.list.builtin.find(clash);
            const mine = this.list.user.find(clash);
            msg.className = "msg"; msg.textContent = ""; ok.disabled = !n; ok.textContent = "Save";
            if (builtIn) {
                ok.disabled = true; msg.className = "msg err";
                msg.textContent = `"${builtIn.name}" is a built-in preset. Built-ins are read-only, so pick another name.`;
            } else if (mine) {
                ok.textContent = "Overwrite"; msg.className = "msg warn";
                msg.textContent = `You already have "${mine.name}". Saving will overwrite it.`;
            }
            return mine;
        };
        const close = () => wrap.remove();
        nameInput.oninput = validate;
        nameInput.onkeydown = (e) => { if (e.key === "Enter" && !ok.disabled) ok.click(); if (e.key === "Escape") close(); };
        $(".icons").onclick = (e) => {
            if (e.target.tagName !== "SPAN") return;
            icon = e.target.textContent;
            wrap.querySelectorAll(".icons span").forEach((s) => s.classList.toggle("on", s === e.target));
        };
        $('[data-x="cancel"]').onclick = close;
        ok.onclick = async () => {
            const mine = validate();
            if (ok.disabled) return;
            try {
                const saved = await savePreset({ name: nameInput.value.trim(), icon, params: this.heard(), based_on: based || undefined, overwrite: !!mine });
                close();
                this.cat = "★ Mine";
                await this.reload();
                p.cur = this.all().find((x) => !x.builtin && x.slug === saved.slug) ?? null;
                p.blendP = null;
                p.base = p.target();
                p.changed();
            } catch (e) {
                msg.className = "msg err";
                msg.textContent = e.message;
            }
        };
        document.body.append(wrap);
        validate();
        nameInput.select();
    }
}
