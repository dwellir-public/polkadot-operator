from pathlib import Path

import yaml


def test_release_builds_every_platform():
    """The release publishes only the artifacts of its build jobs, so every platform needs one."""
    root = Path(__file__).parents[2]
    platforms = set(yaml.safe_load((root / "charmcraft.yaml").read_text())["platforms"])
    jobs = yaml.safe_load((root / ".github/workflows/release.yml").read_text())["jobs"]
    built = {step["run"].split("--platform ")[1].strip() for job in jobs.values() for step in job["steps"] if "charmcraft pack" in step.get("run", "")}
    assert built == platforms
