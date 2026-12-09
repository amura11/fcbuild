"""Write exports next to their destination first, then move them into place together.

A variant that fails halfway must not leave partial files in the output directory. Files are
staged in a hidden directory beside their destination (same filesystem, so os.replace is
atomic per file) and only moved once every export of the variant has succeeded.
"""

from __future__ import annotations

import os
from types import TracebackType


class StagedWrites:
    def __init__(self) -> None:
        self._staged: list[tuple[str, str]] = []  # (staged path, final path)
        self._staging_dirs: list[str] = []
        self._created_dirs: list[str] = []  # directories we created, parents first
        self._committed = False

    def stage_path(self, final_path: str) -> str:
        """Where to write `final_path` for now. The file name (and extension) is unchanged."""
        directory = os.path.dirname(final_path)
        staging_dir = os.path.join(directory, f".fcbuild-staging-{os.getpid()}")
        if staging_dir not in self._staging_dirs:
            self._make_dirs(staging_dir)
            self._staging_dirs.append(staging_dir)
        staged = os.path.join(staging_dir, os.path.basename(final_path))
        self._staged.append((staged, final_path))
        return staged

    def commit(self) -> None:
        for staged, final in self._staged:
            os.replace(staged, final)
        self._committed = True
        self._remove_staging_dirs()

    @property
    def created_dirs(self) -> list[str]:
        """The directories this object had to create, parents first."""
        return list(self._created_dirs)

    def release(self) -> list[tuple[str, str]]:
        """Leave the staged files where they are and hand back (staged, final) pairs.

        For a variant whose outputs come from two passes: only the orchestrator knows whether
        both passes succeeded, so it moves the files into place (or removes them) afterwards.
        """
        self._committed = True  # nothing for __exit__ to discard
        return list(self._staged)

    def discard(self) -> None:
        for staged, _ in self._staged:
            if os.path.exists(staged):
                os.remove(staged)
        self._remove_staging_dirs()
        for directory in reversed(self._created_dirs):  # leave no empty directories behind
            try:
                os.rmdir(directory)
            except OSError:
                pass

    def _make_dirs(self, directory: str) -> None:
        missing: list[str] = []
        current = directory
        while current and not os.path.isdir(current):
            missing.append(current)
            current = os.path.dirname(current)
        os.makedirs(directory, exist_ok=True)
        self._created_dirs.extend(reversed(missing))

    def _remove_staging_dirs(self) -> None:
        for directory in self._staging_dirs:
            try:
                os.rmdir(directory)
            except OSError:
                pass

    def __enter__(self) -> StagedWrites:  # noqa: PYI034 - typing.Self needs Python 3.11
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if not self._committed:
            self.discard()
