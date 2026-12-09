"""The schema URL that `init` writes is the one the schema declares and the docs site serves."""

import json
from pathlib import Path

from fcbuild.scaffold import SCHEMA_URL

ROOT = Path(__file__).resolve().parents[1]


def test_the_schema_id_is_the_url_init_writes() -> None:
    schema = json.loads((ROOT / "src" / "fcbuild" / "fcbuild.schema.json").read_text())
    assert schema["$id"] == SCHEMA_URL


def test_the_schema_url_names_the_config_format_version() -> None:
    schema = json.loads((ROOT / "src" / "fcbuild" / "fcbuild.schema.json").read_text())
    assert f"/schema/v{schema['properties']['version']['const']}/" in SCHEMA_URL


def test_the_docs_workflow_publishes_that_path() -> None:
    workflow = (ROOT / ".github" / "workflows" / "docs.yml").read_text()
    assert "site/schema/v1/" in workflow
