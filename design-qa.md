# Gateway catalogue visual QA

final result: passed

- Scope: approved redesign of the existing catalogue, preserving all service links, independent RoomAudio statuses, three views and action menus.
- Source baseline: `image-20261026-184824.png`, supplied by the user; 985 × 319 pixels. The agreed target intentionally replaces the uneven cards with a uniform graphite layout, library icons, a shared status footer and blue selection accents.
- Matching capture: `output/playwright/gateway-redesign-comparison.png`, 985 × 319 CSS pixels, device scale 1. Source and implementation compared together without rescaling in `output/playwright/gateway-design-comparison.png`.
- State: authenticated live Caddy catalogue; tiles selected, menus closed, Mac available and audio source offline. Comparison concerns the approved redesign, not pixel fidelity to the rejected baseline.
- Full desktop evidence: `output/playwright/gateway-redesign-tiles.png`, 985 × 600.
- Additional evidence: `output/playwright/gateway-redesign-mobile.png` and `gateway-redesign-menu.png`, 390 × 844; `gateway-redesign-table.png`, 985 × 600, all under `output/playwright/`.

## Comparison history

1. P2: the first redesign increased card height enough to crop the second status row in the source viewport. Reduced tiles to 112 px, compact tiles to 96 px, and tightened page and grid spacing.
2. Final side-by-side comparison: all six card headers and statuses fit the source viewport; card heights, status baselines and menu positions are consistent. The final mobile and table captures were also visually inspected. No actionable P0/P1/P2 findings remain.

## Interaction verification

- Live rendered page at `http://127.0.0.1:8080/`, through Caddy and the actual status API.
- All three views checked at widths 1280, 985, 390 and 320 px: equal card heights and no page overflow or footer clipping.
- Browser, RoomAudio and OpenWrt action menus checked in each combination: visible, inside the viewport and aligned with their trigger; Escape restores the closed state.
- Status labels and separate Mac/source states update from live data. Icons are embedded Bootstrap Icons 1.11.3 assets, requiring no external font or asset requests.
- Three existing catalogue tests pass. JavaScript syntax and whitespace checks pass. Browser console: no errors or warnings.
- No service start/stop operations were issued during this visual check. External Windows Chromium appearance was not independently retested.

## Follow-up polish

None required for the approved scope. Evidence screenshots remain local verification artifacts.

## Mac mini CPU widget — approved concept 2 (2026-12-04)

- Match: compact vertical segmented CPU meter at left; five process names,
  normalized percentages and horizontal segmented meters at right. Widget
  header has live/stale state, sample time and settings. The selected layout
  is retained across all ten palettes rather than copying one palette's
  decorative treatment to the others.
- Visual review: Retro Pixel and Palm-like LCD captures from the browser
  fixture at 428 CSS px. The five rows fit without wrapping or clipping.
  Palette-specific segment fills, text and outlines remain legible.
- Browser regression: `tests/gateway-cpu.browser.js` passed at 320, 428 and
  1280 px across all ten themes. Checks cover interval persistence, rejected
  preference writes, pause/resume, stale data and recovery, accurate partial
  segments and table layout. Fixture values are synthetic; separate collector
  verification used actual macOS top samples.
- No physical iPhone test was performed.

## Mobile Gateway larger type (2026-12-04)

Compared the supplied Olive LCD phone screenshot to Chromium captures of
the prior and revised layout at 428 CSS px. The fixture shows all seven
services and a 100% CPU sample (the user screenshot hides one service).
Prior/new measurements: title 13/14.98 px; status 10/12.41 px;
CPU rows 11/13.70 px; total CPU 18/23.11 px; card height 94/107 px.
The before, after and table captures were visually inspected. First-pass
truncation of YT Transcript and Network Map was resolved with adaptive
inline spacing and family-specific title sizes. All ten themes retained
one toolbar row and two tile columns; no title clipping or page overflow
across the tested 13 widths. Table column geometry passed at six widths;
the two browser badges sit on one row at 428 px. Long process names retain
intentional ellipsis. Physical iPhone/Safari was not independently tested.

## Pure monochrome Retro LCD pair (2026-12-04)

Visually reviewed Pure Black, Pure White and the eight-palette chooser at
428 CSS px. The existing monochrome pixel geometry, typography, status
symbols and CPU widget layout remain intact. The two new palettes are
paired by the light/dark control; page and panel base colors are exactly
black/white, without colored accents. A low-contrast inverted grid
preserves adjustable grain on black. Browser checks cover all eight LCD
palettes, persistence, first-paint theme color, pair switching, chooser,
table and overflow at 320/428/1280 px; the mobile layout test covers all
twelve Gateway themes. Screenshots use simulated service statuses.
