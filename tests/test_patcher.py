# Patcher output folder names and placement.json size limit.
# Runs without an Archipelago install.

from __future__ import annotations

import importlib.machinery
import struct
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path

# Load the world as a package without running __init__.py, which imports Archipelago.
_world = Path(__file__).resolve().parents[1]
_loader = importlib.machinery.SourceFileLoader("alundra", str(_world / "__init__.py"))
_package = types.ModuleType("alundra")
_package.__path__ = [str(_world)]
_package.__package__ = "alundra"
_package.__loader__ = _loader
_package.__spec__ = importlib.machinery.ModuleSpec("alundra", _loader, is_package=True)
_package.__spec__.submodule_search_locations = [str(_world)]
sys.modules["alundra"] = _package

from alundra import patcher


class OutputFolderNameTests(unittest.TestCase):
    def test_ordinary_names_are_kept(self) -> None:
        for name in ("Brave Crimson Owl Lantern P3", "caf\u00e9 O'Brien (1)", "a&b $c `d` ;e", "seed.v2"):
            with self.subTest(name=name):
                self.assertEqual(patcher._output_folder_name(Path(name + ".apalundra")), name)

    def test_dot_stems_become_alundra(self) -> None:
        # "...apalundra" has the stem "..", "..apalundra" has the stem ".".
        for name in ("...apalundra", "..apalundra", ".. .apalundra", "... .apalundra"):
            with self.subTest(name=name):
                self.assertEqual(patcher._output_folder_name(Path(name)), "Alundra")

    def test_invalid_filename_characters_are_removed(self) -> None:
        # "/" cannot be part of a file name on any system, so it is not in this name.
        patch = Path('a<b>c:d"ef\\\\g|h?i*j.apalundra')
        self.assertEqual(patcher._output_folder_name(patch), "abcdefghij")

    def test_control_characters_are_removed(self) -> None:
        patch = Path("a\x01b\x1fc\x7fd.apalundra")
        self.assertEqual(patcher._output_folder_name(patch), "abcd")

    def test_trailing_dots_and_spaces_are_trimmed(self) -> None:
        self.assertEqual(patcher._output_folder_name(Path("seed. .apalundra")), "seed")
        self.assertEqual(patcher._output_folder_name(Path("seed..apalundra")), "seed")

    def test_name_left_empty_becomes_alundra(self) -> None:
        self.assertEqual(patcher._output_folder_name(Path("<>|.apalundra")), "Alundra")

    def test_output_directory_stays_next_to_the_disc(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            discs = root / "discs"
            discs.mkdir()
            disc = discs / "Alundra.bin"
            disc.write_bytes(b"")
            work = root / "work"
            work.mkdir()
            directory = patcher._output_directory(disc, discs / "...apalundra", work)
            self.assertEqual(directory, discs / "Alundra")
            directory = patcher._output_directory(disc, discs / "seed$(x).apalundra", work)
            self.assertEqual(directory, discs / "seed$(x)")


def _write_patch(path: Path, placement: bytes) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("placement.json", placement)


def _set_declared_size(path: Path, size: int) -> None:
    """Change the uncompressed size recorded in the zip headers."""
    data = bytearray(path.read_bytes())
    local = data.find(b"PK\x03\x04")
    central = data.find(b"PK\x01\x02")
    struct.pack_into("<I", data, local + 22, size)
    struct.pack_into("<I", data, central + 24, size)
    path.write_bytes(bytes(data))


class PlacementSizeTests(unittest.TestCase):
    def test_normal_placement_is_read(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            patch = Path(temporary) / "seed.apalundra"
            _write_patch(patch, b'{"seed": 1}')
            self.assertEqual(patcher._read_placement(patch), b'{"seed": 1}')

    def test_missing_placement_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            patch = Path(temporary) / "seed.apalundra"
            with zipfile.ZipFile(patch, "w") as archive:
                archive.writestr("other.txt", b"")
            with self.assertRaisesRegex(patcher.PatchError, "no placement.json"):
                patcher._read_placement(patch)

    def test_oversized_placement_is_refused_before_reading(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            patch = Path(temporary) / "seed.apalundra"
            _write_patch(patch, b"x" * 1000)
            _set_declared_size(patch, patcher._MAX_PLACEMENT_SIZE + 1)
            with self.assertRaisesRegex(patcher.PatchError, "larger than the"):
                patcher._read_placement(patch)

    def test_declared_size_at_the_limit_passes_the_check(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            patch = Path(temporary) / "seed.apalundra"
            _write_patch(patch, b"x" * 1000)
            _set_declared_size(patch, patcher._MAX_PLACEMENT_SIZE)
            self.assertEqual(patcher._read_placement(patch), b"x" * 1000)


if __name__ == "__main__":
    unittest.main()
