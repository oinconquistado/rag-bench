# ADR 0015 — Self-hosted fonts and a theme script on the API pages

- Status: accepted. Verified with unit tests (the pages' policy, every asset they reference served, unknown names refused); the switch's script not run in a browser by a test
- Date: 2026-12-08
- Amends ADR 0012 (the pages' policy allowed no font or script)

## Context

The owner restyled the playground and the upload page after a design whose type is Montserrat, IBM Plex Sans/Mono and Lora, with a light/dark switch. The pages' policy was `default-src 'none'; style-src 'unsafe-inline'; form-action 'self'`: no web font, no script. Loading the fonts from Google Fonts would hand every visitor's IP to a third party (a practice already ruled unlawful under the GDPR, and the LGPD reads alike) and make the pages depend on it. A switch that remembers the choice across pages needs a script.

## Decision

1. **The fonts ship in the package** (`src/ragbench/api/static/fonts/`, latin subset woff2 from Fontsource, the weights the design uses), their OFL texts beside them in `static/licenses/`, with the Tabler icons' MIT licence (the pages inline Tabler SVG paths).
2. **`GET /static/{name}`** serves only bundled `.woff2` and `.js` files by exact relative name, with their media type, `nosniff` and a one-day cache; anything else is 404 `static_not_found`.
3. **The policy widens to the site itself only:** `font-src 'self'; script-src 'self'`. No inline script, no `unsafe-eval`, no other origin; `default-src 'none'` stays. A test parses each page's policy and refuses any `http`/`//` source or reference.
4. **The script is progressive.** `theme.js` sets `data-theme` from `localStorage` before the body paints, reveals the switch and stores the choice; without it the switch stays hidden and the system theme applies. Model and corpus text are still rendered as escaped text: the script reads no page content.

## Consequences

- A script now runs on pages that show model output. Autoescape and the absence of inline-script permission still keep injected markup inert; an XSS would now need a same-origin script file, which only the package ships.
- About 135 KB of fonts are served by the API (cached by the browser); the image grows by the same.
- `/static/` lives in the API and is open, like the pages.
