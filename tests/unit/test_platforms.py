import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_release_publishes_every_platform():
    """A platform without an upload step is built but never published, and nothing else fails."""
    platforms = set(yaml.safe_load((ROOT / "charmcraft.yaml").read_text())["platforms"])
    workflow = (ROOT / ".github/workflows/release.yml").read_text()
    uploaded = re.findall(r"charmcraft upload .*/polkadot_(\S+)-amd64\.charm", workflow)
    assert {f"{base}:amd64" for base in uploaded} == platforms
