# Universal Tracker support: rebuilding the seed's logic from slot data.
# Runs without an Archipelago install. The tracker hands the room's slot data
# back through re_gen_passthrough, and generate_early applies it with the pure
# helper in logic.py that these tests cover.

from __future__ import annotations

import importlib.machinery
import itertools
import sys
import types
import unittest
from dataclasses import replace
from pathlib import Path

# importlib.resources.files reads the package spec. The loader is not executed.
_world = Path(__file__).resolve().parents[1]
_loader = importlib.machinery.SourceFileLoader("alundra", str(_world / "__init__.py"))
_package = types.ModuleType("alundra")
_package.__path__ = [str(_world)]
_package.__package__ = "alundra"
_package.__loader__ = _loader
_package.__spec__ = importlib.machinery.ModuleSpec("alundra", _loader, is_package=True)
_package.__spec__.submodule_search_locations = [str(_world)]
sys.modules["alundra"] = _package

from alundra.data import CRESTS, GAME_DATA
from alundra.logic import (
    LogicError,
    LogicSettings,
    build_graph,
    resolve_active_crests,
    settings_from_slot_data,
)


def slot_data_for(settings: LogicSettings, **extra) -> dict:
    # The keys 0.3.3 writes that describe logic. Client-only keys are left out.
    data = {
        "seed": settings.seed,
        "crest_count": settings.crest_count,
        "crests": list(resolve_active_crests(settings)),
        "progressive_items": settings.progressive_items,
        "split_boots_effects": settings.split_boots_effects,
        "skip_last_dungeon": settings.skip_last_dungeon,
        "shopsanity": settings.shopsanity,
        "dreamsanity": settings.dreamsanity,
    }
    data.update(extra)
    return data


class CrestTests(unittest.TestCase):
    def test_every_crest_subset_is_restored(self) -> None:
        for count in range(len(CRESTS) + 1):
            for subset in itertools.combinations(CRESTS, count):
                seed = LogicSettings(crest_count=count, active_crests=tuple(subset) or (() if count == 0 else None))
                if count in (0, len(CRESTS)):
                    seed = LogicSettings(crest_count=count)
                # The tracker starts from default options and its own crest roll.
                tracker = LogicSettings(active_crests=tuple(reversed(CRESTS))[:3])
                restored = settings_from_slot_data(tracker, slot_data_for(seed))
                self.assertEqual(restored.crest_count, count, subset)
                self.assertEqual(resolve_active_crests(restored), tuple(subset), subset)
                self.assertEqual(
                    build_graph(GAME_DATA, restored).excluded_crests,
                    build_graph(GAME_DATA, seed).excluded_crests,
                    subset,
                )

    def test_crests_without_a_count_set_the_count(self) -> None:
        restored = settings_from_slot_data(
            LogicSettings(), {"crests": ["Diamond Crest", "Ruby Crest"]}
        )
        self.assertEqual(restored.crest_count, 2)
        self.assertEqual(resolve_active_crests(restored), ("Ruby Crest", "Diamond Crest"))

    def test_count_zero_or_seven_without_crests_needs_no_list(self) -> None:
        for count, expected in ((0, ()), (7, CRESTS)):
            restored = settings_from_slot_data(LogicSettings(crest_count=3), {"crest_count": count})
            self.assertEqual(resolve_active_crests(restored), expected)

    def test_bad_crest_data_is_rejected(self) -> None:
        bad = [
            {"crest_count": 3, "crests": ["Ruby Crest", "Topaz Crest"]},
            {"crest_count": 2, "crests": ["Ruby Crest", "Ruby Crest"]},
            {"crest_count": 1, "crests": ["Moon Crest"]},
            {"crest_count": 1, "crests": "Ruby Crest"},
            {"crest_count": 1, "crests": [3]},
            {"crest_count": 8, "crests": []},
            {"crest_count": True},
            {"crest_count": "3"},
        ]
        for data in bad:
            with self.subTest(data=data), self.assertRaises(LogicError):
                settings_from_slot_data(LogicSettings(), data)


class OptionTests(unittest.TestCase):
    def test_every_logic_option_is_overridden(self) -> None:
        keys = (
            "progressive_items", "split_boots_effects", "skip_last_dungeon",
            "shopsanity", "dreamsanity",
        )
        for values in itertools.product((False, True), repeat=len(keys)):
            seed = LogicSettings(**dict(zip(keys, values)))
            for start in (False, True):
                tracker = LogicSettings(**{key: start for key in keys})
                restored = settings_from_slot_data(tracker, slot_data_for(seed))
                for key in keys:
                    self.assertEqual(getattr(restored, key), getattr(seed, key), (key, values, start))
                self.assertEqual(
                    build_graph(GAME_DATA, restored).edges,
                    build_graph(GAME_DATA, seed).edges,
                )

    def test_missing_keys_keep_the_current_settings(self) -> None:
        tracker = LogicSettings(
            progressive_items=False,
            split_boots_effects=False,
            skip_last_dungeon=False,
            shopsanity=True,
            dreamsanity=True,
            crest_count=7,
        )
        self.assertEqual(settings_from_slot_data(tracker, {}), tracker)
        # Only the crests are recorded: the other options stay as they were.
        restored = settings_from_slot_data(tracker, {"crests": list(CRESTS)})
        self.assertEqual(replace(restored, active_crests=None), tracker)

    def test_older_slot_data_with_only_the_existing_keys(self) -> None:
        # 0.3.3 slot data as written before this change.
        old = {
            "seed": 1234,
            "crest_count": 4,
            "crests": ["Sapphire Crest", "Agate Crest", "Garnet Crest", "Diamond Crest"],
            "progressive_items": False,
            "split_boots_effects": False,
            "skip_last_dungeon": False,
            "item_id_base": 7770000,
            "shop_hints": "next",
            "shopsanity": True,
            "hint_lurvy_repair": True,
            "speaker_hints": [],
        }
        restored = settings_from_slot_data(LogicSettings(), old)
        self.assertEqual(restored.crest_count, 4)
        self.assertEqual(
            resolve_active_crests(restored),
            ("Sapphire Crest", "Agate Crest", "Garnet Crest", "Diamond Crest"),
        )
        self.assertFalse(restored.progressive_items)
        self.assertFalse(restored.split_boots_effects)
        self.assertFalse(restored.skip_last_dungeon)
        self.assertTrue(restored.shopsanity)
        self.assertFalse(restored.dreamsanity)

    def test_options_that_do_not_change_logic_are_left_alone(self) -> None:
        tracker = LogicSettings(restocking_shop_items="vanilla", megaliths_enabled_on_start=False)
        restored = settings_from_slot_data(
            tracker,
            {"restocking_shop_items": "randomized", "megaliths_enabled_on_start": True},
        )
        self.assertEqual(restored, tracker)

    def test_bad_boolean_is_rejected(self) -> None:
        for value in ("yes", 2, None, [True]):
            with self.subTest(value=value), self.assertRaises(LogicError):
                settings_from_slot_data(LogicSettings(), {"shopsanity": value})


class WorldWiringTests(unittest.TestCase):
    # The world cannot be imported without Archipelago, so check its source.
    text = (_world / "__init__.py").read_text(encoding="utf-8")

    def _method(self, name: str) -> str:
        start = self.text.index(f"def {name}(")
        end = self.text.index("\n    def ", start + 1)
        return self.text[start:end]

    def test_world_opts_in_to_yaml_less_tracking(self) -> None:
        self.assertIn("\n    ut_can_gen_without_yaml = True\n", self.text)

    def test_interpret_slot_data_is_a_staticmethod_returning_the_slot_data(self) -> None:
        start = self.text.index("def interpret_slot_data(")
        self.assertIn("@staticmethod", self.text[start - 40:start])
        body = self._method("interpret_slot_data")
        self.assertIn("return slot_data", body)

    def test_generate_early_applies_the_tracker_slot_data(self) -> None:
        body = self._method("generate_early")
        self.assertIn("self._tracker_slot_data()", body)
        self.assertIn("settings_from_slot_data(settings, slot_data)", body)
        self.assertIn("if settings.active_crests is None:", body)
        self.assertIn("choose_active_crests(self.random, settings.crest_count)", body)
        reader = self._method("_tracker_slot_data")
        self.assertIn('getattr(self.multiworld, "re_gen_passthrough", None)', reader)
        self.assertIn("passthrough.get(self.game)", reader)


if __name__ == "__main__":
    unittest.main()
