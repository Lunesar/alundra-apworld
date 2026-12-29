# Filler and useful classification, the filler mix, and gilder in shops.
# Runs without an Archipelago install. Classification and the priced-shelf rule
# are checked through the pure helpers in data.py that the world calls.

from __future__ import annotations

import importlib.machinery
import random
import sys
import types
import unittest
from collections import Counter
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

from alundra.data import (
    DEFAULT_DISTRIBUTION,
    FILLER_ITEMS,
    GAME_DATA,
    GILDER_ITEMS,
    classification_name_for,
    exposed_item_records,
    priced_shelf_allows_item,
)
from alundra.placement import remote_shop_price_applies
from alundra.logic import (
    FILLER_MIX_WEIGHTS,
    LogicSettings,
    build_graph,
    build_item_pool,
    choose_restock_locks,
    filler_mix,
)

_FILLER = {"Herbs", "Strength Tonic", "Strength Elixyr", "Magic Elixyr", *GILDER_ITEMS}
def _full_variety(settings: LogicSettings, seed: int = 1) -> LogicSettings:
    locks = choose_restock_locks(GAME_DATA, settings, random.Random(seed))
    return replace(settings, restock_locks=tuple(sorted(locks.items())))


class FillerMixTests(unittest.TestCase):
    def test_filler_items_are_the_healing_filler_and_the_gilder(self) -> None:
        self.assertEqual(set(FILLER_ITEMS), _FILLER)
        self.assertNotIn("Wonder Essence", FILLER_ITEMS)
        self.assertEqual(GILDER_ITEMS, ("1 Gilder", "5 Gilder", "10 Gilder", "30 Gilder"))
        for name in FILLER_ITEMS:
            self.assertIn(name, GAME_DATA.item_by_name)
            self.assertIn(name, DEFAULT_DISTRIBUTION)
        self.assertEqual(FILLER_MIX_WEIGHTS, tuple(DEFAULT_DISTRIBUTION[n] for n in FILLER_ITEMS))

    def test_gilder_items_have_no_gold_value(self) -> None:
        # A shelf with a price refuses an item whose gold value is 0.
        for name in GILDER_ITEMS:
            self.assertEqual(GAME_DATA.item_by_name[name].gold_value, 0, name)

    def test_mix_draws_every_filler_item_and_repeats_for_a_seed(self) -> None:
        first = filler_mix(400, random.Random(5))
        self.assertEqual(first, filler_mix(400, random.Random(5)))
        self.assertEqual(set(first), _FILLER)
        self.assertEqual(filler_mix(0, random.Random(5)), [])

    def test_shopsanity_padding_is_a_mix_not_only_herbs(self) -> None:
        off = Counter(build_item_pool(GAME_DATA, _full_variety(LogicSettings())))
        on = Counter(build_item_pool(GAME_DATA, _full_variety(LogicSettings(shopsanity=True))))
        added = on - off
        self.assertEqual(sum(added.values()), 7)
        self.assertTrue(set(added) <= _FILLER, added)
        # Across seeds the seven extra copies are not always Herbs.
        seen: set[str] = set()
        for seed in range(30):
            base = LogicSettings(seed=seed)
            a = Counter(build_item_pool(GAME_DATA, _full_variety(base)))
            b = Counter(build_item_pool(GAME_DATA, _full_variety(replace(base, shopsanity=True))))
            seen |= set(b - a)
        self.assertGreater(len(seen), 1, seen)
        self.assertTrue(seen <= _FILLER, seen)

    def test_dreamsanity_padding_is_a_mix_not_only_herbs(self) -> None:
        off = Counter(build_item_pool(GAME_DATA, _full_variety(LogicSettings())))
        on = Counter(build_item_pool(GAME_DATA, _full_variety(LogicSettings(dreamsanity=True))))
        added = on - off
        self.assertEqual(sum(added.values()), 39)
        self.assertTrue(set(added) <= _FILLER, added)
        seen: set[str] = set()
        for seed in range(30):
            base = LogicSettings(seed=seed)
            a = Counter(build_item_pool(GAME_DATA, _full_variety(base)))
            b = Counter(build_item_pool(GAME_DATA, _full_variety(replace(base, dreamsanity=True))))
            seen |= set(b - a)
        self.assertGreater(len(seen), 1, seen)
        self.assertTrue(seen <= _FILLER, seen)

    def test_fewer_crests_pad_with_the_mix(self) -> None:
        seven = Counter(build_item_pool(
            GAME_DATA, LogicSettings(restocking_shop_items="randomized"),
        ))
        none = Counter(build_item_pool(
            GAME_DATA, LogicSettings(crest_count=0, restocking_shop_items="randomized"),
        ))
        added = none - seven
        self.assertEqual(sum(added.values()), 7)
        self.assertTrue(set(added) <= _FILLER, added)

    def test_same_settings_give_the_same_pool(self) -> None:
        settings = _full_variety(LogicSettings(shopsanity=True, seed=99))
        self.assertEqual(
            build_item_pool(GAME_DATA, settings),
            build_item_pool(GAME_DATA, settings),
        )
        rng_a = random.Random(3)
        rng_b = random.Random(3)
        self.assertEqual(
            build_item_pool(GAME_DATA, settings, rng_a),
            build_item_pool(GAME_DATA, settings, rng_b),
        )

    def test_locked_shelves_still_drop_one_herbs_each(self) -> None:
        shuffled = Counter(build_item_pool(
            GAME_DATA, LogicSettings(restocking_shop_items="randomized"),
        ))
        vanilla = Counter(build_item_pool(
            GAME_DATA, LogicSettings(restocking_shop_items="vanilla"),
        ))
        self.assertEqual(shuffled - vanilla, Counter({"Herbs": 8}))
        full = Counter(build_item_pool(GAME_DATA, _full_variety(LogicSettings())))
        self.assertEqual(shuffled - full, Counter({"Herbs": 5}))


_KEY_AND_UNIQUE = (
    "Small Key", "Elevator Key", "Sluice Key", "Key", "Curious Key",
    "Tree Gem", "Broken Armor", "Secret Pass",
    "Jess's Letter", "Zolists Stone", "Book of Runes", "Book of Elna",
)


class UniqueItemsAndFalconsTests(unittest.TestCase):
    def test_keys_and_unique_items_are_never_filler(self) -> None:
        for name in _KEY_AND_UNIQUE:
            self.assertIn(name, GAME_DATA.item_by_name, name)
            self.assertNotIn(name, FILLER_ITEMS, name)
        # Nothing outside the repeatable consumables and gilder is filler.
        self.assertEqual(set(FILLER_ITEMS), _FILLER)
        drawn = set(filler_mix(5000, random.Random(11)))
        self.assertEqual(drawn, _FILLER)
        self.assertTrue(drawn.isdisjoint(_KEY_AND_UNIQUE))

    def test_padding_never_adds_keys_or_unique_items(self) -> None:
        for seed in range(20):
            for shopsanity in (False, True):
                for dreamsanity in (False, True):
                    for crests in (0, 3, 7):
                        settings = LogicSettings(
                            seed=seed, shopsanity=shopsanity, dreamsanity=dreamsanity,
                            crest_count=crests,
                            active_crests=None if crests in (0, 7) else (
                                "Ruby Crest", "Sapphire Crest", "Topaz Crest",
                            ),
                            restocking_shop_items="randomized",
                        )
                        pool = Counter(build_item_pool(GAME_DATA, settings))
                        for name in _KEY_AND_UNIQUE:
                            self.assertLessEqual(
                                pool[name], 1, (seed, shopsanity, dreamsanity, crests, name),
                            )

    def test_gilded_falcon_count_stays_50(self) -> None:
        self.assertEqual(DEFAULT_DISTRIBUTION["Gilded Falcon"], 50)
        self.assertNotIn("Gilded Falcon", FILLER_ITEMS)
        for seed in range(10):
            for mode in ("vanilla", "full_variety", "randomized"):
                for shopsanity in (False, True):
                    for dreamsanity in (False, True):
                        for crests in (0, 4, 7):
                            settings = LogicSettings(
                                seed=seed, shopsanity=shopsanity, dreamsanity=dreamsanity,
                                crest_count=crests,
                                active_crests=None if crests in (0, 7) else (
                                    "Ruby Crest", "Agate Crest", "Emerald Crest", "Diamond Crest",
                                ),
                                restocking_shop_items=mode,
                            )
                            if mode == "full_variety":
                                settings = _full_variety(settings, seed)
                            pool = Counter(build_item_pool(GAME_DATA, settings))
                            self.assertEqual(
                                pool["Gilded Falcon"], 50,
                                (seed, mode, shopsanity, dreamsanity, crests),
                            )


class ClassificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.progression_by_mode = {}
        for progressive in (True, False):
            for split in (True, False):
                graph = build_graph(GAME_DATA, LogicSettings(
                    progressive_items=progressive, split_boots_effects=split,
                ))
                cls.progression_by_mode[(progressive, split)] = graph.progression_items

    def test_wonder_essence_is_useful_and_the_other_healing_items_are_filler(self) -> None:
        for progression in self.progression_by_mode.values():
            self.assertEqual(classification_name_for("Wonder Essence", progression), "useful")
            for name in ("Herbs", "Strength Tonic", "Strength Elixyr", "Magic Elixyr", *GILDER_ITEMS):
                self.assertEqual(classification_name_for(name, progression), "filler", name)

    def test_equipment_rings_and_keys_are_not_filler(self) -> None:
        for mode, progression in self.progression_by_mode.items():
            for item in exposed_item_records(GAME_DATA):
                got = classification_name_for(item.name, progression)
                if item.name in progression:
                    self.assertEqual(got, "progression", (mode, item.name))
                elif item.name in _FILLER or item.name == "Nothing":
                    self.assertEqual(got, "filler", (mode, item.name))
                else:
                    self.assertEqual(got, "useful", (mode, item.name))
        progressive = self.progression_by_mode[(True, True)]
        for name in (
            "Olga's Ring", "Nava's Charm", "Silver Armlet", "Recovery Ring",
            "Spirit Wand", "Sword upgrade", "Earth Magic upgrade", "Sluice Key",
            "Life Vessel", "Magic Seed", "Armor upgrade",
        ):
            self.assertEqual(classification_name_for(name, progressive), "useful", name)
        plain = self.progression_by_mode[(False, True)]
        for name in ("Sword", "Fiend Blade", "Holy Sword", "Legend Sword", "Steel Flail",
                     "Willow Bow", "Earth Scroll", "Wind Book"):
            self.assertEqual(classification_name_for(name, plain), "useful", name)

    def test_keys_and_unique_items_are_useful_or_progression_never_filler(self) -> None:
        for mode, progression in self.progression_by_mode.items():
            for name in _KEY_AND_UNIQUE:
                got = classification_name_for(name, progression)
                self.assertNotEqual(got, "filler", (mode, name))
                expected = "progression" if name in progression else "useful"
                self.assertEqual(got, expected, (mode, name))
            self.assertEqual(classification_name_for("Sluice Key", progression), "useful")
            self.assertEqual(classification_name_for("Elevator Key", progression), "useful")
            self.assertEqual(classification_name_for("Small Key", progression), "progression")

    def test_unique_key_items_with_megaliths_on_or_off(self) -> None:
        # Tree Gem, Broken Armor, Secret Pass, and Small Key open checks, so
        # they are progression. Sluice Key opens the megalith activation door
        # but is not in logic, even with megaliths off at the start. It is a
        # unique key, so it is useful and never filler.
        for meg in (True, False):
            for progressive in (True, False):
                for split in (True, False):
                    progression = build_graph(GAME_DATA, LogicSettings(
                        megaliths_enabled_on_start=meg,
                        progressive_items=progressive,
                        split_boots_effects=split,
                    )).progression_items
                    mode = (meg, progressive, split)
                    for name in ("Tree Gem", "Broken Armor", "Secret Pass", "Small Key"):
                        self.assertIn(name, progression, (mode, name))
                        self.assertEqual(
                            classification_name_for(name, progression), "progression", (mode, name),
                        )
                    self.assertNotIn("Sluice Key", progression, mode)
                    self.assertEqual(
                        classification_name_for("Sluice Key", progression), "useful", mode,
                    )
                    self.assertNotIn("Sluice Key", FILLER_ITEMS)

    def test_unknown_item_still_raises(self) -> None:
        with self.assertRaises(KeyError):
            classification_name_for("Not an item", frozenset())


class ShopRuleTests(unittest.TestCase):
    def test_no_gilder_item_is_allowed_on_a_shelf_that_charges_gilder(self) -> None:
        priced = [source for source in GAME_DATA.sources if source.has_price]
        # 11 shelves without Shopsanity, plus its 7 unique shelves.
        self.assertEqual(len(priced), 18)
        self.assertEqual(sum(1 for source in priced if source.shopsanity), 7)
        self.assertEqual(sum(1 for source in priced if source.forbid_precious), 8)
        for source in priced:
            for name in GILDER_ITEMS:
                self.assertFalse(
                    priced_shelf_allows_item(source, GAME_DATA.item_by_name[name]),
                    (source.pretty_name, name),
                )
            # Herbs is filler with a price, so the shelf still takes it.
            self.assertTrue(
                priced_shelf_allows_item(source, GAME_DATA.item_by_name["Herbs"]),
                source.pretty_name,
            )

    def test_shopsanity_shelves_match_the_one_time_priced_shelves(self) -> None:
        shopsanity = [source for source in GAME_DATA.sources if source.shopsanity]
        self.assertEqual(len(shopsanity), 7)
        one_time = [
            source for source in GAME_DATA.sources
            if source.has_price and not source.forbid_precious and not source.shopsanity
        ]
        self.assertEqual(len(one_time), 3)
        zero_gold = [
            name for name, item in GAME_DATA.item_by_name.items()
            if item.gold_value == 0 and name != "Nothing"
        ]
        for name in (*GILDER_ITEMS, "Gilded Falcon"):
            self.assertIn(name, zero_gold)
        self.assertTrue(any(name.endswith(" upgrade") for name in zero_gold), zero_gold)
        for source in (*shopsanity, *one_time):
            for name in zero_gold:
                self.assertFalse(
                    priced_shelf_allows_item(source, GAME_DATA.item_by_name[name]),
                    (source.pretty_name, name),
                )
            for name in ("Herbs", "Life Vessel", "Leather Armor"):
                self.assertTrue(
                    priced_shelf_allows_item(source, GAME_DATA.item_by_name[name]),
                    (source.pretty_name, name),
                )

    def test_shopsanity_shelves_still_take_remote_items(self) -> None:
        # Another slot's item is not checked by the priced-shelf rule. A one-time
        # shelf, including a Shopsanity shelf, can hold one and charges for it.
        for source in GAME_DATA.sources:
            if not source.shopsanity:
                continue
            self.assertTrue(source.has_price)
            self.assertFalse(source.forbid_precious)
            self.assertTrue(
                remote_shop_price_applies(
                    has_price=source.has_price, forbid_precious=source.forbid_precious,
                ),
                source.pretty_name,
            )

    def test_merrick_trades_may_still_hold_gilder(self) -> None:
        trades = [source for source in GAME_DATA.sources if source.has_merrick]
        self.assertEqual(len(trades), 8)
        for source in trades:
            self.assertFalse(source.has_price)
            for name in GILDER_ITEMS:
                self.assertTrue(
                    priced_shelf_allows_item(source, GAME_DATA.item_by_name[name]),
                    (source.pretty_name, name),
                )

    def test_sources_without_a_price_are_not_limited(self) -> None:
        nothing = GAME_DATA.item_by_name["Nothing"]
        for source in GAME_DATA.sources:
            if source.has_price:
                continue
            self.assertTrue(priced_shelf_allows_item(source, nothing), source.pretty_name)

    def test_world_item_rule_calls_the_priced_shelf_helper(self) -> None:
        # The world cannot be imported without Archipelago, so check that its
        # item rule uses the helper these tests cover.
        text = (_world / "__init__.py").read_text(encoding="utf-8")
        start = text.index("def _item_rule_for(")
        end = text.index("\n    def ", start + 1)
        body = text[start:end]
        self.assertIn("priced_shelf_allows_item(source, record)", body)
        create = text[text.index("def create_item("):]
        create = create[:create.index("\n    @property")]
        self.assertIn("classification_name_for(name, self._progression_names())", create)


if __name__ == "__main__":
    unittest.main()
