# web/CLAUDE.md — rules for the Next.js app

Root `CLAUDE.md` invariants apply. Design direction: `docs/UI_BRIEF.md`.

- **No numbers typed into components.** Every figure comes from the API or `data/scenarios/*.json` and is
  rendered through `components/ui/Valued.tsx`, which shows value, unit and provenance chip.
- **No calculations in the UI** beyond formatting. If a screen needs a derived number, add it to the engine.
- **Tokens only.** Colours, fonts and radii come from `lib/tokens.css` / Tailwind config. No raw hex in
  components. Colour meanings are fixed (ember = heat, solar = solar window, recovered = savings,
  electric = heat pump, peak = evening premium).
- **Tariff ribbon above every time chart**, aligned to the same 00–24 axis.
- **Types** come from `lib/types.ts`, kept in step with `api/schemas.py`. Do not redefine shapes locally.
- **Offline fallback:** `lib/api.ts` falls back to scenario JSON when the API is unreachable and shows an
  "offline scenario" badge.
- **Motion:** `motion` anywhere; `gsap` and `lenis` only under `app/(landing)/`. Respect
  `prefers-reduced-motion`. Animate transform, opacity, stroke-dashoffset only. No 3D libraries.
- **Accessibility:** real `button` / `a` / `label`; 44 px touch targets; each chart has an `aria-label`
  stating its takeaway.
- Server components by default; `"use client"` only where there is interaction or animation.
