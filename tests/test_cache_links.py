"""The cache key follows links to other FCStd files (a shared parameters document)."""

from __future__ import annotations

import shutil
import textwrap
import zipfile
from pathlib import Path

import pytest

from fcbuild.cache import dependency_hashes, linked_documents, sha256_of, split_by_freshness
from fcbuild.config import load_config
from fcbuild.plan import make_plan

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    for name in ("parameters.FCStd", "linked_part.FCStd"):
        shutil.copy(FIXTURES / name, tmp_path / name)
    (tmp_path / "fcbuild.yaml").write_text(textwrap.dedent("""\
        version: 1
        builds:
          part:
            source: linked_part.FCStd
            outputs: {objects: [Box], formats: [step]}
        """))
    return tmp_path


def test_links_are_read_from_document_xml(project: Path) -> None:
    assert linked_documents(project / "linked_part.FCStd") == [project / "parameters.FCStd"]
    assert linked_documents(project / "parameters.FCStd") == []


def test_unreadable_files_have_no_links(tmp_path: Path) -> None:
    (tmp_path / "junk.FCStd").write_text("not a zip")
    assert linked_documents(tmp_path / "junk.FCStd") == []
    assert linked_documents(tmp_path / "absent.FCStd") == []


def test_dependency_hashes_are_transitive_and_cycle_safe(project: Path) -> None:
    source = project / "linked_part.FCStd"
    assert dependency_hashes(source, project) == {
        "parameters.FCStd": sha256_of(project / "parameters.FCStd")}
    # make the parameters file link back to the part: a cycle must not hang or list the source
    with zipfile.ZipFile(project / "parameters.FCStd") as archive:
        xml = archive.read("Document.xml").decode()
    xml = xml.replace("</Document>", '<XLink file="linked_part.FCStd"/></Document>')
    with zipfile.ZipFile(project / "parameters.FCStd", "w") as archive:
        archive.writestr("Document.xml", xml)
    assert set(dependency_hashes(source, project)) == {"parameters.FCStd"}


def test_missing_link_target_is_recorded(project: Path) -> None:
    (project / "parameters.FCStd").unlink()
    assert dependency_hashes(project / "linked_part.FCStd", project) == {"parameters.FCStd": "missing"}


def test_changing_a_linked_file_makes_the_job_stale(project: Path) -> None:
    from fcbuild.cache import job_key

    config = load_config(project / "fcbuild.yaml")
    jobs = list(make_plan(config).jobs)
    entry = {"cache_key": job_key(jobs[0], project, "1", "1.1"), "outputs": []}
    manifest = {"part": {"default": entry}}
    assert split_by_freshness(jobs, manifest, project, "1", "1.1") == (jobs, [])  # no outputs yet

    # an up-to-date job has its output on disk with the recorded hash
    output = jobs[0].exports[0].path
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("step")
    relative = output.relative_to(project).as_posix()
    entry["outputs"] = [{"path": relative, "sha256": sha256_of(output)}]
    assert split_by_freshness(jobs, manifest, project, "1", "1.1") == ([], jobs)

    with zipfile.ZipFile(project / "parameters.FCStd", "a") as archive:
        archive.writestr("touched.txt", "a parameter changed")
    assert split_by_freshness(jobs, manifest, project, "1", "1.1") == (jobs, [])
