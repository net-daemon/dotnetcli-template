#!/usr/bin/env python3
"""Check that the CLI templates pin one consistent NetDaemon runtime version.

Usage:
  check_netdaemon_pins.py source <templates-dir>
      Check every NetDaemon pin in the template sources and print the version.
  check_netdaemon_pins.py generated <project-dir> <version>
      Check that a generated project resolves every NetDaemon package and the
      local nd-codegen tool to <version>. Run `dotnet restore` first.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

PACKAGE_REFERENCE = re.compile(
    r'<PackageReference\s+Include="(NetDaemon\.[^"]+)"\s+Version="([^"]+)"'
)
CODEGEN_INSTALL = re.compile(r"NetDaemon\.HassModel\.CodeGen\s+--version\s+(\S+)")
CODEGEN_TOOL = "netdaemon.hassmodel.codegen"
TEMPLATES = ("netdaemon", "netdaemon_src")


def fail(message: str) -> None:
    print(f"::error::{message}")
    sys.exit(1)


def codegen_manifest_version(manifest: Path) -> str | None:
    tools = json.loads(manifest.read_text(encoding="utf-8")).get("tools", {})
    tool = tools.get(CODEGEN_TOOL)
    return tool.get("version") if tool else None


def check_source(templates_dir: Path) -> None:
    pins: list[tuple[str, str, str]] = []
    for name in TEMPLATES:
        template = templates_dir / name
        if not template.is_dir():
            fail(f"Template folder {template} is missing")

        projects = sorted(template.glob("*.csproj"))
        if len(projects) != 1:
            fail(f"Expected one project file in {template}, found {len(projects)}")
        references = PACKAGE_REFERENCE.findall(projects[0].read_text(encoding="utf-8"))
        if not references:
            fail(f"{projects[0]} has no NetDaemon package references")
        pins += [(str(projects[0]), package, version) for package, version in references]

        manifest = template / ".config" / "dotnet-tools.json"
        version = codegen_manifest_version(manifest)
        if version is None:
            fail(f"{manifest} does not pin {CODEGEN_TOOL}")
        pins.append((str(manifest), CODEGEN_TOOL, version))

        dockerfile = template / ".devcontainer" / "Dockerfile"
        installs = CODEGEN_INSTALL.findall(dockerfile.read_text(encoding="utf-8"))
        if len(installs) != 1:
            fail(f"Expected one pinned nd-codegen install in {dockerfile}, found {len(installs)}")
        pins.append((str(dockerfile), "NetDaemon.HassModel.CodeGen", installs[0]))

    versions = sorted({version for _, _, version in pins})
    for path, package, version in pins:
        print(f"{version:>12}  {package}  ({path})")
    if len(versions) != 1:
        fail(f"The templates pin more than one NetDaemon version: {', '.join(versions)}")
    print(f"All {len(pins)} NetDaemon pins use {versions[0]}")
    print(f"version={versions[0]}")


def check_generated(project_dir: Path, expected: str) -> None:
    listing = subprocess.run(
        ["dotnet", "list", "package", "--format", "json"],
        cwd=project_dir,
        check=True,
        capture_output=True,
        text=True,
    )
    packages = [
        (package["id"], package["resolvedVersion"])
        for project in json.loads(listing.stdout)["projects"]
        for framework in project.get("frameworks", [])
        for package in framework.get("topLevelPackages", [])
        if package["id"].startswith("NetDaemon.")
    ]
    if not packages:
        fail(f"No NetDaemon packages were resolved in {project_dir}")

    tool = codegen_manifest_version(project_dir / ".config" / "dotnet-tools.json")
    resolved = packages + [(CODEGEN_TOOL, tool or "missing")]
    for package, version in resolved:
        print(f"{version:>12}  {package}")
    wrong = [f"{package} {version}" for package, version in resolved if version != expected]
    if wrong:
        fail(f"Expected NetDaemon {expected} in {project_dir}, got: {', '.join(wrong)}")
    print(f"All {len(resolved)} NetDaemon packages and tools resolve to {expected}")


def main(argv: list[str]) -> None:
    if len(argv) == 3 and argv[1] == "source":
        check_source(Path(argv[2]))
    elif len(argv) == 4 and argv[1] == "generated":
        check_generated(Path(argv[2]), argv[3])
    else:
        print(__doc__, file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main(sys.argv)
