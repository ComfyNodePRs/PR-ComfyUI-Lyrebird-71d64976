// Pure helpers behind the panel's controls — run with: node --test tests/test-controls.mjs
import { test } from "node:test";
import assert from "node:assert/strict";

import { esc, fmt, slugify } from "../web/controls.js";

test("esc neutralises markup in user-supplied preset names", () => {
    assert.equal(esc(`<img src=x onerror="a">&'`), "&lt;img src=x onerror=&quot;a&quot;&gt;&amp;&#39;");
});

test("fmt shows units, signs and off states", () => {
    assert.equal(fmt({ step: 0.5 }, "pitch_st", 3), "+3.0 st");
    assert.equal(fmt({ step: 0.01 }, "formant", 0.72), "0.72×");
    assert.equal(fmt({ step: 100 }, "high_cut_hz", 20000), "off");
    assert.equal(fmt({ step: 100 }, "high_cut_hz", 3400), "3.4k");
    assert.equal(fmt({ kind: "choice", choices: [16, 8] }, "bitcrush_bits", 16), "off");
    assert.equal(fmt({ kind: "choice", choices: [16, 8] }, "bitcrush_bits", 8), "8 bit");
    assert.equal(fmt({ kind: "bool" }, "reverse", true), "on");
    assert.equal(fmt({ step: 0.5 }, "gain_db", -6), "-6.0 dB");
});

test("slugify matches the server's slugs, so the save dialog sees file clashes", () => {
    const cases = { "My Dragon": "my-dragon", "  Robot + Monster 30%  ": "robot-monster-30", "Ñandú voz": "nandu-voz",
        "../../etc/passwd": "etc-passwd", "Aux": "aux-preset", "COM1": "com1-preset", "nul": "nul-preset",
        "LPT9": "lpt9-preset", "console": "console", "com10": "com10", "robot-2": "robot-2", "Robot 2": "robot-2" };
    for (const [name, slug] of Object.entries(cases)) assert.equal(slugify(name), slug, name);
    assert.equal(slugify("🐉🐉"), null);
});
