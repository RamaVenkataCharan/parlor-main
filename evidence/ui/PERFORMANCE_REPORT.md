# Parlor Frontend Performance & DevTools Audit Report (`B6`)

**Trace Duration:** 600 s (10.0 min) live session with active virtual camera (`grace_hopper.jpg`), WebAudio voice stream, backend MediaPipe extraction, and Diagnostics/Wellness switching.

---

## 1. Lighthouse Audits (`127.0.0.1` Live Server)

| Target | Accessibility Score | Best Practices Score | Raw Report |
| :--- | :---: | :---: | :--- |
| **Desktop (`1440x900`)** | **100.0%** | **81.0%** | [`lighthouse_desktop.json`](../browser/lighthouse_desktop.json) |
| **Mobile (`390x844`)** | **100.0%** | **82.0%** | [`lighthouse_mobile.json`](../browser/lighthouse_mobile.json) |

---

## 2. Long-Run DevTools Trace, Heap, FPS & Network Privacy Audit

| Metric | Observed Result | Budget / Target | Status |
| :--- | :---: | :---: | :---: |
| **Main-Thread Busy (%)** | `16.42%` (`98.535s` / `600s`) | `< 20%` | PASS |
| **Script / Layout Time** | `43.061s` script / `7.945s` layout | Minimal overhead | PASS |
| **Long Tasks (> 50 ms, steady state)** | `1` steady (max `56.0 ms`); `2` during initial WASM load | Zero steady-state stalls | WARN |
| **JS Heap (Start -> End)** | `9.54 MB -> 9.54 MB` (delta `+0.00 MB`) | Zero unbounded leak | PASS |
| **DOM Node Count** | `740 -> 740` | Stable | PASS |
| **Rendered Video FPS** | Mean `30.0 FPS` (min `28 FPS`) | Smooth `>= 24 FPS` | PASS |
| **Console / Page Errors** | `0` console / `0` page | `0` errors | PASS |
| **Network HAR Privacy** | `10` requests (`0` external) | `0` external hosts | PASS |
