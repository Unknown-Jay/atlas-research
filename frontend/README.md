# Atlas frontend (v0.21+)

**Source of truth:** `frontend/src/shell.html`, `frontend/src/atlas.css`, `frontend/src/atlas.js`.
`python make_frontend.py` assembles these into `app/static/index.html`, which is what Docker serves.
`python make_frontend.py --check` checks output without overwriting it.

The CSS and JavaScript were extracted *without reordering* from the working v0.20 frontend.
The scripts `frontend_phase*_patch.py` are historical artifacts; **do not run them or edit generated HTML**.

Current release is defined only in `app/version.py`. The build inserts that version
into the current UI captions, so the server version and frontend agree.

This is a consolidation, not a rewrite into React/Vite. Future features can be
introduced as reviewed modules with explicit dependencies rather than through
patch-on-patch mutation. Further migration to JS modules and a strict CSP will
require separate tests because the original code uses global, inline scripts.
