# Changelog

## v0.1.0 — 2026-09-28

### Added

- **Voice Cleanup node.** High-pass, mains-hum notch, noise reduction, gate, de-esser and loudness
  normalization (-14/-16/-19/-23 LUFS with a -1 dBFS peak limit), in a fixed order.
- **Voice FX node.** Eight stages: voice (pitch and formant separately, robot, breath,
  wobble), time, tone, grit, modulation, dynamics, space and output.
- **37 built-in presets** in seven categories, read-only. Your own presets live in the ComfyUI
  user directory, so node updates never touch them.
- **Preset blending.** Mix a second preset into the current one, and keep your tweaks while
  you move the blend.
- **Live loop.** After one run, changes are heard on a looping region within a fraction of a
  second, through the same engine that renders the final output.
- **Tails fold back into the loop region.** Reverb and echo ring-out wraps onto the region's
  start on repeat, so the loop keeps its length instead of growing on every pass.
- **Example workflow.** Load Audio → Voice Cleanup → Voice FX (Dragon) → Preview Audio, in
  ComfyUI's template browser.

### Known limitations

- **The same workflow open twice shares one live-loop input.** The cache is keyed by workflow id
  and node id, so two tabs of one workflow file (or API runs without workflow metadata) share a
  cached input; run the one you're tweaking once to refresh it.
- **The live loop keeps the inputs of the last four Voice FX nodes that ran.** If a node's input
  was dropped but ComfyUI still skips the unchanged node, the loop stays on "Run the workflow
  once…" until one of its inputs changes.
- **Presets are starting points.** The built-in library isn't yet tuned by ear on real recordings.
