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
    unfinished = fools[:2]
    assert client.post("/history/chess", json={"agent": "search", "label": "x", "human_mark": 1, "moves": unfinished}, headers=h).status_code == 422
    resigned = client.post("/history/chess", json={"agent": "search", "label": "x", "human_mark": 1, "moves": unfinished, "resigned": True}, headers=h)
    assert resigned.json()["result"] == "loss"
    assert client.get(f"/history/{saved.json()['id']}/analysis", headers=h).status_code == 409
    assert client.get("/history/decisions", headers=h).json() == []  # the Inspector is not for chess yet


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
