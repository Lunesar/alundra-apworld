# Each Alundra slot records its own seed: the multiworld seed plus the slot number.
# Runs without an Archipelago install.

from __future__ import annotations

import ast
import importlib.machinery
import json
import random
import sys
import tempfile
import types
import unittest
from dataclasses import fields, replace
from pathlib import Path

# Load the world as a package without running __init__.py, which imports Archipelago.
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

from alundra import logic
from alundra.data import CRESTS, GAME_DATA, ITEM_COUNT, ITEM_ID_BASE, REQUIRED_STARTING_ITEMS
from alundra.logic import LogicSettings, build_graph, build_item_pool
from alundra.placement import build_placement_document, write_placement
from alundra.slot import SLOT_SIZE, parse_slot_block, room_seed_matches
from alundra.title_detect import KEEP, MISMATCH, live_slot_action


class _Option:
    def __init__(self, value) -> None:
        self.value = value
        self.current_key = value

    def __bool__(self) -> bool:
        return bool(self.value)

    def __int__(self) -> int:
        return int(self.value)


class _Container:
    patch_file_ending = ".apalundra"

    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs

    def write(self) -> None:
        pass


class _World:
    """Stand-in world; the methods that derive and record the seed come from __init__.py."""

    game = "Alundra"

    def __init__(self, seed, player: int, *, crests: int = 7, tracker=None) -> None:
        self.multiworld = types.SimpleNamespace(
            seed=seed,
            get_player_name=lambda number: f"Player{number}",
            get_out_file_name_base=lambda number: f"AP_P{number}",
        )
        if tracker is not None:
            self.multiworld.re_gen_passthrough = {"Alundra": tracker}
        self.player = player
        self.player_name = f"Player{player}"
        self.random = random.Random(player)
        defaults = LogicSettings(crest_count=crests)
        options = {field.name: _Option(getattr(defaults, field.name)) for field in fields(defaults)}
        options.update(
            fixed_item_sources=_Option({}),
            item_sources_without_progression=_Option({}),
            shop_hints=_Option("next"),
            hint_lurvy_repair=_Option(True),
        )
        self.options = types.SimpleNamespace(**options)

    def _placements(self):
        return {
            source.id: (index % (ITEM_COUNT - 1)) + 1
            for index, source in enumerate(GAME_DATA.sources)
            if not source.shopsanity and not source.dreamsanity
        }

    def _precollected_names(self) -> list[str]:
        return list(REQUIRED_STARTING_ITEMS)

    def _speaker_hints(self) -> tuple:
        return ()


def _load_methods(filename: str, class_name: str, wanted: set[str], namespace: dict) -> dict:
    path = _world / filename
    tree = ast.parse(path.read_text(encoding="utf-8"))
    cls = next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == class_name
    )
    methods = [
        node for node in cls.body
        if isinstance(node, ast.FunctionDef) and node.name in wanted
    ]
    assert {node.name for node in methods} == wanted
    module = ast.Module(
        body=[
            ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0),
            *methods,
        ],
        type_ignores=[],
    )
    exec(compile(ast.fix_missing_locations(module), str(path), "exec"), namespace)
    return {name: namespace[name] for name in wanted}


_containers: list[dict] = []


class _RecordingContainer(_Container):
    def write(self) -> None:
        _containers.append(self.kwargs)


for _name, _method in _load_methods(
    "__init__.py",
    "AlundraWorld",
    {
        "_placement_seed",
        "_settings_from_options",
        "_tracker_slot_data",
        "generate_early",
        "generate_output",
        "fill_slot_data",
        "logic_graph",
        "_check_locations_enabled",
        "_check_fixed_location",
        "_check_non_progression_location",
    },
    {
        "Path": Path,
        "random": random,
        "tempfile": tempfile,
        "replace": replace,
        "GAME_DATA": GAME_DATA,
        "ITEM_ID_BASE": ITEM_ID_BASE,
        "LogicError": logic.LogicError,
        "LogicSettings": LogicSettings,
        "OptionError": ValueError,
        "CRESTS": CRESTS,
        "build_graph": build_graph,
        "build_item_pool": build_item_pool,
        "build_placement_document": build_placement_document,
        "choose_active_crests": logic.choose_active_crests,
        "choose_restock_locks": logic.choose_restock_locks,
        "encode_speaker_hints": lambda hints: list(hints),
        "fixed_location_map": logic.fixed_location_map,
        "settings_from_slot_data": logic.settings_from_slot_data,
        "write_placement": write_placement,
        "AlundraContainer": _RecordingContainer,
    },
).items():
    setattr(_World, _name, _method)


def _generated(seed, player: int, **kwargs) -> _World:
    world = _World(seed, player, **kwargs)
    world.generate_early()
    return world


def _document(world: _World) -> dict:
    _containers.clear()
    world.generate_output("unused")
    return json.loads(_containers[0]["placement"])


def _disc(seed: int, player: str):
    data = bytearray(SLOT_SIZE)
    data[0:4] = b"ALAP"
    data[4:6] = (1).to_bytes(2, "little")
    data[8:12] = seed.to_bytes(4, "little")
    data[0x0C:0x0C + 5] = b"1.4.8"
    data[0x1C:0x1C + 6] = b"0.3.10"
    encoded = player.encode()
    data[0x2C:0x2C + len(encoded)] = encoded
    block = parse_slot_block(bytes(data))
    assert block is not None
    return block


def _action(live, active) -> str:
    return live_slot_action(
        prologue_matches=True,
        live_usable=True,
        live_player=live.player,
        live_seed=live.seed,
        active_player=active.player,
        active_seed=active.seed,
        connected=True,
    )


class PerSlotSeedTests(unittest.TestCase):
    def test_two_slots_in_one_multiworld_get_different_seeds(self) -> None:
        first = _World(43325322927988431604, 4)
        second = _World(43325322927988431604, 5)
        self.assertNotEqual(first._placement_seed(), second._placement_seed())

    def test_seed_is_multiworld_seed_plus_slot_masked_to_32_bits(self) -> None:
        cases = [
            (0, 1, 1),
            (1000, 3, 1003),
            (0xFFFFFFFE, 1, 0xFFFFFFFF),
            (0xFFFFFFFF, 1, 0),
            (0xFFFFFFFE, 5, 3),
            (2**32 + 10, 4, 14),
            (43325322927988431604, 6, (43325322927988431604 + 6) & 0xFFFFFFFF),
        ]
        for seed, player, expected in cases:
            with self.subTest(seed=seed, player=player):
                actual = _World(seed, player)._placement_seed()
                self.assertEqual(actual, expected)
                self.assertEqual(actual, (seed + player) & 0xFFFFFFFF)

    def test_missing_seed_still_falls_back_to_zero(self) -> None:
        self.assertEqual(_World(None, 3)._placement_seed(), 0)
        missing_multiworld = types.SimpleNamespace(player=3)
        self.assertEqual(_World._placement_seed(missing_multiworld), 0)
        none_multiworld = types.SimpleNamespace(multiworld=None, player=3)
        self.assertEqual(_World._placement_seed(none_multiworld), 0)
        missing_seed = types.SimpleNamespace(multiworld=types.SimpleNamespace(), player=3)
        self.assertEqual(_World._placement_seed(missing_seed), 0)

    def test_graph_built_before_generation_uses_the_slot_seed(self) -> None:
        world = _World(0xFFFFFFFF, 2)
        seen = []
        original = world._settings_from_options

        def record(seed):
            seen.append(seed)
            return original(seed)

        world._settings_from_options = record
        self.assertIsNotNone(world.logic_graph)
        self.assertEqual(seen, [1])

    def test_placement_disc_and_slot_data_carry_the_same_seed(self) -> None:
        seed = 0xFFFFFFFE
        first = _generated(seed, 1)
        second = _generated(seed, 2)
        self.assertEqual(first._settings.seed, 0xFFFFFFFF)
        self.assertEqual(second._settings.seed, 0)
        discs = []
        for world in (first, second):
            document = _document(world)
            data = world.fill_slot_data()
            disc = _disc(document["seed"], document["player"])
            discs.append(disc)
            self.assertEqual(document["seed"], world._settings.seed)
            self.assertEqual(data["seed"], disc.seed)
            self.assertTrue(room_seed_matches(disc.seed, data))
            self.assertFalse(room_seed_matches(seed, data))
            self.assertEqual(_action(disc, disc), KEEP)
        self.assertFalse(room_seed_matches(discs[0].seed, second.fill_slot_data()))
        self.assertEqual(_action(discs[0], discs[1]), MISMATCH)
        self.assertEqual(_action(_disc(discs[0].seed, "OtherPlayer"), discs[0]), MISMATCH)

    def test_fallback_filler_follows_the_slot_seed(self) -> None:
        world = _generated(500, 3)
        settings = world._settings
        expected = build_item_pool(GAME_DATA, settings, random.Random("alundra filler mix 503"))
        self.assertEqual(build_item_pool(GAME_DATA, settings), expected)

    def test_tracker_regenerates_from_slot_data(self) -> None:
        world = _generated(12345, 4, crests=3)
        data = world.fill_slot_data()
        self.assertEqual(data["seed"], 12349)
        for seed in (12345, 999, None):
            with self.subTest(tracker_seed=seed):
                # Universal Tracker rebuilds the tracked world as player 1.
                tracker = _generated(seed, 1, tracker=data)
                self.assertEqual(list(tracker.logic_graph.active_crests), data["crests"])
                self.assertEqual(tracker.fill_slot_data()["crests"], data["crests"])
        # Rooms generated before per-slot seeds remain trackable.
        old = dict(data, seed=12345)
        tracker = _generated(12345, 1, tracker=old)
        self.assertEqual(list(tracker.logic_graph.active_crests), data["crests"])


class _StopLogin(Exception):
    pass


class ClientLoginSeedTests(unittest.TestCase):
    def test_login_disconnects_only_on_a_different_seed(self) -> None:
        tree = ast.parse((_world / "client.py").read_text(encoding="utf-8"))
        owner = next(
            node.name for node in tree.body
            if isinstance(node, ast.ClassDef)
            and any(
                isinstance(item, ast.FunctionDef) and item.name == "on_package"
                for item in node.body
            )
        )

        def run(rom_seed: int, slot_data: dict) -> list[str]:
            events: list[str] = []

            def stop(*args, **kwargs):
                name = kwargs.get("name", "")
                if name == "seed mismatch":
                    events.append("disconnect")
                    return None
                raise _StopLogin()

            class _Nothing:
                def cancel(self):
                    pass

            class _Reached(dict):
                def clear(self):
                    events.append("accepted")
                    raise _StopLogin()

            logger = types.SimpleNamespace(
                info=lambda *args, **kwargs: None,
                warning=lambda *args, **kwargs: None,
                debug=lambda *args, **kwargs: None,
            )
            method = _load_methods(
                "client.py",
                owner,
                {"on_package"},
                {
                    "room_seed_matches": room_seed_matches,
                    "logger": logger,
                    "async_start": stop,
                },
            )["on_package"]
            client = types.SimpleNamespace(
                _slot=_disc(rom_seed, "Player3"),
                _title_notice=_Nothing(),
                _reported=_Reached(),
            )

            class _Context:
                auth = "Player3"

                def disconnect(self):
                    return None

            ctx = _Context()
            ctx.slot_data = slot_data
            try:
                method(client, ctx, "Connected", {})
            except _StopLogin:
                pass
            return events

        world = _generated(100, 3)
        data = world.fill_slot_data()
        self.assertEqual(run(103, data), ["accepted"])
        self.assertEqual(run(100, data), ["disconnect"])


if __name__ == "__main__":
    unittest.main()
