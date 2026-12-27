from app.domain.coach.move_facts import move_facts


def test_tictactoe_facts() -> None:
    assert move_facts("tictactoe", [0], 4) == ["It takes the centre, which is part of four possible lines."]
    # X has the top-left and top squares; O blocks at the top-right and threatens the diagonal through the centre
    facts = move_facts("tictactoe", [0, 4, 1], 2)
    assert facts[0] == "It blocks your win at the top-right square." and "bottom-left" in facts[1]
    assert move_facts("tictactoe", [0, 4, 1, 3], 2) == ["It completes a line and wins."]


def test_connect_four_facts() -> None:
    assert move_facts("connect4", [3, 2, 3, 2, 3], 3)[0] == "It blocks your win at column 4."
    lost = move_facts("connect4", [3, 3, 4, 4, 2], 2)  # the first player can win in column 2 or 6
    assert lost[0].startswith("You already have 2 winning moves (column 2 and column 6)")
    assert move_facts("connect4", [0] * 6, 0) == []  # a full column is not a legal move
