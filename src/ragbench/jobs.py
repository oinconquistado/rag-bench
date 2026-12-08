"""The scheduled evaluation's last step (ADR 0013): a run's report reaches the API only
when the run may be published (`report.publish`); the whole site is replaced at once."""

import tempfile
from pathlib import Path

from ragbench.report import build_report
from ragbench.report.publish import publish_problems
from ragbench.store.site import SiteStore, site_files


def publish_run(run_dir: Path, site: SiteStore, agreement: Path | None) -> list[str]:
    """Publish the run's report; return why it may not be published (nothing is written)."""
    problems = publish_problems(run_dir)
    if problems:
        return problems
    with tempfile.TemporaryDirectory() as out:
        build_report(run_dir, Path(out), agreement)
        site.replace(site_files(Path(out)))
    return []
