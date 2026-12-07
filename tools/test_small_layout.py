#!/usr/bin/env python3
"""Phone / short-screen layout checks for the play sheet and long-code panel.

The old site picker was nested in a transformed card: its JOIN/BACK row could
land hundreds of pixels below the viewport. This pins the replacement:
  * the sheet is a body-level fixed surface,
  * all six modes, JOIN and BACK are reachable,
  * the in-game PAIR button and the long-code panel fit a short screen,
  * the dead short-code / matchmaker controls never render.
"""
from __future__ import annotations

import json
import sys

from playwright.sync_api import sync_playwright

from test_entry import URL as ENTRY_URL, game_frame

BASE = ENTRY_URL.split("/stickfrag.html")[0]
URL = f"{BASE}/stickfrag.html"


def info(page, *selectors):
    return page.evaluate(
        """(sels) => {
          const out = {};
          for (const s of sels) {
            const e = document.querySelector(s);
            if (!e) { out[s] = null; continue; }
            const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
            out[s] = {
              top: Math.round(r.top), bottom: Math.round(r.bottom),
              left: Math.round(r.left), right: Math.round(r.right),
              w: Math.round(r.width), h: Math.round(r.height),
              display: cs.display, visible: r.width > 0 && r.height > 0 && cs.visibility !== 'hidden',
            };
          }
          out.vw = innerWidth; out.vh = innerHeight;
          out.overflowX = document.scrollingElement.scrollWidth > innerWidth + 2;
          return out;
        }""",
        list(selectors),
    )


def frame_info(frame, *selectors):
    return frame.evaluate(
        """(sels) => {
          const out = {};
          for (const s of sels) {
            const e = document.querySelector(s);
            if (!e) { out[s] = null; continue; }
            const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
            out[s] = {
              top: Math.round(r.top), bottom: Math.round(r.bottom),
              left: Math.round(r.left), right: Math.round(r.right),
              w: Math.round(r.width), h: Math.round(r.height),
              display: cs.display, visible: r.width > 0 && r.height > 0 && cs.visibility !== 'hidden',
            };
          }
          out.vw = innerWidth; out.vh = innerHeight;
          out.visual = visualViewport ? { h: Math.round(visualViewport.height) } : null;
          return out;
        }""",
        list(selectors),
    )


def home_checks(page, width, height, errors, results):
    page.goto(URL, wait_until="load", timeout=120_000)
    page.wait_for_timeout(2200)
    # The home is the whole landing page; scrolling is allowed. The failure the
    # user hit was the mode picker's actions, not needing one scroll to the hero.
    page.locator(".play-big").scroll_into_view_if_needed()
    page.wait_for_timeout(200)
    initial = info(page, ".play-big", "#code-input", "#start-quick", "#start-create",
                   "#start-servers", "#step-start", "#sf-play")
    results.append((
        f"{width}x{height} PLAY reachable and clickable",
        initial[".play-big"] is not None
        and initial[".play-big"]["visible"]
        and initial[".play-big"]["top"] >= 0
        and initial[".play-big"]["bottom"] <= height,
        initial,
    ))
    results.append((
        f"{width}x{height} dead short-code / matchmaker controls hidden",
        all(initial[s] is None or not initial[s]["visible"]
            for s in ("#code-input", "#start-quick", "#start-create", "#start-servers", "#step-start")),
        initial,
    ))
    page.click(".play-big")
    page.wait_for_timeout(350)
    sheet = info(page, "#sf-play", "#start-modes", "#sf-play-join", "#sf-play-back",
                 "#start-training")
    results.append((
        f"{width}x{height} sheet opens at the viewport",
        sheet["#sf-play"] is not None and sheet["#sf-play"]["visible"]
        and sheet["#sf-play"]["top"] == 0 and sheet["#sf-play"]["h"] >= height - 2,
        sheet,
    ))
    results.append((
        f"{width}x{height} JOIN and BACK reachable",
        sheet["#sf-play-join"] is not None and sheet["#sf-play-join"]["visible"]
        and sheet["#sf-play-join"]["bottom"] <= height
        and sheet["#sf-play-back"] is not None and sheet["#sf-play-back"]["visible"],
        sheet,
    ))
    results.append((
        f"{width}x{height} six modes in a scrollable sheet",
        page.evaluate("() => document.querySelectorAll('#start-modes .mode-tile').length") == 6
        and sheet["#start-modes"] is not None and sheet["#start-modes"]["visible"],
        sheet,
    ))
    results.append((
        f"{width}x{height} no sideways overflow", not sheet["overflowX"], sheet,
    ))
    return page


def run_sheet_host(page, width, height, errors, results):
    # FFA from the sheet.
    page.evaluate(
        "() => [...document.querySelectorAll('#start-modes .mode-tile')]"
        ".find((b) => b.dataset.mode === 'ffa' && !b.classList.contains('choice'))?.click()"
    )
    page.wait_for_timeout(2400)
    game = game_frame(page, timeout=90_000)
    game.wait_for_function("() => !!globalThis.__sfGame?.ready", timeout=90_000)
    game.wait_for_timeout(1200)
    host = frame_info(game, "#sf-p2p-open", "#sf-p2p", "#pause-invite")
    results.append((
        f"{width}x{height} host PAIR visible and PAUSE invite gone",
        host["#sf-p2p-open"] is not None and host["#sf-p2p-open"]["visible"]
        and host["#sf-p2p-open"]["bottom"] <= host["vh"]
        and (host["#pause-invite"] is None or not host["#pause-invite"]["visible"]),
        host,
    ))
    game.click("#sf-p2p-open")
    page.wait_for_timeout(300)
    panel = frame_info(game, "#sf-p2p", "#sf-p2p .box", "#sf-p2p-code",
                      "#sf-p2p-copy", "#sf-p2p-paste", "#sf-p2p-accept")
    results.append((
        f"{width}x{height} host long-code panel fits",
        panel["#sf-p2p"] is not None and panel["#sf-p2p"]["visible"]
        and panel["#sf-p2p-accept"] is not None and panel["#sf-p2p-accept"]["visible"]
        and panel["#sf-p2p-accept"]["bottom"] <= height
        and panel["#sf-p2p-copy"] is not None and panel["#sf-p2p-paste"] is not None,
        panel,
    ))
    page.evaluate("() => globalThis.__sfHome && globalThis.__sfHome()")
    page.wait_for_timeout(1500)


def short_panel(browser, errors, results):
    # A desktop-style 360x340 viewport simulates the area left above an on-screen
    # keyboard. The panel must shrink/scroll and keep its three actions usable.
    ctx = browser.new_context(viewport={"width": 360, "height": 340})
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append("short: " + str(e)))
    page.goto(URL + "?peer=host&mode=ffa&map=yard&nobots", wait_until="load", timeout=120_000)
    game = game_frame(page, timeout=90_000)
    game.wait_for_function("() => !!globalThis.__sfGame?.ready", timeout=90_000)
    game.wait_for_timeout(900)
    game.evaluate("() => document.getElementById('sf-p2p-open')?.click()")
    page.wait_for_timeout(300)
    panel = frame_info(game, "#sf-p2p", "#sf-p2p .box", "#sf-p2p-textarea",
                      "#sf-p2p-code", "#sf-p2p-copy", "#sf-p2p-paste", "#sf-p2p-accept")
    results.append((
        "360x340 long-code panel keeps actions on screen",
        panel["#sf-p2p"] is not None and panel["#sf-p2p"]["visible"]
        and panel["#sf-p2p-accept"] is not None and panel["#sf-p2p-accept"]["visible"]
        and panel["#sf-p2p-accept"]["bottom"] <= panel["vh"]
        and panel["#sf-p2p-copy"] is not None and panel["#sf-p2p-copy"]["visible"]
        and panel["#sf-p2p-paste"] is not None and panel["#sf-p2p-paste"]["visible"]
        and panel["#sf-p2p .box"] is not None,
        panel,
    ))
    ctx.close()


def run_join(browser, width, height, errors, results):
    # Use its own page: this isolates the client panel from the preceding host
    # HOME, which is covered by test_single/test_browsers.
    ctx = browser.new_context(
        viewport={"width": width, "height": height}, has_touch=True, is_mobile=True
    )
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(f"{width}x{height} join: {e}"))
    page.goto(URL + "?peer=join&mode=ffa&map=yard", wait_until="load", timeout=120_000)
    page.wait_for_timeout(1200)
    game = game_frame(page, timeout=90_000)
    game.wait_for_function("() => !!globalThis.__sfGame?.ready", timeout=90_000)
    game.wait_for_timeout(1000)
    join = frame_info(game, "#sf-p2p-open", "#sf-p2p", "#sf-p2p-help", "#sf-p2p-copy",
                      "#sf-p2p-accept", "#pause-invite")
    results.append((
        f"{width}x{height} joining player gets the long-code panel",
        join["#sf-p2p"] is not None and join["#sf-p2p"]["visible"]
        and join["#sf-p2p-copy"] is not None and join["#sf-p2p-copy"]["visible"],
        join,
    ))
    results.append((
        f"{width}x{height} join pause invite gone",
        join["#pause-invite"] is None or not join["#pause-invite"]["visible"], join,
    ))
    page.evaluate("() => globalThis.__sfHome && globalThis.__sfHome()")
    page.wait_for_timeout(1200)
    ctx.close()


def main() -> int:
    errors: list[str] = []
    results: list[tuple[str, bool, dict]] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--enable-unsafe-swiftshader", "--disable-features=WebRtcHideLocalIpsWithMdns"],
        )
        for width, height in [(360, 640), (320, 568), (640, 360)]:
            ctx = browser.new_context(
                viewport={"width": width, "height": height}, has_touch=True, is_mobile=True
            )
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(f"{width}x{height}: {e}"))
            page.on("console", lambda m: errors.append(f"{width}x{height}: {m.text[:160]}")
                    if m.type == "error" else None)
            home_checks(page, width, height, errors, results)
            run_sheet_host(page, width, height, errors, results)
            run_join(browser, width, height, errors, results)
            ctx.close()
        short_panel(browser, errors, results)
        browser.close()

    failed = []
    for name, ok, detail in results:
        print(("  ok   " if ok else "  FAIL ") + name)
        if not ok:
            failed.append(name)
            print("       " + json.dumps(detail)[:900])
    if errors:
        print("  errors:", "; ".join(errors[:5]))
    print(json.dumps({"checks": len(results), "failed": failed, "errors": errors[:5]}, indent=2))
    print("RESULT:", "PASS" if not failed and not errors else "FAIL")
    return 0 if not failed and not errors else 1


if __name__ == "__main__":
    sys.exit(main())
