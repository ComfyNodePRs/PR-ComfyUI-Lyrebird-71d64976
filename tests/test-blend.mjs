// Pure blend maths behind the Voice FX panel — run with: node --test tests/test-blend.mjs
import { test } from "node:test";
import assert from "node:assert/strict";

import { applyMacro, blendParams, clampParam, neutral, rebase } from "../web/blend.js";

const schema = {
    params: {
        pitch_st: { min: -24, max: 24, step: 0.5, neutral: 0, blend: "linear" },
        formant: { min: 0.5, max: 2, step: 0.01, neutral: 1, blend: "ratio" },
        breath: { min: 0, max: 1, step: 0.01, neutral: 0, blend: "linear" },
        vibrato_depth: { min: 0, max: 1, step: 0.01, neutral: 0, blend: "linear" },
        bitcrush_bits: { kind: "choice", choices: [16, 12, 10, 8, 6, 4], neutral: 16, blend: "discrete" },
        reverse: { kind: "bool", neutral: false, blend: "discrete" },
    },
};
const close = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} != ${b}`);

test("continuous values blend linearly and missing keys use neutral", () => {
    close(blendParams(schema, {}, { pitch_st: -7 }, 0.3).pitch_st, -2.1);
});

test("ratio values blend geometrically", () => {
    close(blendParams(schema, { formant: 0.5 }, { formant: 2 }, 0.5).formant, 1);
});

test("discrete values switch to the second preset from 50 %", () => {
    const a = { bitcrush_bits: 10 }, b = { bitcrush_bits: 4, reverse: true };
    assert.equal(blendParams(schema, a, b, 0.49).bitcrush_bits, 10);
    assert.equal(blendParams(schema, a, b, 0.49).reverse, false);
    assert.equal(blendParams(schema, a, b, 0.5).bitcrush_bits, 4);
    assert.equal(blendParams(schema, a, b, 0.5).reverse, true);
});

test("manual tweaks survive a re-blend as offsets; untouched values follow", () => {
    const oldBase = blendParams(schema, {}, { pitch_st: -10, formant: 0.8 }, 0.3);
    const tweaked = { ...oldBase, pitch_st: oldBase.pitch_st + 2 };
    const newBase = blendParams(schema, {}, { pitch_st: -10, formant: 0.8 }, 0.6);
    const out = rebase(schema, tweaked, oldBase, newBase);
    close(out.pitch_st, clampParam(schema, "pitch_st", newBase.pitch_st + 2));
    close(out.formant, newBase.formant);
});

test("clampParam snaps to range, step, choices and bools", () => {
    assert.equal(clampParam(schema, "pitch_st", 99), 24);
    assert.equal(clampParam(schema, "pitch_st", 1.26), 1.5);
    assert.equal(clampParam(schema, "bitcrush_bits", 9), 10);
    assert.equal(clampParam(schema, "reverse", 1), true);
});

test("macros move the linked params and clamp them", () => {
    const S = neutral(schema);
    const out = applyMacro(schema, S, "gender", 1);
    assert.ok(out.pitch_st > 0 && out.formant > 1);
    assert.equal(applyMacro(schema, { ...S, pitch_st: 24 }, "gender", 1).pitch_st, 24);
    assert.deepEqual(S, neutral(schema));
});
