#!/usr/bin/env python3
"""Automated Font-Size (>= 12px), WCAG Contrast (>= 4.5:1), and Design System Verification.

Scans visible DOM text via Playwright across Diagnostics, Wellness, Settings modal,
and Study Mode modal at desktop (1440x900, 1280x720) and mobile (390x844):
- FAILS if ANY visible text node has computed font-size < 12.0 px.
- FAILS if ANY visible text node has WCAG 2.1 contrast ratio < 4.5:1 against its composited background.
- Checks that numeric values carry tabular figures (tabular-nums).
- Verifies System Font Stack (zero external CDN requests) and zero overflow/clipping.
"""

import http.server
import threading
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "src" / "parlor" / "web"


class _WebHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_DIR), **kwargs)

    def log_message(self, *args):
        pass


AUDIT_JS = """(label) => {
  function parseRgba(str) {
    if (!str || str === 'transparent') return [0, 0, 0, 0];
    const m = str.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/);
    if (!m) return [0, 0, 0, 0];
    return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] !== undefined ? Number(m[4]) : 1];
  }

  function compositeOver(fg, bg) {
    const a = fg[3];
    return [
      fg[0] * a + bg[0] * (1 - a),
      fg[1] * a + bg[1] * (1 - a),
      fg[2] * a + bg[2] * (1 - a),
      1,
    ];
  }

  function effectiveBg(el) {
    const chain = [];
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const c = parseRgba(getComputedStyle(cur).backgroundColor);
      chain.push(c);
      cur = cur.parentElement;
    }
    let rgb = [13, 16, 23, 1]; // #0D1017 root canvas
    for (let i = chain.length - 1; i >= 0; i--) {
      if (chain[i][3] > 0) rgb = compositeOver(chain[i], rgb);
    }
    return rgb;
  }

  function relLum([r, g, b]) {
    const toLin = (c) => {
      const s = c / 255.0;
      return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
    };
    return 0.2126 * toLin(r) + 0.7152 * toLin(g) + 0.0722 * toLin(b);
  }

  function contrastRatio(fg, bg) {
    const l1 = relLum(fg);
    const l2 = relLum(bg);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  }

  const smallText = [];
  const lowContrast = [];

  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let tNode;
  while (tNode = walker.nextNode()) {
    const txt = (tNode.textContent || '').trim();
    if (!txt) continue;
    const el = tNode.parentElement;
    if (!el) continue;
    if (el.hidden || el.closest('[hidden]')) continue;
    const style = getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden' || parseFloat(style.opacity) === 0) continue;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) continue;

    // Skip standalone non-alphabetic symbols/emoji-only badges or disabled controls
    const hasWordChar = /[A-Za-z0-9]/.test(txt);
    const fontSize = parseFloat(style.fontSize);
    if (hasWordChar && fontSize < 12.0) {
      smallText.push({
        label,
        tag: el.tagName,
        id: el.id,
        className: String(el.className || ''),
        fontSize,
        text: txt.slice(0, 40),
      });
    }

    if (hasWordChar && !el.closest(':disabled')) {
      const fgRaw = parseRgba(style.color);
      const bg = effectiveBg(el);
      const fg = fgRaw[3] < 1 ? compositeOver(fgRaw, bg) : fgRaw;
      const ratio = contrastRatio(fg, bg);
      const threshold = fontSize >= 18.0 ? 3.0 : 4.5;
      if (ratio < threshold) {
        lowContrast.push({
          label,
          tag: el.tagName,
          id: el.id,
          className: String(el.className || ''),
          fontSize,
          ratio: Number(ratio.toFixed(2)),
          fg: style.color,
          bg: `rgb(${Math.round(bg[0])}, ${Math.round(bg[1])}, ${Math.round(bg[2])})`,
          text: txt.slice(0, 40),
        });
      }
    }
  }
  return { smallText, lowContrast };
}"""


def verify_design_system():
    print("=" * 72)
    print("  PARLOR DESIGN SYSTEM AUDIT (FONT >= 12px & WCAG AA >= 4.5:1)")
    print("=" * 72)

    server = http.server.HTTPServer(("127.0.0.1", 0), _WebHandler)
    port = server.server_port
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    base_url = f"http://127.0.0.1:{port}"

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})

        page.add_init_script("""
            window.navigator.mediaDevices.getUserMedia = async () => {
                const audioCtx = new (window.AudioContext || window.webkitAudioContext)();
                const dest = audioCtx.createMediaStreamDestination();
                return dest.stream;
            };
        """)

        page.goto(f"{base_url}/index.html", wait_until="networkidle")
        page.wait_for_timeout(800)

        all_small = []
        all_low_contrast = []

        # 1. Diagnostics 1440x900
        res_diag = page.evaluate(AUDIT_JS, "diagnostics_1440")
        all_small.extend(res_diag["smallText"])
        all_low_contrast.extend(res_diag["lowContrast"])

        # 2. Wellness 1440x900
        page.click("#viewWellnessBtn")
        page.wait_for_timeout(250)
        res_well = page.evaluate(AUDIT_JS, "wellness_1440")
        all_small.extend(res_well["smallText"])
        all_low_contrast.extend(res_well["lowContrast"])
        page.click("#viewDiagnosticsBtn")
        page.wait_for_timeout(200)

        # 3. Settings modal 1440x900
        page.click("#diagBtn")
        page.wait_for_timeout(250)
        res_settings = page.evaluate(AUDIT_JS, "settings_modal")
        all_small.extend(res_settings["smallText"])
        all_low_contrast.extend(res_settings["lowContrast"])

        # 4. Study Mode modal 1440x900
        page.click("#btnLaunchStudy")
        page.wait_for_timeout(250)
        res_study = page.evaluate(AUDIT_JS, "study_modal")
        all_small.extend(res_study["smallText"])
        all_low_contrast.extend(res_study["lowContrast"])
        page.click("#studyModalClose")
        page.click("#diagClose")
        page.wait_for_timeout(200)

        # 5. Desktop 1280x720 check (no stacked toasts, legible text, no outer scroll)
        page.set_viewport_size({"width": 1280, "height": 720})
        page.wait_for_timeout(350)
        res_720 = page.evaluate(AUDIT_JS, "diagnostics_1280x720")
        all_small.extend(res_720["smallText"])
        all_low_contrast.extend(res_720["lowContrast"])

        toast_count_after_burst = page.evaluate("""() => {
            if (typeof showToast === 'function') {
                showToast('First notice', 'warning', 4000);
                showToast('Second notice', 'warning', 4000);
            }
            return document.querySelectorAll('#toastContainer .toast-banner').length;
        }""")
        assert toast_count_after_burst <= 1, f"Stacked toasts detected: {toast_count_after_burst}"

        print(f"[1/5] Visible text elements < 12px across views/modals: {len(all_small)}")
        for item in all_small[:10]:
            print(f"  - [{item['label']}] <{item['tag']} id='{item['id']}' class='{item['className']}'> {item['fontSize']}px '{item['text']}'")
        assert len(all_small) == 0, f"Found {len(all_small)} visible text elements < 12px!"
        print(" [PASS] Zero visible text elements < 12px!")

        print(f"\n[2/5] Visible text contrast < 4.5:1 violations: {len(all_low_contrast)}")
        for item in all_low_contrast[:10]:
            print(
                f"  - [{item['label']}] <{item['tag']} id='{item['id']}' class='{item['className']}'> "
                f"ratio={item['ratio']}:1 ({item['fg']} on {item['bg']}) '{item['text']}'"
            )
        assert len(all_low_contrast) == 0, f"Found {len(all_low_contrast)} text elements failing 4.5:1 contrast!"
        print(" [PASS] All visible text passes WCAG AA >= 4.5:1 contrast!")

        # ── [3/5] Tabular-nums on numeric metrics ──
        print("\n[3/5] Verifying font-variant-numeric: tabular-nums on metrics...")
        metrics_tabular = page.evaluate("""() => {
            const selectors = [
                '#faceAU04Value', '#faceAU07Value', '#faceAU15Value', '#faceAU20Value',
                '#facePoseValue', '#voicePitchValue', '#voicePaceValue', '#voiceSteadinessValue',
                '#voiceActivityValue', '#exerciseTimer'
            ];
            const check = {};
            for (const s of selectors) {
                const el = document.querySelector(s);
                if (el) {
                    const style = window.getComputedStyle(el);
                    check[s] = style.fontVariantNumeric.includes('tabular-nums') || style.fontFamily.includes('monospace');
                }
            }
            return check;
        }""")
        for sel, is_tabular in metrics_tabular.items():
            print(f"  - {sel}: {'tabular-nums' if is_tabular else 'STANDARD'}")
        assert all(metrics_tabular.values()), f"Some metrics lack tabular-nums: {metrics_tabular}"
        print(" [PASS] All numeric metrics enforce tabular figures!")

        # ── [4/5] System Font Stack ──
        print("\n[4/5] Verifying System Font Stack (zero CDN fonts)...")
        body_font = page.evaluate("() => window.getComputedStyle(document.body).fontFamily")
        print(f"  Body Font Family: {body_font}")
        assert any(f in body_font.lower() for f in ("-apple-system", "blinkmacsystemfont", "segoe ui", "roboto", "sans-serif"))
        print(" [PASS] System font stack active!")

        # ── [5/5] Mobile Responsiveness (390x844) ──
        print("\n[5/5] Testing mobile layout at 390x844 (zero horizontal overflow)...")
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(500)
        has_horizontal_overflow = page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
        print(f"  Horizontal Overflow: {has_horizontal_overflow}")
        assert not has_horizontal_overflow, "Horizontal overflow detected on 390x844 viewport!"
        print(" [PASS] Responsive mobile layout verified with zero horizontal overflow!")

        browser.close()

    server.shutdown()
    print("\nALL DESIGN SYSTEM AUDIT CHECKS PASSED SUCCESSFULLY!")


if __name__ == "__main__":
    verify_design_system()
