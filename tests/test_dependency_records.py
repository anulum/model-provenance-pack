# SPDX-License-Identifier: AGPL-3.0-or-later
# Commercial license available
# © Concepts 1996–2026 Miroslav Šotek. All rights reserved.
# © Code 2020–2026 Miroslav Šotek. All rights reserved.
# ORCID: 0009-0009-3560-0851
# Contact: www.anulum.li | protoscience@anulum.li
# MODEL-PROVENANCE-PACK — actual closed dependency provenance input tests

"""Read real package observations and refuse malformed or unbound declarations."""

import json
from pathlib import Path

import pytest

from mpp_validation.dependency_records import read_provenance
from mpp_validation.report import Refusal
from tests.native_process import run_isolated_program

REPOSITORY = Path(__file__).resolve().parents[1]


def test_actual_record_shapes_and_custom_source_bindings() -> None:
    """Read actual observations, retaining explicit custom licence source identities."""
    source, records = read_provenance(REPOSITORY)
    assert source["python_version"] == "3.13.18"
    assert {row["name"] for row in records} >= {"ruff", "uv", "mypy", "jsonschema"}
    custom = [row for row in records if row["license_expression"].startswith("LicenseRef-")]
    assert custom
    assert all(row["license_evidence"] or row.get("license_source") for row in custom)


@pytest.mark.parametrize("fault", ["shape", "duplicate", "canonical", "licence", "licence_source"])
def test_actual_record_refusals(tmp_path: Path, fault: str) -> None:
    """Refuse altered real observations without exposing declaration contents."""
    source = json.loads((REPOSITORY / "dependency-provenance.json").read_text())
    if fault == "shape":
        source["unknown"] = "CONFIDENTIAL_PAYLOAD"
        expected = "dependency.records"
    elif fault == "duplicate":
        source["packages"].append(source["packages"][0])
        expected = "dependency.names"
    elif fault == "canonical":
        source["packages"][0]["name"] = source["packages"][0]["name"].upper()
        expected = "dependency.names"
    elif fault == "licence":
        source["packages"][0]["license_expression"] = "MIT AND ???"
        expected = "dependency.licence"
    else:
        row = next(row for row in source["packages"] if row["name"] == "docutils")
        row["license_evidence"] = []
        expected = "dependency.licence_source"
    (tmp_path / "dependency-provenance.json").write_text(json.dumps(source))
    with pytest.raises(Refusal) as caught:
        read_provenance(tmp_path)
    assert caught.value.finding.code == expected
    assert "CONFIDENTIAL_PAYLOAD" not in caught.value.finding.message


@pytest.mark.parametrize("field", ["lock_sha256", "record_sha256", "commit", "git_blob_sha"])
def test_a_digest_that_ends_with_a_line_feed_is_refused(tmp_path: Path, field: str) -> None:
    """Read an actual record with a licence source, and refuse a line feed after a digest."""
    source = json.loads((REPOSITORY / "dependency-provenance.json").read_text())
    row = source["packages"][0]
    row["license_source"] = {
        "url": "https://example.org/LICENSE",
        "commit": "0" * 40,
        "git_blob_sha": "0" * 40,
        "sha256": "0" * 64,
        "detected_spdx": "MIT",
    }
    declaration = tmp_path / "dependency-provenance.json"
    declaration.write_text(json.dumps(source))
    read_provenance(tmp_path)
    holder = next(node for node in (source, row, row["license_source"]) if field in node)
    holder[field] += "\n"
    declaration.write_text(json.dumps(source))
    with pytest.raises(Refusal) as caught:
        read_provenance(tmp_path)
    assert caught.value.finding.code == "dependency.records"


def test_real_missing_provenance_libraries() -> None:
    """Invoke the public reader in an actual interpreter without site packages."""
    program = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from mpp_validation.dependency_records import read_provenance
from mpp_validation.report import Refusal
try:
    read_provenance(Path(sys.argv[2]))
except Refusal as error:
    print(error.finding.code)
    sys.exit(error.finding.exit_code)
"""
    result = run_isolated_program(program, str(REPOSITORY / "tools"), str(REPOSITORY))
    assert result.returncode == 3
    assert result.stdout.strip() == "dependency.tool"
    assert result.stderr == ""
