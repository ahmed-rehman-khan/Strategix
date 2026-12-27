import pytest
from fastapi.testclient import TestClient

from app.domain.agents.chess_search import MATE, ChessAgent
from app.domain.games.chess import ChessGame, Position, encode, perft, uci
from app.main import app

client = TestClient(app)
SQ = {f + r: i for i, (f, r) in enumerate((f, str(r)) for r in range(1, 9) for f in "abcdefgh")}


def mv(text: str, promo: int = 0) -> int:
    return encode(SQ[text[:2]], SQ[text[2:4]], promo)


@pytest.mark.parametrize(("fen", "counts"), [
    ("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1", [20, 400, 8902]),
    ("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", [48, 2039]),  # castling, pins, en passant
    ("8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", [14, 191, 2812]),
    ("r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", [6, 264, 9467]),  # promotions
    ("rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", [44, 1486]),
])
def test_move_generator_matches_the_published_perft_counts(fen: str, counts: list[int]) -> None:
    p = Position.from_fen(fen)
    assert [perft(p, d) for d in range(1, len(counts) + 1)] == counts
    assert p.fen() == fen  # make/unmake left the position exactly as it was


def test_notation_covers_castling_promotion_disambiguation_and_mate() -> None:
    p = Position.from_fen("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1")
    assert p.san(mv("e1g1")) == "O-O" and p.san(mv("e1c1")) == "O-O-O"
    assert p.san(mv("a1d1")) == "Rd1"  # the king blocks the other rook
    two = Position.from_fen("4k3/8/8/8/8/8/8/R4RK1 w - - 0 1")
    assert two.san(mv("a1d1")) == "Rad1" and two.san(mv("f1d1")) == "Rfd1"  # both rooks can reach d1
    q = Position.from_fen("8/P5k1/8/8/8/8/8/4K3 w - - 0 1")
    assert q.san(mv("a7a8", 5)) == "a8=Q"
    scholar = Position.from_fen("r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 2 4")
    assert scholar.san(mv("h5f7")) == "Qxf7#"


def test_game_endings() -> None:
    assert Position.from_fen("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1").outcome() == ("stalemate", None)
    assert Position.from_fen("8/8/4k3/8/8/2B5/4K3/8 w - - 0 1").outcome() == ("material", None)
    assert Position.from_fen("8/8/4k3/8/8/2B5/4KN2/8 w - - 0 1").outcome() is None  # two minors can still mate
    assert Position.from_fen("4k3/8/8/8/8/8/8/R3K3 w - - 100 80").outcome() == ("fifty", None)
    p = Position.start()
    for m in ["g1f3", "g8f6", "f3g1", "f6g8"] * 2:
        p.make(mv(m))
    assert p.outcome() == ("repetition", None)
    fools = Position.from_moves([mv("f2f3"), mv("e7e5"), mv("g2g4"), mv("d8h4")])
    assert fools.outcome() == ("checkmate", 1)
    with pytest.raises(ValueError):
        Position.from_moves([mv("e2e5")])


def test_en_passant_is_only_available_for_one_move() -> None:
    p = Position.from_moves([mv("e2e4"), mv("a7a6"), mv("e4e5"), mv("d7d5")])
    assert mv("e5d6") in p.legal_moves()
    p.make(mv("g1f3"))
    p.make(mv("a6a5"))
    assert mv("e5d6") not in p.legal_moves()


def test_engine_mates_wins_material_and_leaves_the_board_untouched() -> None:
    fen = "r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 2 4"
    p = Position.from_fen(fen)
    a = ChessAgent(depth=2)
    assert uci(a.best(p)) == "h5f7" and a.value >= MATE - 100 and p.fen() == fen
    free_queen = Position.from_fen("rnb1kbnr/pppp1ppp/8/4p1q1/3P4/2N5/PPP1PPPP/R1BQKBNR w KQkq - 0 3")
    assert uci(ChessAgent(depth=2).best(free_queen)) == "c1g5"
    timed = ChessAgent(depth=None, time_ms=300)
    start = Position.start()
    m = timed.best(start)
    assert m in start.legal_moves() and timed.reached >= 2 and start.fen() == Position.start().fen()
    g = ChessGame()
    assert g.to_play(g.apply(g.initial_state(), m)) == 1


def guest() -> dict[str, str]:
    return {"Authorization": f"Bearer {client.post('/auth/guest').json()['token']}"}


def test_api_plays_validates_and_records() -> None:
    start = client.post("/games/chess/position", json={"moves": []}).json()
    assert len(start["legal"]) == 20 and start["turn"] == 0 and start["board"][4] == 6 and start["board"][60] == -6
    assert {x["san"] for x in start["legal"]} >= {"e4", "Nf3"}
    r = client.post("/games/chess/move", json={"moves": [mv("e2e4")], "level": "easy"}).json()
    assert r["position"]["turn"] == 0 and r["move"] in {x["move"] for x in start["legal"]} | set(range(4096))
    assert client.post("/games/chess/move", json={"moves": [mv("e2e5")]}).status_code == 422
    h = guest()
    fools = [{"cell": mv("f2f3"), "by": "human"}, {"cell": mv("e7e5"), "by": "ai"}, {"cell": mv("g2g4"), "by": "human"},
             {"cell": mv("d8h4"), "by": "ai"}]
    saved = client.post("/history/chess", json={"agent": "search", "label": "Search AI · medium", "human_mark": 1, "moves": fools}, headers=h)
    assert saved.status_code == 200 and saved.json()["result"] == "loss"
    seen = client.get("/history/decisions", params={"game": "chess"}, headers=h).json()
    assert [d["san"] for d in seen] == ["Qh4#", "e5"] and len(seen[0]["before"]) == 64  # newest first
    unfinished = fools[:2]
    assert client.post("/history/chess", json={"agent": "search", "label": "x", "human_mark": 1, "moves": unfinished}, headers=h).status_code == 422
    resigned = client.post("/history/chess", json={"agent": "search", "label": "x", "human_mark": 1, "moves": unfinished, "resigned": True}, headers=h)
    assert resigned.json()["result"] == "loss"
    # The review runs in the background: first a 202 with progress, then (the test client runs background tasks at
    # once) the finished review. Fool's mate: g4 is the blunder that allows mate, Qh4 is the best move.
    first = client.get(f"/history/{saved.json()['id']}/analysis", headers=h)
    assert first.status_code == 202 and first.json()["status"] == "pending"
    review = client.get(f"/history/{saved.json()['id']}/analysis", headers=h).json()
    labels = [m["label"] for m in review["moves"]]
    assert labels[2] == "blunder" and labels[3] == "best"
    assert review["moves"][2]["best_san"] and review["moves"][3]["eval_white"] == -10.0
    assert review["summary"]["human"]["counts"]["blunder"] == 1
    assert all(d["game"] == "chess" and d["san"] for d in client.get("/history/decisions", headers=h).json())


def test_replay_gives_every_board_and_its_notation() -> None:
    frames = client.post("/games/chess/replay", json={"moves": [mv("e2e4"), mv("e7e5"), mv("g1f3")]}).json()
    assert [f["san"] for f in frames] == [None, "e4", "e5", "Nf3"] and frames[3]["board"][SQ["f3"]] == 2 and frames[3]["board"][SQ["g1"]] == 0


def test_engine_noise_never_picks_a_refuted_move() -> None:
    """Regression: alpha-beta gives refuted root moves only an upper bound, which can equal the best score. The
    level's random noise must choose only among exactly scored moves, or the engine hangs pieces for nothing."""
    import random

    fen = "r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4"
    for seed in range(12):
        p = Position.from_fen(fen)
        agent = ChessAgent(depth=3, jitter=15, rng=random.Random(seed))
        m = agent.best(p)
        assert m in agent.exact_done
        assert agent.scores[m] >= max(agent.scores.values()) - 15
        after = Position.from_fen(fen)
        after.make(m)
        reply = ChessAgent(depth=2)
        reply.best(after)
        assert -reply.value >= agent.scores[m] - 150  # the opponent's best reply does not win material back


def test_move_facts_on_random_games() -> None:
    """The move descriptions never crash (edge files, promotions, castling, en passant) and name real things."""
    import random

    from app.domain.agents.chess_explain import describe

    rng = random.Random(5)
    for _ in range(30):
        p = Position.start()
        for _ in range(rng.randint(10, 160)):
            legal = p.legal_moves()
            if not legal or p.outcome():
                break
            m = rng.choice(legal)
            for fact in describe(p, m):
                assert fact.endswith(".") and len(fact) < 140
            p.make(m)


def test_known_move_facts() -> None:
    from app.domain.agents.chess_explain import describe

    p = Position.from_fen("r1bqkb1r/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4")
    castle = encode(4, 6)
    assert any("Castles kingside" in f for f in describe(p, castle))
    fork = Position.from_fen("r3k3/8/8/1N6/8/8/8/4K3 w q - 0 1")  # Nc7+ forks king and rook
    facts = describe(fork, encode(33, 50))
    assert any("check" in f for f in facts) and any("rook on a8" in f for f in facts)


def test_book_lines_are_legal_and_named() -> None:
    from app.domain.agents.chess_book import LINES, opening_name

    for opening, line in LINES.items():
        p = Position.start()
        for u in line.split():
            p.make({uci(m): m for m in p.legal_moves()}[u])
        assert opening_name(line.split()) == opening
    assert opening_name(("e2e4", "c7c5")) == "Sicilian Defence"


def test_fast_evaluation_matches_the_trained_formula() -> None:
    """The engine's fast evaluator must equal the plain weighted feature sum that the training fits."""
    import random

    from app.domain.agents.chess_eval import HAND, Evaluator, linear_score

    ev, rng = Evaluator(HAND, "hand"), random.Random(3)
    for _ in range(40):
        p = Position.start()
        for _ in range(rng.randint(0, 100)):
            legal = p.legal_moves()
            if not legal:
                break
            p.make(rng.choice(legal))
        white = linear_score(p, HAND)
        fast = ev(p)
        if abs(white) > 300:
            continue  # the endgame mop-up term may apply
        assert abs(fast - (white if p.turn == 0 else -white)) <= 1


def test_zobrist_key_matches_a_fresh_position() -> None:
    import random

    rng = random.Random(9)
    p = Position.start()
    for _ in range(120):
        legal = p.legal_moves()
        if not legal:
            break
        p.make(rng.choice(legal))
        assert p.keys[-1] == Position.from_fen(p.fen()).keys[-1]


def test_engine_finds_a_mate_that_pruning_once_hid() -> None:
    """Regression: reverse futility pruning made the engine miss this mating attack (Win at Chess no. 1)."""
    p = Position.from_fen("2rr3k/pp3pp1/1nnqbN1p/3pN3/2pP4/2P3Q1/PPB4P/R4RK1 w - - 0 1")
    a = ChessAgent(depth=3)
    assert p.san(a.best(p)) == "Qg6" and a.value > MATE - 1000


def _moves(seq: str) -> list[int]:
    p, out = Position.start(), []
    for u in seq.split():
        m = {uci(x): x for x in p.legal_moves()}[u]
        p.make(m)
        out.append(m)
    return out


def test_rule_coach_sees_mate_forks_and_loose_pieces() -> None:
    from app.domain.coach.chess_coach import advise_chess

    mate = advise_chess(_moves("f2f3 e7e5 g2g4"))
    assert mate["hint_san"] == "Qh4#" and mate["advice"][0]["rule"] == "mate_now" and mate["outcome"]["verdict"] == "win"
    fork = advise_chess(_moves("e2e4 e7e6 d1h5 g8f6"))  # Nf6 attacks the queen on h5 and the pawn on e4
    rules = {a["rule"] for a in fork["advice"]}
    assert {"their_threat", "hanging", "plan"} <= rules
    assert fork["hint_san"] in {x["san"] for x in client.post("/games/chess/position", json={"moves": _moves("e2e4 e7e6 d1h5 g8f6")}).json()["legal"]}
    assert all(s["tool"] for s in fork["steps"]) and any(r["fired"] for r in fork["rules"])


def test_llm_chess_coach_is_checked() -> None:
    from app.domain.coach.chess_llm_coach import check_text, explain_chess

    moves = _moves("e2e4 e7e6 d1h5 g8f6")
    hint = client.post("/games/chess/coach", json={"moves": moves}).json()["hint_san"].rstrip("+#")

    def says(text: str):
        return lambda messages, tools: {"content": text, "provider": "fake", "model": "fake-1"}

    good = explain_chess(moves, says(f"Your queen is attacked, so play {hint} to keep it safe."))
    assert good["source"] == "llm"
    stray = explain_chess(moves, says(f"Play {hint}, or try Qxf7 instead."))
    assert stray["source"] == "template" and any("not checked" in p for p in stray["problems"])
    assert explain_chess(moves, says("Keep your queen safe."))["source"] == "template"  # did not name the move

    calls = iter([
        {"content": "", "provider": "fake", "model": "fake-1",
         "tool_calls": [{"id": "1", "function": {"name": "check_move", "arguments": '{"move": "Qxf7"}'}}]},
        {"content": f"Qxf7 just loses the queen, so play {hint}.", "provider": "fake", "model": "fake-1"},
    ])
    checked = explain_chess(moves, lambda messages, tools: next(calls))
    assert checked["source"] == "llm" and checked["steps"][0]["result"]["rating"] in ("mistake", "blunder")
    assert check_text("Play Nf3 with **bold**", "Nf3", {"Nf3"}) == ["used markdown"]


def test_chess_coach_endpoints() -> None:
    moves = _moves("e2e4 e7e5")
    rule = client.post("/games/chess/coach", json={"moves": moves})
    assert rule.status_code == 200 and rule.json()["game"] == "chess"
    explained = client.post("/games/chess/coach/explain", json={"moves": moves}).json()
    assert explained["source"] == "template"  # no model is configured in tests
    assert client.post("/games/chess/coach", json={"moves": _moves("f2f3 e7e5 g2g4 d8h4")}).status_code == 422


def test_written_report_for_chess_uses_notation_and_is_checked() -> None:
    from app.domain.analysis.chess_review import review_chess
    from app.domain.coach.game_report import check_report, report_facts, template_report, write_report

    moves = _moves("f2f3 e7e5 g2g4 d8h4")
    analysis = {"result": "loss", **review_chess([("human" if i % 2 == 0 else "ai", m) for i, m in enumerate(moves)], time_ms=150)}
    facts, named = report_facts("chess", analysis, "Search AI · hard")
    assert "g4" in named and any("Game: Chess" in f for f in facts)
    plain = template_report("chess", analysis, "Search AI · hard")
    assert "g4" in plain
    best = analysis["moves"][2]["best_san"].rstrip("+#")
    ok = f"You lost after 2 moves. At move 2 you played g4 where {best} was the move to find."
    assert check_report("chess", ok, facts, named, "loss") == []
    assert any("does not mention" in p for p in check_report("chess", "You lost. At move 2, Bb5 was better.", facts, named, "loss"))
    written = write_report("chess", analysis, "Search AI · hard", lambda messages, tools: {"content": ok, "provider": "fake", "model": "fake-1"})
    assert written["source"] == "llm"


def test_adaptive_works_for_chess() -> None:
    from app.domain.modelling.features import centrality

    assert centrality("chess", 28) == 1.0 and centrality("chess", 0) == 0.0  # e4 and a1
    token = client.post("/auth/guest").json()["token"]
    r = client.get("/profile/adaptive", params={"game": "chess"}, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200 and r.json()["settings"]["depth"] in (1, 2, 3, 4)


def test_llm_chess_coach_material_claims_are_checked() -> None:
    from app.domain.coach.chess_llm_coach import check_text, explain_chess, material

    moves = _moves("e2e4 d7d5 g1f3 d5e4")  # white is a pawn down
    p = Position.from_moves(moves)
    assert material(p) == -1
    assert any("level" in x for x in check_text("Play Ng5, keeping material balanced.", "Ng5", {"Ng5"}, -1))
    assert any("ahead" in x for x in check_text("You are up a pawn, so play Ng5.", "Ng5", {"Ng5"}, -1))
    assert check_text("You are a pawn down, so play Ng5.", "Ng5", {"Ng5"}, -1) == []
    hint = client.post("/games/chess/coach", json={"moves": moves}).json()["hint_san"].rstrip("+#")
    replies = iter([f"Play {hint}, keeping material balanced.", f"You are a pawn behind; play {hint} to keep your knight safe."])
    fixed = explain_chess(moves, lambda messages, tools: {"content": next(replies), "provider": "fake", "model": "fake-1"})
    assert fixed["source"] == "llm" and "behind" in fixed["text"]  # rejected once, then rewritten
