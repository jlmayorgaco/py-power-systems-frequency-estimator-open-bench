"""Write a minimal local CycloneDX SBOM from a wheel's public metadata.

The output contains package/dependency names only. It excludes machine data,
source paths, user names, Git data, and installed-environment inventories.
The command does not upload the SBOM or contact a vulnerability service.
"""

from __future__ import annotations

import argparse
from email.parser import Parser
import json
from pathlib import Path
import re
import sys
from typing import Any
import zipfile


def _normal_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def sbom_from_wheel(wheel: Path) -> dict[str, Any]:
    """Create a CycloneDX component graph from wheel METADATA requirements."""
    with zipfile.ZipFile(wheel) as archive:
        metadata_paths = [
            name for name in archive.namelist() if name.endswith(".dist-info/METADATA")
        ]
        if len(metadata_paths) != 1:
            raise ValueError("wheel must contain exactly one dist-info/METADATA")
        metadata = Parser().parsestr(archive.read(metadata_paths[0]).decode("utf8"))
    package = metadata.get("Name")
    version = metadata.get("Version")
    if not package or not version:
        raise ValueError("wheel METADATA must declare Name and Version")
    root_ref = f"pkg:pypi/{_normal_name(package)}@{version}"
    components: list[dict[str, str]] = []
    dependencies: list[str] = []
    seen: set[str] = set()
    for requirement in metadata.get_all("Requires-Dist", []):
        name = re.split(r"[<=>!~;\s\[]", requirement, maxsplit=1)[0]
        normalized = _normal_name(name)
        if not normalized:
            raise ValueError(f"cannot parse dependency declaration: {requirement!r}")
        purl = f"pkg:pypi/{normalized}"
        if purl in seen:
            continue
        seen.add(purl)
        component = {
            "type": "library",
            "name": name,
            "scope": "optional" if "extra ==" in requirement else "required",
            "purl": purl,
            "bom-ref": purl,
        }
        components.append(component)
        dependencies.append(purl)
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "version": 1,
        "metadata": {
            "component": {
                "type": "library",
                "name": package,
                "version": version,
                "purl": root_ref,
                "bom-ref": root_ref,
            },
        },
        "components": sorted(components, key=lambda item: item["name"].casefold()),
        "dependencies": [{"ref": root_ref, "dependsOn": sorted(dependencies)}],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        bom = sbom_from_wheel(args.wheel)
        args.output.write_text(
            json.dumps(bom, indent=2, sort_keys=True, allow_nan=False) + "\n",
            encoding="utf8",
        )
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
    print(f"Wrote local SBOM: {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
