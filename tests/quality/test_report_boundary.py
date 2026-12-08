"""Guard: the report reads run files only; it never loads the runner, LLM client or store."""

import subprocess
import sys

FORBIDDEN = ("ragbench.runner", "ragbench.llm", "ragbench.store", "ragbench.embeddings",
             "ragbench.generate", "ragbench.factory")  # fmt: skip


def test_the_report_does_not_load_the_pipeline() -> None:
    code = "import sys, ragbench.report; print('\\n'.join(sorted(sys.modules)))"
    loaded = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    ).stdout.split()
    leaked = [m for m in loaded if m.startswith(FORBIDDEN)]
    assert leaked == []
