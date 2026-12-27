"""Responsive smoke test: loads every page at phone, tablet and desktop widths and reports horizontal overflow,
console errors and broken requests. It also exercises the mobile menu and the post-game analysis, saving screenshots.

    python qa/responsive_check.py WEB_URL API_URL [SCREENSHOT_DIR]

Needs the Playwright package with Chromium, and an API that allows WEB_URL as an origin. It seeds a guest player
with one finished game of each kind, so History, Replay, Analysis and the Inspector have something to show.
"""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

WEB, API = sys.argv[1].rstrip("/"), sys.argv[2].rstrip("/")
OUT = Path(sys.argv[3] if len(sys.argv) > 3 else "qa-screenshots")
OUT.mkdir(parents=True, exist_ok=True)
ROUTES = ["/", "/tictactoe", "/connect4", "/lab", "/ml", "/history", "/inspector", "/arena", "/profile", "/agents", "/play", "/chess", "/rookie"]
VIEWPORTS = {"phone": (390, 844), "tablet": (820, 1180), "desktop": (1280, 800)}
OVERFLOW = """() => {
  const w = document.documentElement.clientWidth, bad = [];
  for (const el of document.querySelectorAll('body *')) {
    const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
    if (r.width > 0 && r.right > w + 1 && cs.visibility !== 'hidden' && cs.position !== 'fixed' && !el.closest('.scroll, .side'))
      bad.push(el.tagName.toLowerCase() + '.' + String(el.className).slice(0, 40) + ' right=' + Math.round(r.right));
  }
  return { scrollW: document.documentElement.scrollWidth, clientW: w, bad: bad.slice(0, 6) };
}"""


def call(path: str, body: dict | None = None, token: str | None = None) -> dict:
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None, method="POST" if body is not None or path == "/auth/guest" else "GET")
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    return json.load(urllib.request.urlopen(req))


def seed() -> str:
    token = call("/auth/guest", {})["token"]
    alt = lambda cells: [{"cell": c, "by": "human" if i % 2 == 0 else "ai", "nodes": 20, "time_ms": 1.2, "reason": "solid"} for i, c in enumerate(cells)]  # noqa: E731
    call("/history/tictactoe", {"agent": "search", "label": "Search AI · hard", "human_mark": 1, "moves": alt([0, 4, 1, 2, 3, 6])}, token)
    call("/history/connect4", {"agent": "search", "label": "Search AI · medium", "human_mark": 1, "moves": alt([0, 3, 0, 3, 1, 3, 1, 3])}, token)
    return token


def play_to_analysis(page, tag: str, route: str, move_selector: str, via_dialog: bool) -> int:
    """Play a real game to the end through the UI, then open the analysis from the game screen."""
    page.goto(f"{WEB}/#/")
    page.wait_for_timeout(300)
    page.goto(f"{WEB}/#{route}")
    page.wait_for_timeout(700)
    for _ in range(80):
        if page.locator(".dialog").count():
            break
        enabled = page.locator(move_selector + ":not([disabled])")
        if enabled.count():
            enabled.first.click()
        page.wait_for_timeout(450)
    page.wait_for_selector(".dialog button:has-text('Analyse game'):not([disabled])", timeout=20000)
    page.screenshot(path=str(OUT / f"{tag}-game-over.png"))
    if via_dialog:
        page.click(".dialog button:has-text('Analyse game')")
    else:  # dismiss the dialog, then use the button that stays on the game screen
        page.click(".dialog button:has-text('Review board')")
        page.wait_for_timeout(300)
        page.click(".side-cards button:has-text('Analyse game')")
    page.wait_for_selector(".review-anchor", timeout=40000)
    page.wait_for_timeout(1500)
    page.click("button:has-text('Write the report')")  # no model key locally: the plain report must appear
    page.wait_for_selector(".ai-say", timeout=20000)
    page.wait_for_timeout(500)
    page.locator(".ai-say").scroll_into_view_if_needed()
    page.screenshot(path=str(OUT / f"{tag}-report.png"))
    r = page.evaluate(OVERFLOW)
    bad = bool(r["scrollW"] > r["clientW"] + 1 or r["bad"])
    print(f"{tag:30s} {'OVERFLOW ' + str(r) if bad else 'ok'}")
    return int(bad)


def arena_flow(page, tag: str) -> int:
    """Run a real head-to-head match and a tournament, save both, and re-open a saved run."""
    problems = 0
    page.goto(f"{WEB}/#/")
    page.wait_for_timeout(300)
    page.goto(f"{WEB}/#/arena")
    page.wait_for_timeout(900)
    page.locator(".seg[aria-label='Games'] button", has_text="20").click()
    page.click("button:has-text('Start match')")
    page.wait_for_selector(".scoreboard", timeout=60000)
    page.wait_for_selector("button:has-text('Save this run')", timeout=90000)
    page.click("button:has-text('Save this run')")
    page.wait_for_selector(".chip:has-text('Saved')")
    page.wait_for_selector(".viewer .gcell")
    page.locator(".viewer .gcell").nth(2).click()  # open a game in the viewer
    page.wait_for_timeout(1200)
    page.screenshot(path=str(OUT / f"{tag}-arena-match.png"), full_page=True)
    r = page.evaluate(OVERFLOW)
    problems += bool(r["scrollW"] > r["clientW"] + 1 or r["bad"])
    print(f"{tag + '-arena-match':30s} {'OVERFLOW ' + str(r) if r['bad'] or r['scrollW'] > r['clientW'] + 1 else 'ok'}")
    page.click(".seg[aria-label='Mode'] button:has-text('Tournament')")
    page.wait_for_timeout(400)
    page.locator(".seg[aria-label='Games per pairing'] button", has_text="10").first.click()
    page.click("button:has-text('Start tournament')")
    page.wait_for_selector("h2:has-text('Leaderboard')", timeout=90000)
    page.wait_for_selector("button:has-text('Save this run')", timeout=120000)
    page.click("button:has-text('Save this run')")
    page.wait_for_selector(".chip:has-text('Saved')")
    page.wait_for_timeout(1200)
    page.screenshot(path=str(OUT / f"{tag}-arena-tournament.png"), full_page=True)
    r = page.evaluate(OVERFLOW)
    problems += bool(r["scrollW"] > r["clientW"] + 1 or r["bad"])
    print(f"{tag + '-arena-tournament':30s} {'OVERFLOW ' + str(r) if r['bad'] or r['scrollW'] > r['clientW'] + 1 else 'ok'}")
    page.locator(".entry button:has-text('View')").first.click()  # re-open a saved run
    page.wait_for_selector(".banner", timeout=10000)  # a saved run must announce itself
    page.screenshot(path=str(OUT / f"{tag}-arena-saved.png"))
    return problems


def check(page, tag: str) -> int:
    r = page.evaluate(OVERFLOW)
    bad = bool(r["scrollW"] > r["clientW"] + 1 or r["bad"])
    print(f"{tag:30s} {'OVERFLOW ' + str(r) if bad else 'ok'}")
    return int(bad)


def adaptive_flow(page, tag: str) -> int:
    """Choose the Adaptive level, check the fuzzy setting is shown, and play a game to the end."""
    page.goto(f"{WEB}/#/")
    page.wait_for_timeout(300)
    page.goto(f"{WEB}/#/tictactoe")
    page.get_by_role("radio", name="Adaptive").click()
    page.wait_for_selector("text=Challenge", timeout=15000)
    for _ in range(80):
        if page.locator(".dialog").count():
            break
        enabled = page.locator(".board .cell:not([disabled])")
        if enabled.count():
            enabled.first.click()
        page.wait_for_timeout(450)
    page.wait_for_selector(".dialog", timeout=20000)
    return check(page, f"{tag}-adaptive-game")


def profile_flow(page, tag: str) -> int:
    """Open the Profile, both tabs and both games."""
    bad = 0
    page.goto(f"{WEB}/#/")
    page.wait_for_timeout(300)
    page.goto(f"{WEB}/#/profile")
    page.wait_for_selector(".kpis", timeout=30000)
    page.wait_for_selector("text=Adaptive difficulty", timeout=30000)
    page.wait_for_timeout(1200)
    bad += check(page, f"{tag}-profile-me")
    page.screenshot(path=str(OUT / f"{tag}-profile-me.png"), full_page=True)
    page.get_by_role("radio", name="How the models work").click()
    page.wait_for_selector("text=Where the data comes from", timeout=15000)
    page.wait_for_timeout(1000)
    bad += check(page, f"{tag}-profile-models")
    page.screenshot(path=str(OUT / f"{tag}-profile-models.png"), full_page=True)
    page.get_by_role("radio", name="Connect Four").click()
    page.wait_for_selector("text=Where the data comes from", timeout=15000)
    page.wait_for_timeout(800)
    bad += check(page, f"{tag}-profile-models-c4")
    page.get_by_role("radio", name="Your profile").click()
    page.wait_for_selector("text=Adaptive difficulty", timeout=30000)
    page.wait_for_timeout(800)
    bad += check(page, f"{tag}-profile-me-c4")
    return bad


def coach_flow(page, tag: str) -> int:
    """Ask the coach in both games, open its reasoning, and play the suggested move."""
    bad = 0
    for route, cells in (("tictactoe", ".board .cell:not([disabled])"), ("connect4", ".c4col:not([disabled])")):
        page.goto(f"{WEB}/#/")
        page.wait_for_timeout(300)
        page.goto(f"{WEB}/#/{route}")
        page.get_by_role("button", name="Ask the coach").click()
        page.wait_for_selector(".coach .advice li", timeout=20000)
        page.get_by_role("button", name="How the coach decided").click()
        page.wait_for_selector(".coach .rules", timeout=5000)
        page.wait_for_timeout(500)
        bad += check(page, f"{tag}-coach-{route}")
        page.screenshot(path=str(OUT / f"{tag}-coach-{route}.png"), full_page=True)
        page.locator(".cell.hint, .c4col.hint").first.click()
        page.wait_for_timeout(300)
        if page.locator(".coach").count():
            print(f"{tag}-coach-{route}: card did not clear after the move")
            bad += 1
        page.wait_for_selector(cells, timeout=20000)
    return bad


ADMIN_EMAIL = "qa-admin@example.com"  # the QA runner starts the API with ADMIN_EMAILS set to this


def admin_token() -> str:
    """Register the QA admin account once (or sign in to it) through the API and return its token."""
    def call(path: str, body: dict, token: str = "") -> dict:
        req = urllib.request.Request(f"{API}{path}", data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})
        try:
            with urllib.request.urlopen(req) as res:
                return json.loads(res.read())
        except urllib.error.HTTPError:
            return {}
    login = call("/auth/login", {"identifier": ADMIN_EMAIL, "password": "qa-admin-pass"})
    if login.get("token"):
        return login["token"]
    guest = call("/auth/guest", {})["token"]
    return call("/auth/register", {"username": "qa_admin", "email": ADMIN_EMAIL, "password": "qa-admin-pass"}, guest)["token"]


def admin_flow(page, tag: str) -> int:
    """Sign in as the QA admin, open System health, run the checks and the (failing, keyless) model test."""
    page.goto(f"{WEB}/#/")
    page.wait_for_function("!document.querySelector('.who b')?.textContent.includes('Starting')", timeout=15000)  # let the guest session finish first
    page.evaluate(f"localStorage.setItem('auth.token', {json.dumps(admin_token())})")
    page.goto(f"{WEB}/#/admin")
    page.reload()
    try:
        page.wait_for_selector(".health-strip", timeout=30000)
    except Exception:
        page.screenshot(path=str(OUT / f"{tag}-admin-fail.png"), full_page=True)
        print(f"{tag:30s} ADMIN PAGE DID NOT LOAD")
        return 1
    page.click("button:has-text('Test now')")
    page.wait_for_selector(".llm-test .err", timeout=15000)  # no key locally: it must say so, not crash
    page.wait_for_timeout(500)
    page.screenshot(path=str(OUT / f"{tag}-admin.png"), full_page=True)
    bad = check(page, f"{tag}-admin")
    for t in ("Usage", "Models"):
        page.get_by_role("radio", name=t).click()
        page.wait_for_selector(".daybars" if t == "Usage" else ".training", timeout=10000)
        page.wait_for_timeout(400)
        bad += check(page, f"{tag}-admin-{t.lower()}")
        page.screenshot(path=str(OUT / f"{tag}-admin-{t.lower()}.png"), full_page=True)
    page.evaluate("localStorage.removeItem('auth.token')")  # back to a guest for any later flow
    return bad


def agents_flow(page, tag: str) -> int:
    """Open the Agents page, run the trace on a Tic-Tac-Toe and a Connect Four position."""
    bad = 0
    page.goto(f"{WEB}/#/")
    page.wait_for_timeout(300)
    page.goto(f"{WEB}/#/agents")
    page.wait_for_selector("text=Task environment", timeout=15000)
    page.wait_for_selector(".trace-tbl", timeout=20000)
    page.locator(".pick3 button").nth(4).click()
    page.wait_for_timeout(400)
    page.wait_for_selector(".trace-tbl", timeout=20000)
    page.wait_for_function("!document.querySelector('.scroll.dim')", timeout=20000)
    bad += check(page, f"{tag}-agents-ttt")
    page.screenshot(path=str(OUT / f"{tag}-agents.png"), full_page=True)
    page.locator(".trace").locator("xpath=..").get_by_role("radio", name="Connect Four").click()
    page.wait_for_selector(".c4-edit", timeout=5000)
    page.locator(".c4-edit .c4col").nth(3).click()
    page.wait_for_timeout(400)
    page.wait_for_selector(".trace-tbl", timeout=20000)
    page.wait_for_function("!document.querySelector('.scroll.dim')", timeout=20000)
    bad += check(page, f"{tag}-agents-c4")
    return bad


def chess_flow(page, tag: str) -> int:
    """Against the Easy engine: the first move by dragging, then by clicking; a click while the engine thinks must
    show the wait message and send nothing; a take back; a level change asks first; resign shows the result card;
    then the replay. The tablet run uses reduced motion."""
    sans = "[...document.querySelectorAll('.san-list li span')].filter(s => s.textContent).length"
    try:
        page.goto(f"{WEB}/#/chess")
        if tag == "tablet":
            page.evaluate("localStorage.setItem('settings.v1', JSON.stringify({...JSON.parse(localStorage.getItem('settings.v1') || '{}'), motion: 'reduced'}))")
            page.reload()
        page.click("button[role='radio']:has-text('Easy')")
        page.wait_for_selector(".chess .sq.can", timeout=15000)
        problems = 0
        # 1. Drag e2 to e4.
        page.wait_for_function("document.querySelector('p.sub').textContent.startsWith('Your move')", timeout=20000)
        page.locator(".chess .sq[data-sq='28']").scroll_into_view_if_needed()
        a, b = page.locator(".chess .sq[data-sq='12']").bounding_box(), page.locator(".chess .sq[data-sq='28']").bounding_box()
        page.mouse.move(a["x"] + a["width"] / 2, a["y"] + a["height"] / 2)
        page.mouse.down()
        page.mouse.move(a["x"] + a["width"] / 2, a["y"] - 10, steps=4)
        page.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2, steps=8)
        page.mouse.up()
        # 2. Clicking while the engine thinks (it waits at least 350 ms): a message, and no extra move.
        page.evaluate("document.querySelector(\".chess .sq[data-sq='11']\").click()")
        page.wait_for_function(f"{sans} >= 1", timeout=5000)
        try:
            page.wait_for_function("document.querySelector('.notice.on')?.textContent.includes('Wait for the engine')", timeout=3000)
        except Exception:  # noqa: BLE001
            print(f"{tag:30s} no 'wait for the engine' message"); problems += 1
        page.wait_for_function(f"{sans} >= 2", timeout=20000)
        if page.evaluate(sans) != 2:
            print(f"{tag:30s} wrong move count after an out-of-turn click"); problems += 1
        # 3. Two clicked moves, then take one back.
        for i in (2, 3):
            page.wait_for_function("document.querySelector('p.sub').textContent.startsWith('Your move')", timeout=20000)
            page.locator(".chess .sq.can[aria-label*='white']").first.click()
            page.locator(".chess .sq.target").first.click()
            page.wait_for_function(f"{sans} >= {2 * i}", timeout=20000)
        page.wait_for_function("document.querySelector('p.sub').textContent.startsWith('Your move')", timeout=20000)
        # The engine's thinking: the algorithm comparison loads for its last move.
        page.click("button:has-text('Compare with other algorithms')")
        page.wait_for_selector(".thinking-panel table", timeout=20000)
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{tag}-chess-thinking.png"), full_page=True)
        page.click("button:has-text('Take back')")
        page.wait_for_function(f"{sans} === 4", timeout=10000)
        # The coach: advice, with its suggested move marked on the board.
        page.click("button:has-text('Ask the coach')")
        page.wait_for_selector(".coach .advice li", timeout=20000)
        if page.locator(".chess .sq.hint").count() != 2:
            print(f"{tag:30s} the coach's move is not marked on the board"); problems += 1
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / f"{tag}-chess-coach.png"), full_page=True)
        # 4. Changing the level mid-game asks first.
        page.click("button[role='radio']:has-text('Medium')")
        if not page.locator(".confirm-row").is_visible():
            print(f"{tag:30s} no confirm when changing level mid-game"); problems += 1
        else:
            page.click(".confirm-row button:has-text('Keep playing')")
        page.wait_for_timeout(400)
        page.screenshot(path=str(OUT / f"{tag}-chess.png"), full_page=True)
        problems += check(page, f"{tag}-chess")
        # 6. Resign: the result card appears over the board.
        page.click("button:has-text('Resign')")
        page.click("button:has-text('Yes, resign')")
        page.wait_for_selector(".result-card:has-text('You resigned')", timeout=5000)
        page.wait_for_selector(".result-card button:has-text('Replay'):not([disabled])", timeout=10000)
        page.wait_for_timeout(450)
        page.screenshot(path=str(OUT / f"{tag}-chess-over.png"), full_page=True)
        page.locator(".chess .sq[data-sq='11']").click(force=True)
        page.click(".result-card button:has-text('Replay')")
        page.wait_for_selector(".chess .pc", timeout=15000)
        page.wait_for_selector(".review-row .card", timeout=90000)  # the engine review, run in the background
        page.locator(".san-list button").nth(2).click()
        page.wait_for_selector(".move-verdict", timeout=5000)
        page.wait_for_timeout(900)
        page.click("button:has-text('Write the report')")
        page.wait_for_selector(".ai-say, .ai-off", timeout=30000)
        page.wait_for_timeout(500)
        page.screenshot(path=str(OUT / f"{tag}-chess-replay.png"), full_page=True)
        problems += check(page, f"{tag}-chess-replay")
        # The Inspector lists the engine's chess moves, with the board it saw.
        page.goto(f"{WEB}/#/inspector")
        page.click("button[role='radio']:has-text('Chess')")
        page.wait_for_selector(".detail .chess .pc", timeout=15000)
        page.wait_for_timeout(400)
        page.screenshot(path=str(OUT / f"{tag}-inspector-chess.png"), full_page=True)
        problems += check(page, f"{tag}-inspector-chess")
        # The ML Lab's chess evaluation tab.
        page.goto(f"{WEB}/#/ml")
        page.click("button[role='radio']:has-text('Chess evaluation')")
        page.wait_for_selector("h2:has-text('A learned evaluation for chess')", timeout=15000)
        page.wait_for_timeout(400)
        page.screenshot(path=str(OUT / f"{tag}-ml-chess.png"), full_page=True)
        problems += check(page, f"{tag}-ml-chess")
        # Adaptive: the fuzzy controller's setting is shown.
        page.goto(f"{WEB}/#/chess")
        page.click("button[role='radio']:has-text('Adaptive')")
        page.wait_for_selector("p.note:has-text('Challenge')", timeout=15000)
        return problems
    except Exception as exc:  # noqa: BLE001
        page.screenshot(path=str(OUT / f"{tag}-chess-fail.png"), full_page=True)
        print(f"{tag:30s} CHESS FLOW FAILED: {str(exc).splitlines()[0][:160]}")
        return 1


def online_flow(browser, tag: str, opts: dict) -> int:
    """Two separate guests play each other: an invite link game of Tic-Tac-Toe (with a reload mid-game to test
    reconnecting, then a rematch), and a Connect Four quick match."""
    pages, errors, problems = [], [], 0
    for i in range(2):
        ctx = browser.new_context(**opts)
        if i == 1 and tag != "desktop":  # the second player uses the backup (polling) connection, except on desktop
            ctx.add_init_script("localStorage.setItem('online.transport', 'poll')")
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errors.append(f"page error: {e}"))
        pg.on("console", lambda m: errors.append(f"console: {m.text[:120]}") if m.type == "error" and "ERR_NAME_NOT_RESOLVED" not in m.text else None)
        pg.goto(f"{WEB}/#/play")
        pg.wait_for_function("document.querySelector('.who b') && !document.querySelector('.who b').textContent.includes('Starting')", timeout=15000)
        pages.append(pg)
    a, b = pages
    sub = lambda pg: pg.locator("p.sub").inner_text()  # noqa: E731
    try:
        a.click("button[role='radio']:has-text('1 min')")  # with a clock
        a.click("button:has-text('Invite a friend')")
        a.wait_for_selector(".room-code", timeout=10000)
        problems += check(a, f"{tag}-online-invite")
        a.screenshot(path=str(OUT / f"{tag}-online-invite.png"), full_page=True)
        code = a.locator(".room-code").inner_text()
        b.goto(f"{WEB}/#/play/{code}")
        for pg in (a, b):
            pg.wait_for_function("['Your move', \"'s move\"].some(t => document.querySelector('p.sub').textContent.includes(t))", timeout=10000)
        x, o = (a, b) if "Your move" in sub(a) else (b, a)
        for i, cell in enumerate([0, 3, 1, 4]):
            pg = x if i % 2 == 0 else o
            pg.wait_for_function("document.querySelector('p.sub').textContent.startsWith('Your move')", timeout=10000)
            pg.locator(".board .cell").nth(cell).click()
            pg.wait_for_function(f"document.querySelectorAll('.board .cell .mark').length === {i + 1}", timeout=10000)
        if x.locator(".seats .clock").count() != 2 or x.locator(".seats .clock.run").count() != 1:
            print(f"{tag:30s} CLOCKS NOT SHOWN")
            problems += 1
        o.reload()  # reconnect: the board must come back from the server
        o.wait_for_function("document.querySelectorAll('.board .cell .mark').length === 4", timeout=15000)
        x.wait_for_function("document.querySelector('p.sub').textContent.startsWith('Your move')", timeout=10000)
        x.locator(".board .cell").nth(2).click()
        x.wait_for_function("document.querySelector('p.sub').textContent.startsWith('You won')", timeout=10000)
        o.wait_for_function("document.querySelector('p.sub').textContent.endsWith(' won')", timeout=10000)
        o.wait_for_timeout(500)
        o.screenshot(path=str(OUT / f"{tag}-online-over.png"), full_page=True)
        problems += check(o, f"{tag}-online-over")
        if "Casual" not in x.locator("h1 + .chip, .between .chip").first.inner_text():
            print(f"{tag:30s} RATED/CASUAL CHIP MISSING")
            problems += 1
        x.click("button:has-text('Play again')")
        o.wait_for_selector("button:has-text('Accept rematch')", timeout=10000)
        o.click("button:has-text('Accept rematch')")
        for pg in (a, b):
            pg.wait_for_function(f"!location.hash.includes('{code}') && document.querySelector('p.sub').textContent.match(/move$/)", timeout=10000)
        if "Your move" not in sub(o):
            print(f"{tag:30s} REMATCH DID NOT SWAP WHO MOVES FIRST")
            problems += 1
        x.goto(f"{WEB}/#/history")  # the finished online game is in History, under the opponent's name
        x.wait_for_function("document.body.innerText.includes('Online ·')", timeout=20000)
        x.goto(f"{WEB}/#/profile")
        x.wait_for_selector(".badges li.done", timeout=15000)  # "First game" and "First online win"
        x.screenshot(path=str(OUT / f"{tag}-achievements.png"), full_page=True)
        problems += check(x, f"{tag}-achievements")
        for pg in (a, b):
            pg.goto(f"{WEB}/#/play")
            pg.click(".online-lobby .card:first-child button[role='radio']:has-text('Connect Four')")
        a.click("button:has-text('Quick match')")
        a.wait_for_function("document.querySelector('p.sub').textContent.startsWith('Looking')", timeout=10000)
        b.click("button:has-text('Quick match')")
        for pg in (a, b):
            pg.wait_for_selector(".c4", timeout=10000)
            pg.wait_for_function("document.querySelector('p.sub').textContent.match(/move$/)", timeout=10000)
        first = a if "Your move" in sub(a) else b
        first.locator(".c4col").nth(3).click()
        for pg in (a, b):
            pg.wait_for_function("document.querySelectorAll('.c4 .disc').length === 1", timeout=10000)
        second = b if first is a else a
        second.click("button:has-text('Offer a draw')")
        first.wait_for_selector("button:has-text('Accept draw')", timeout=10000)
        first.wait_for_timeout(500)
        first.screenshot(path=str(OUT / f"{tag}-online-c4.png"), full_page=True)
        problems += check(first, f"{tag}-online-c4")
        first.click("button:has-text('Accept draw')")
        for pg in (a, b):
            pg.wait_for_function("document.querySelector('p.sub').textContent.startsWith('Draw by agreement')", timeout=10000)
        problems += online_chess(a, b, tag)
    except Exception as exc:  # noqa: BLE001
        for i, pg in enumerate(pages):
            pg.screenshot(path=str(OUT / f"{tag}-online-fail-{i}.png"), full_page=True)
        print(f"{tag:30s} ONLINE FLOW FAILED: {str(exc).splitlines()[0][:160]}")
        problems += 1
    for e in dict.fromkeys(errors):
        print(f"{tag:8s} ERROR {e}")
    for pg in pages:
        pg.context.close()
    return problems + len(set(errors))


def online_chess(a, b, tag: str) -> int:
    """A chess quick match with a 10-minute clock: white's pawn runs to promotion (testing the piece picker),
    an illegal attempt and an out-of-turn click are refused, then black resigns."""
    problems = 0
    sub = lambda pg: pg.locator("p.sub").inner_text()  # noqa: E731
    sq = lambda name: (int(name[1]) - 1) * 8 + "abcdefgh".index(name[0])  # noqa: E731
    for pg in (a, b):
        pg.goto(f"{WEB}/#/play")
        pg.click(".online-lobby .card:first-child button[role='radio']:has-text('Chess')")
        pg.click(".online-lobby .card:first-child button[role='radio']:has-text('10 min')")
    a.click("button:has-text('Quick match')")
    a.wait_for_function("document.querySelector('p.sub').textContent.startsWith('Looking')", timeout=10000)
    b.click("button:has-text('Quick match')")
    for pg in (a, b):
        pg.wait_for_selector(".chess .pc", timeout=15000)
        pg.wait_for_function("document.querySelector('p.sub').textContent.match(/move$/)", timeout=10000)
    white = a if "Your move" in sub(a) else b
    black = b if white is a else a
    if "White" not in white.locator(".seats li").first.inner_text():
        print(f"{tag:30s} ONLINE CHESS: seat labels missing"); problems += 1
    black.evaluate(f"document.querySelector(\".chess .sq[data-sq='{sq('e7')}']\").click()")  # not black's turn: a message, nothing sent
    black.wait_for_selector(".notice.on", timeout=3000)
    line = ["e2e4", "d7d5", "e4d5", "c7c6", "d5c6", "g8f6", "c6b7", "e7e6", "b7a8"]
    for i, mv in enumerate(line):
        pg = white if i % 2 == 0 else black
        pg.wait_for_function("document.querySelector('p.sub').textContent.startsWith('Your move')", timeout=10000)
        pg.wait_for_selector(".chess .sq.can", timeout=10000)
        pg.locator(f".chess .sq[data-sq='{sq(mv[:2])}']").click()
        pg.locator(f".chess .sq[data-sq='{sq(mv[2:])}']").click()
        if mv == "b7a8":
            pg.wait_for_selector(".promo", timeout=5000)
            pg.screenshot(path=str(OUT / f"{tag}-online-chess-promo.png"), full_page=True)
            pg.click(".promo button[aria-label='queen']")
        for q in (white, black):
            q.wait_for_function(f"document.querySelectorAll('.online-san span:not(:empty)').length === {i + 1}", timeout=10000)
    if "a8=Q" not in white.locator(".online-san").inner_text():
        print(f"{tag:30s} ONLINE CHESS: promotion not shown as a8=Q"); problems += 1
    if white.locator(".seats .clock").count() != 2:
        print(f"{tag:30s} ONLINE CHESS: clocks missing"); problems += 1
    black.wait_for_timeout(400)
    black.screenshot(path=str(OUT / f"{tag}-online-chess.png"), full_page=True)
    problems += check(black, f"{tag}-online-chess")
    black.click("button:has-text('Resign')")
    black.click("button:has-text('Yes, resign')")
    white.wait_for_function("document.querySelector('p.sub').textContent.includes('resigned. You won')", timeout=10000)
    return problems


def story_flow(page, tag: str) -> int:
    """The home page's scroll story: each stage's caption shows as you scroll, and the last offers the buttons."""
    bad = 0
    page.goto(f"{WEB}/#/tictactoe")
    page.wait_for_timeout(200)
    page.goto(f"{WEB}/#/")
    page.wait_for_selector(".story-sticky", timeout=10000)
    total = page.evaluate("document.querySelector('.story').getBoundingClientRect().height - innerHeight")
    for i, title in enumerate(["Play against minds", "It looks ahead", "It weighs every line", "It learns from experience", "It tells you why", "Now play it"]):
        page.evaluate(f"window.scrollTo(0, {int(total * (i + 0.5) / 6) + 40})")
        page.wait_for_timeout(350)
        shown = page.evaluate(f"[...document.querySelectorAll('.story-cap')].some(c => c.textContent.includes({json.dumps(title)}) && +getComputedStyle(c).opacity > 0.8)")
        if not shown:
            print(f"{tag:8s} STORY stage {i} caption not shown: {title}")
            bad += 1
    page.screenshot(path=str(OUT / f"{tag}-story-end.png"))
    if not page.locator(".story-cap a:has-text('Play chess')").is_visible():
        print(f"{tag:8s} STORY last stage has no Play chess button")
        bad += 1
    bad += check(page, f"{tag}-story")
    page.evaluate("window.scrollTo(0, 0)")
    return bad


def rookie_flow(page, tag: str) -> int:
    """Teach Rookie: untrained it sees every move as equal; after training on the sample file it takes the free
    bishop in the same position; then reset."""
    bad = 0
    try:
        page.goto(f"{WEB}/#/")
        page.wait_for_timeout(300)
        page.goto(f"{WEB}/#/rookie")
        page.wait_for_selector(".side-cards .chip", timeout=15000)
        if page.locator("button:has-text('Reset to untrained')").count():
            page.click("button:has-text('Reset to untrained')")
        page.wait_for_selector("text=Untrained", timeout=15000)
        page.click("button:has-text('Offer it a free piece')")
        page.wait_for_selector("text=looked the same to it", timeout=15000)
        page.screenshot(path=str(OUT / f"{tag}-rookie-untrained.png"), full_page=True)
        page.set_input_files("input[type=file]", str(Path(__file__).resolve().parents[1] / "public" / "rookie-sample.csv"))
        page.wait_for_selector("text=to see what changed", timeout=30000)
        page.click("button:has-text('Same position again')")
        page.wait_for_selector("text=Same position, different brain", timeout=15000)
        page.wait_for_function("!document.body.innerText.includes('looked the same to it')", timeout=15000)
        played = page.locator(".why-tbl tr.sel td").first.inner_text().replace("(played)", "").strip()
        if "xa6" not in played:
            print(f"{tag:8s} ROOKIE did not take the bishop after training: {played}")
            bad += 1
        for panel in ("The last training run", "How each value grew", "Where it learned it", "Are its chances honest?", "Right and wrong calls", "Your training runs", "What it sees on the board"):
            if not page.locator(f"text={panel}").count():
                print(f"{tag:8s} ROOKIE panel missing: {panel}")
                bad += 1
        # Rookie's own review of the game so far: stepping to 2.Ba6 must show it as a slip
        page.click("button:has-text('Review the game so far')")
        page.wait_for_selector("text=Game review by Rookie", timeout=30000)
        page.click(".rk-mv:has-text('Ba6')")
        verdict = page.locator(".rk-verdict .chip").inner_text()
        if verdict not in ("Mistake", "Blunder", "Inaccuracy"):
            print(f"{tag:8s} ROOKIE review did not flag 2.Ba6: {verdict}")
            bad += 1
        page.click("button[aria-label='Next move']")
        page.wait_for_selector(".rk-stepper >> text=4 of 4", timeout=5000)
        # the one-click samples: the shuffled file must teach it nothing
        page.get_by_role("radio", name="Shuffled").click()
        page.click("button:has-text('Train on this sample')")
        page.wait_for_selector("text=no real pattern in this data", timeout=30000)
        bad += check(page, f"{tag}-rookie")
        page.screenshot(path=str(OUT / f"{tag}-rookie-trained.png"), full_page=True)
        page.click("button:has-text('Reset to untrained')")
        page.wait_for_selector("text=Untrained", timeout=10000)
        print(f"{tag:8s} rookie ok ({played})")
    except Exception as exc:  # noqa: BLE001
        print(f"{tag:8s} ROOKIE FAILED {str(exc)[:200]}")
        page.screenshot(path=str(OUT / f"{tag}-rookie-fail.png"), full_page=True)
        bad += 1
    return bad


def main() -> int:
    token, problems = seed(), 0
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, (w, h) in VIEWPORTS.items():
            opts = {"viewport": {"width": w, "height": h}, "device_scale_factor": 2 if name == "phone" else 1, "is_mobile": name == "phone", "has_touch": name == "phone"}
            ctx = browser.new_context(**opts)
            ctx.add_init_script(f"if (!localStorage.getItem('auth.token')) localStorage.setItem('auth.token', {json.dumps(token)}); localStorage.setItem('settings.v1', JSON.stringify({{presenter: true, motion: 'full'}}));")
            page, errors = ctx.new_page(), []
            page.on("pageerror", lambda e: errors.append(f"page error: {e}"))
            page.on("console", lambda m: errors.append(f"console: {m.text[:120]}") if m.type == "error" and "ERR_NAME_NOT_RESOLVED" not in m.text else None)
            page.on("requestfailed", lambda r: errors.append(f"request failed: {r.url[-60:]}") if "fonts.g" not in r.url else None)
            for route in ROUTES:
                page.goto(f"{WEB}/#{route}")
                page.wait_for_timeout(900)
                r = page.evaluate(OVERFLOW)
                flag = r["scrollW"] > r["clientW"] + 1 or r["bad"]
                problems += bool(flag)
                print(f"{name:8s} {route:11s} {'OVERFLOW ' + str(r) if flag else 'ok'}")
            if name == "phone":
                page.goto(f"{WEB}/#/")
                page.wait_for_timeout(500)
                page.click("button[aria-label='Open menu']")
                page.wait_for_timeout(400)
                page.screenshot(path=str(OUT / "phone-menu.png"))
                page.click("a[href='#/history']")
                page.wait_for_timeout(500)
            for label, game in (("tictactoe", "Tic-Tac-Toe"), ("connect4", "Connect Four")):
                page.goto(f"{WEB}/#/")  # leave History first so its list remounts
                page.wait_for_timeout(300)
                page.goto(f"{WEB}/#/history")
                page.wait_for_timeout(900)
                page.locator("li.entry", has_text=game, has_not_text="Online").first.locator("button", has_text="Replay").click()
                page.wait_for_timeout(500)
                page.click("button:has-text('Analyse this game')")
                page.wait_for_selector(".review-anchor", timeout=30000)
                page.wait_for_timeout(1800)
                r = page.evaluate(OVERFLOW)
                problems += bool(r["scrollW"] > r["clientW"] + 1 or r["bad"])
                print(f"{name:8s} analysis-{label:9s} {'OVERFLOW ' + str(r) if r['bad'] or r['scrollW'] > r['clientW'] + 1 else 'ok'}")
                page.screenshot(path=str(OUT / f"{name}-analysis-{label}.png"), full_page=True)
            if name in ("phone", "desktop"):
                problems += play_to_analysis(page, f"{name}-tictactoe-flow", "/tictactoe", ".board .cell", via_dialog=True)
                problems += arena_flow(page, name)
                problems += play_to_analysis(page, f"{name}-tictactoe-flow-b", "/tictactoe", ".board .cell", via_dialog=False)
                problems += adaptive_flow(page, name)
            problems += profile_flow(page, name)
            problems += coach_flow(page, name)
            problems += agents_flow(page, name)
            problems += admin_flow(page, name)
            problems += online_flow(browser, name, opts)
            problems += chess_flow(page, name)
            problems += rookie_flow(page, name)
            problems += story_flow(page, name)
            for e in dict.fromkeys(errors):
                print(f"{name:8s} ERROR {e}")
            problems += len(set(errors))
            ctx.close()
        browser.close()
    print("PROBLEMS:", problems)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
