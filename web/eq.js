// The Tone stage's magnitude response, computed by the browser's own biquad maths.
// Filter types, frequencies and Q match lyrebird/engine.py `_tone`. Web Audio's
// highpass/lowpass Q is in dB: -3.0103 dB is the 0.7071 of a 2nd-order Butterworth.
const N = 256;
const R = 24;
let ctx = null;
let freqs = null;

function response(type, frequency, gain = 0, Q = 1) {
    ctx ??= new OfflineAudioContext(1, 1, 44100);
    freqs ??= new Float32Array(N).map((_, i) => 20 * 1000 ** (i / (N - 1)));
    const mag = new Float32Array(N);
    new BiquadFilterNode(ctx, { type, frequency, gain, Q }).getFrequencyResponse(freqs, mag, new Float32Array(N));
    return mag;
}

export function drawEQ(canvas, p, color) {
    const bands = [response("lowshelf", 150, p.bass_db), response("peaking", 4000, p.presence_db, 1),
        response("highshelf", 8000, p.treble_db)];
    if (p.low_cut_hz > 0) bands.push(response("highpass", p.low_cut_hz, 0, -3.0103));
    if (p.high_cut_hz < 20000) bands.push(response("lowpass", p.high_cut_hz, 0, -3.0103));
    const c = canvas.getContext("2d"), W = canvas.width, H = canvas.height;
    const fx = (f) => (Math.log(f / 20) / Math.log(1000)) * W, fy = (d) => H / 2 - (d / R) * (H / 2 - 6);
    c.clearRect(0, 0, W, H);
    c.strokeStyle = "#2a2a2a"; c.lineWidth = 1; c.fillStyle = "#555"; c.font = "18px system-ui";
    for (const f of [50, 100, 200, 500, 1000, 2000, 5000, 10000]) {
        c.beginPath(); c.moveTo(fx(f), 0); c.lineTo(fx(f), H); c.stroke();
        c.fillText(f >= 1000 ? `${f / 1000}k` : f, fx(f) + 3, H - 5);
    }
    c.strokeStyle = "#3a3a3a"; c.beginPath(); c.moveTo(0, fy(0)); c.lineTo(W, fy(0)); c.stroke();
    c.beginPath();
    freqs.forEach((f, i) => {
        const db = 20 * Math.log10(bands.reduce((m, b) => m * b[i], 1));
        const y = fy(Math.max(-R, Math.min(R, db)));
        i ? c.lineTo(fx(f), y) : c.moveTo(fx(f), y);
    });
    c.strokeStyle = color; c.lineWidth = 3; c.stroke();
    c.lineTo(W, fy(0)); c.lineTo(0, fy(0)); c.fillStyle = `${color}22`; c.fill();
}
