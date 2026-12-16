"""Local SBOM contains declared package metadata without environment details."""

import json
from pathlib import Path
import zipfile

from scripts.release_sbom import sbom_from_wheel


def test_sbom_uses_only_wheel_package_metadata(tmp_path: Path) -> None:
    wheel = tmp_path / "sample.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(
            "sample-1.0.dist-info/METADATA",
            """Metadata-Version: 2.1
Name: OpenFreqBench
Version: 0.2.0.dev0
Requires-Dist: numpy>=1.24
Requires-Dist: pandas>=2.0
Requires-Dist: dss-python>=0.14; extra == 'opendss'
""",
        )
    bom = sbom_from_wheel(wheel)
    serialized = json.dumps(bom)
    assert bom["bomFormat"] == "CycloneDX"
    assert bom["metadata"]["component"]["version"] == "0.2.0.dev0"
    assert [component["scope"] for component in bom["components"]] == [
        "optional",
        "required",
        "required",
    ]
    assert str(tmp_path) not in serialized
    assert "host" not in serialized.lower()
