"""The quality score used to rank configurations (SPEC §7.4).

Per question: an answerable question scores the mean of its faithfulness and coverage
that were scored (a false abstention has coverage 0 and no faithfulness); an unanswerable
question scores its correct abstention (1 when the bot abstained). A question with any
error has no quality. A config's quality is the mean over its questions, so each type of
question weighs by its share of the set.
"""

from collections.abc import Mapping
from typing import Any

FORMULA = (
    "qualidade = média por pergunta de: (respondível) média de fidelidade e cobertura; "
    "(não respondível) abstenção correta. Perguntas com erro ficam de fora e são contadas à parte."
)


def question_quality(row: Mapping[str, Any]) -> float | None:
    if any(row["errors"].values()):
        return None
    scores = row["scores"]
    if not row["answerable"]:
        value = scores["correct_abstention"]
        return None if value is None else float(value)
    parts = [scores[m] for m in ("faithfulness", "coverage") if scores[m] is not None]
    return sum(parts) / len(parts) if parts else None
