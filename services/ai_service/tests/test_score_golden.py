import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import score_golden  # noqa: E402


def test_report_covers_every_skill_and_level(capsys):
    row = score_golden.score("mock")
    assert "| mock | 6/6 |" in row  # 2 skills x 3 levels
    assert "/60 |" in row
    assert capsys.readouterr().err.count("answers") == 0
