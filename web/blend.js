// Pure param maths for the Voice FX panel: no DOM, unit-tested with node --test.

export const MACROS = {
    gender: { pitch_st: 8, formant: 0.2 },
    age: { pitch_st: -3, formant: -0.1, vibrato_depth: 0.4, breath: 0.4 },
};

export function neutral(schema) {
    return Object.fromEntries(Object.entries(schema.params).map(([k, s]) => [k, s.neutral]));
}

export function clampParam(schema, k, v) {
    const s = schema.params[k];
    if (s.kind === "bool") return v === true || v === 1;
    if (s.kind === "choice") return s.choices.reduce((a, c) => (Math.abs(c - v) < Math.abs(a - v) ? c : a));
    const snapped = Math.round(v / s.step) * s.step;
    return +Math.min(s.max, Math.max(s.min, snapped)).toFixed(6);
}

export function blendParams(schema, a, b, t) {
    const out = {};
    for (const [k, s] of Object.entries(schema.params)) {
        const x = a[k] ?? s.neutral, y = b[k] ?? s.neutral;
        out[k] = s.blend === "discrete" ? (t < 0.5 ? x : y)
            : s.blend === "ratio" ? x * (y / x) ** t
            : x + (y - x) * t;
    }
    return out;
}

export function rebase(schema, current, oldBase, newBase) {
    const out = {};
    for (const [k, s] of Object.entries(schema.params)) {
        if (s.blend === "discrete") out[k] = current[k] !== oldBase[k] ? current[k] : newBase[k];
        else if (Math.abs(current[k] - oldBase[k]) < 1e-9) out[k] = newBase[k];
        else out[k] = clampParam(schema, k, newBase[k] + current[k] - oldBase[k]);
    }
    return out;
}

export function applyMacro(schema, S, macro, delta) {
    const out = { ...S };
    for (const [k, w] of Object.entries(MACROS[macro])) out[k] = clampParam(schema, k, S[k] + w * delta);
    return out;
}
