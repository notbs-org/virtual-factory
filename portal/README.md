# Virtual Factory visitor site

Build from the repository root with `python3 portal/build.py PATH_TO_NEW_DIRECTORY`.
Serve that directory as static files. Map `/`, `/montagelinie`, `/planung`
and `/erklaerung` to `index.html`. Append `?lang=en` for English.
`node --test portal/test.mjs` checks the event monitor.

The site requires a same-origin gateway:

- Send `/shop/events` and `/shop/preview` to the workshop viewer's `/events`
  and `/preview`. Only allow the five GET paths `/ask/breakdown`, `/ask/shift`,
  `/ask/rush`, `/ask/material`, `/ask/forward`. Exclude internal order links.
- Send `/events` to the read-only line relay. Provide its brand, favicon, scene,
  rig, robot, texture, Three.js modules and all licence files on their original
  paths. Keep `/start` disabled. An open line stream counts as a viewer and can
  start the next demo lot. Other pages do not subscribe to that stream.
- Disable buffering on streams. Use TLS, connection and request limits, a fixed
  upstream host, no forwarded user credentials, and the same CSP import-map
  hash as the standalone viewers. Keep ERP and broker private.

This deployment uses a Monday–Friday schedule starting at 06:00 Berlin time.
Review the off-shift notice before changing this schedule. Order links are
restricted to the NABS public demo. Machine names, product names and order data
retain their original language. English scenario summaries use the current
`shop/questions.py` response format. Verify both languages when changing it.
Events summarize public snapshot changes in browser time. They can miss
intermediate transitions. Never infer a successful booking from the PLC count.
