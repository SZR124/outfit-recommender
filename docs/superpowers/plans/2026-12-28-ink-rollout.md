# Ink watercolor rollout implementation plan
> Implement in tested, reversible stages; preserve Git commits and local visual evidence.
**Goal:** make the approved art treatment consistent in the actual app.
**Architecture:** raster art cutouts in existing asset tree, layout and feedback remain real React/Flask controls. Separate room backdrop, luggage, garments and foreground rim. Keep explicit category-to-art mapping.
**Tech Stack:** Flask/Jinja, React/Vite, CSS, ImageGen, Playwright.
**Spec:** docs/superpowers/specs/2026-12-28-ink-watercolor.md

## Constraints
- No fake wardrobe data in production. Synthetic fixtures only in tests.
- No pure-code artwork and no new personal information; preserve licensed font arrangement.
- Existing deployment and DB untouched until validation, no force pushes.
- Match original approved art and same cabinet/rail geometry.

## Tasks
- [ ] Home background and independent notebook/ticket details, lower clothing and shoe art, precise visible artboard placement.
- [ ] Add new shelf art for bottom and footwear and category-specific hanging sprites for remaining clothes; maintain use of brief labels plus full editable name.
- [ ] Continue remaining category folds, weather/alternate states, location map and login/register/feedback visuals; use real bitmap assets and actual controls.
- [ ] Run QA: local home two alternatives, feedback, mobile and actual wardrobe 126 rows; verify source asset completeness and standard categories plus unknown fallback; no overlap or clipping.
- [ ] Remove test-only gates/banner only when full candidate passes, rebuild deterministic JS, run repo regression suite and record necessary model limitations. Commit normal changes; publish via authorized production workflow with existing backup, verify actual HTTPS, account-safe checks and other apps unchanged. Report only actual completed work.
