# Responsive QA

`responsive_check.py` loads every page at phone (390px), tablet (820px) and desktop (1280px) widths in a real headless
browser. It fails on horizontal overflow, console errors and broken requests, opens the mobile menu, runs the post-game
analysis, and plays a real Tic-Tac-Toe game to the end to test the "Analyse game" buttons. Screenshots are saved for review.

```bash
pip install playwright && playwright install chromium

# build the web app against a local API, serve it, and run the API with a throwaway database
cd apps/web && VITE_API_URL=http://localhost:8080 npx vite build --outDir /tmp/qa-dist
python -m http.server 5173 --directory /tmp/qa-dist &
cd ../../services/api && DATABASE_URL=sqlite:///./qa.db JWT_SECRET=qa ALLOWED_ORIGINS=http://localhost:5173 \
  python -m uvicorn app.main:app --port 8080 &
python ../../apps/web/qa/responsive_check.py http://localhost:5173 http://localhost:8080 /tmp/qa-shots
```

## Checklist for every new page or component
- No horizontal scrolling at 390px. Wide tables go inside a `.scroll` container.
- Grid and flex children that hold tables or charts need `min-width: 0`.
- Rows that should line up (a board and the cards beneath it) use the same proportional columns, not content-sized ones.
- Touch targets are at least 44px tall on phones; text inputs use 16px so iOS does not zoom.
- No default tap highlight (`-webkit-tap-highlight-color: transparent`) and no text selection on controls; give a pressed state instead.
- Anything that appears after an action (results, panels) animates in, shows a loading state first, and respects "Reduce motion".
