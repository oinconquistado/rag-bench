"""Connector smoke: the e5 model downloads, loads and embeds Portuguese sensibly."""

import math

import pytest

from ragbench.embeddings import CachedEmbedder

pytestmark = pytest.mark.integration


def test_e5_downloads_and_embeds(e5: CachedEmbedder) -> None:
    query = e5.embed(["posso devolver um produto comprado pela internet?"], "query")[0]
    good, bad = e5.embed(
        [
            "O consumidor pode desistir do contrato, no prazo de 7 dias.",
            "A pena de detenção será aplicada ao infrator reincidente.",
        ],
        "passage",
    )
    assert len(query) == 384
    assert math.isclose(sum(x * x for x in query), 1.0, rel_tol=1e-4)
    cosine = lambda a, b: sum(x * y for x, y in zip(a, b, strict=True))  # noqa: E731
    assert cosine(query, good) > cosine(query, bad)
