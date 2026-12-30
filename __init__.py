"""Archipelago world for Alundra.

Generation writes a placement seed map as placement.json inside an .apalundra
player container. The Launcher's Alundra Patch button extracts that member and
runs the randomizer shipped in this world against a USA 1.1 disc. The BizHawk
client logs in to a room, reports chests whose event code is known, and grants
an item sent from another game.

Another slot's item may be placed on an Alundra check. The placement file
records that item as an object. A one-time shop shelf also records the gilder
it charges. This slot's own items stay in-game item ids. The file is always
the Multiworld format, recording this slot's player name, the apworld
version, and the seed. It also records the spoken speaker hints: one speaker,
the sentence, and the one check that sentence registers. Slot data carries
the speaker and that check, without the sentence. The client registers the
hint when the line's event bit is set.
"""

from __future__ import annotations

import logging
import random
import tempfile
import zipfile
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any, ClassVar

from BaseClasses import CollectionState, Item, ItemClassification, Region, Tutorial
from Options import OptionError
from worlds.AutoWorld import WebWorld, World
from worlds.Files import APPlayerContainer
from worlds.LauncherComponents import Component, SuffixIdentifier, Type, components

# Register AlundraClient with BizHawkClient.
from . import client
from .data import (
    GAME_DATA,
    CREST_NODES,
    CRESTS,
    DEFEAT_MELZAS,
    classification_name_for,
    disabled_option_name,
    priced_shelf_allows_item,
    GILDED_FALCON_ID,
    ITEM_ID_BASE,
    ITEM_NAME_GROUPS,
    ITEM_NAME_TO_ID,
    LOCATION_NAME_GROUPS,
    LOCATION_NAME_TO_ID,
    REQUIRED_STARTING_ITEMS,
    SPAWN_NODE,
    ItemSourceRecord,
    visited_item_name,
)
from .items import AlundraItem, AlundraLocation
from .hints import (
    HintLocation,
    SpeakerHint,
    encode_speaker_hints,
    offworld_hint_copies,
    roll_hints,
)
from .logic import (
    END_NODE,
    LogicError,
    LogicGraph,
    LogicSettings,
    build_graph,
    choose_active_crests,
    build_item_pool,
    choose_restock_locks,
    filler_mix,
    fixed_location_map,
    settings_from_slot_data,
    items_replaced_by_upgrades,
)
from .options import AlundraOptions, option_groups
from .patcher import launch_patch
from .placement import (
    OutsidePlacement,
    forbid_progression,
    allows_outside_item,
    remote_shop_price_applies,
    remote_shop_price_for,
    build_placement_document,
    hint_search_placements,
    recorded_starting_inventory,
    write_placement,
)

logger = logging.getLogger("Archipelago")

components.append(Component(
    "Alundra Patch",
    func=launch_patch,
    component_type=Type.TOOL,
    file_identifier=SuffixIdentifier(".apalundra"),
    description="Patch a USA 1.1 disc from a downloaded .apalundra file.",
))


_CLASSIFICATIONS = {
    "progression": ItemClassification.progression,
    "useful": ItemClassification.useful,
    "filler": ItemClassification.filler,
}


class AlundraContainer(APPlayerContainer):
    """One slot's download. The room page serves this zip as the patch file.

    archipelago.json comes from APPlayerContainer. placement.json is the
    document --placement-in reads. The manifest's player is the slot number.
    The document's player is the login name. Archipelago does not apply the
    patch. alundra-randomizer does, from that JSON member.
    """

    game: ClassVar[str] = "Alundra"
    patch_file_ending = ".apalundra"

    def __init__(self, path: str | None = None, player: int | None = None,
                 player_name: str = "", server: str = "", placement: bytes = b"") -> None:
        super().__init__(path, player, player_name, server)
        self.placement = placement

    def write_contents(self, opened_zipfile: zipfile.ZipFile) -> None:
        super().write_contents(opened_zipfile)
        opened_zipfile.writestr("placement.json", self.placement)


class AlundraWebWorld(WebWorld):
    theme = "grass"
    rich_text_options_doc = True
    option_groups = option_groups
    tutorials = [Tutorial(
        "Setup Guide",
        "Generate a placement file, patch a USA 1.1 disc, and connect the BizHawk client.",
        "English",
        "setup_en.md",
        "setup/en",
        ["Alundra randomizer"],
    )]
    options_presets = {
        "Default": {
            "progressive_items": True,
            "split_boots_effects": True,
            "skip_last_dungeon": True,
            "crest_count": 7,
            "original_game_balance": True,
            "megaliths_enabled_on_start": True,
            "king_snow_death_count": 0,
            "casino_win_count_for_last_reward": 1,
            "starting_health": 10,
            "starting_mana": 0,
            "starting_gold": 0,
            "allow_spoiler_log": True,
            "restocking_shop_items": "full_variety",
            "shopsanity": False,
            "dreamsanity": False,
            "meia_puzzles_presolved": False,
            "shop_hints": "next",
            "hint_lurvy_repair": True,
            "start_inventory": {
                "Dagger": 1,
                "Cloth Armor": 1,
                "Short Boots": 1,
            },
        }
    }


class AlundraWorld(World):
    """Placement file for the Alundra randomizer. A check can hold another slot's item."""

    game = "Alundra"
    web = AlundraWebWorld()
    options_dataclass = AlundraOptions
    options: AlundraOptions

    item_name_to_id = ITEM_NAME_TO_ID
    location_name_to_id = LOCATION_NAME_TO_ID
    item_name_groups = ITEM_NAME_GROUPS
    location_name_groups = LOCATION_NAME_GROUPS
    hint_blacklist = frozenset(
        {source.pretty_name for source in GAME_DATA.vanilla_checks} | {"Key", "Elevator Key"}
    )

    origin_region_name = SPAWN_NODE
    topology_present = True

    # Universal Tracker can rebuild this world from slot data alone, so a player
    # does not have to put their YAML in the tracker's Players folder.
    ut_can_gen_without_yaml = True

    @staticmethod
    def interpret_slot_data(slot_data: dict[str, Any]) -> dict[str, Any]:
        # Returning the slot data makes the tracker regenerate once more, with
        # multiworld.re_gen_passthrough["Alundra"] set to it. generate_early reads it.
        return slot_data

    _settings: LogicSettings
    _graph: LogicGraph
    _pool: list[str]
    _fixed: dict[str, str]

    def _tracker_slot_data(self) -> dict[str, Any] | None:
        # Set only while Universal Tracker regenerates this world. A normal
        # generation has no passthrough and keeps the options and the crest roll.
        passthrough = getattr(self.multiworld, "re_gen_passthrough", None)
        if not isinstance(passthrough, dict):
            return None
        slot_data = passthrough.get(self.game)
        return slot_data if isinstance(slot_data, dict) else None

    def generate_early(self) -> None:
        settings = self._settings_from_options(self._placement_seed())
        slot_data = self._tracker_slot_data()
        if slot_data is not None:
            # The tracker's own roll would pick a different crest subset than the
            # seed. Use the crests and logic options the room recorded instead.
            try:
                settings = settings_from_slot_data(settings, slot_data)
            except LogicError as error:
                raise OptionError(str(error)) from error
        # After the slot data, so a tracker rebuild checks the options the seed used.
        self._check_locations_enabled(settings)
        if settings.active_crests is None:
            settings = replace(settings, active_crests=choose_active_crests(self.random, settings.crest_count))
        try:
            # One roll. The pool drops one Herbs per locked shelf, and create_items
            # locks those same shelves.
            locks = choose_restock_locks(GAME_DATA, settings, self.random)
            self._settings = replace(settings, restock_locks=tuple(sorted(locks.items())))
            self._graph = build_graph(GAME_DATA, self._settings)
            # Its own stream, so the filler mix does not shift later rolls.
            self._filler_rng = random.Random(self.random.getrandbits(64))
            self._pool = build_item_pool(GAME_DATA, self._settings, self._filler_rng)
            self._fixed = fixed_location_map(self._settings)
        except LogicError as error:
            raise OptionError(str(error)) from error

    def create_regions(self) -> None:
        regions = self._create_node_regions()
        self._add_source_locations(regions)
        excluded_nodes = {CREST_NODES[name] for name in self.logic_graph.excluded_crests}
        self._add_visit_events(regions, excluded_nodes)
        self._connect_edges(regions, excluded_nodes)

    def _create_node_regions(self) -> dict[str, Region]:
        regions = {
            node_id: Region(node_id, self.player, self.multiworld)
            for node_id in GAME_DATA.nodes
        }
        self.multiworld.regions.extend(regions.values())
        return regions

    def _add_source_locations(self, regions: dict[str, Region]) -> None:
        shopsanity = self._settings.shopsanity
        dreamsanity = self._settings.dreamsanity
        for source in (*GAME_DATA.sources, *GAME_DATA.vanilla_checks):
            if source.shopsanity and not shopsanity:
                continue
            if source.dreamsanity and not dreamsanity:
                continue
            region = regions[source.node_id]
            location = AlundraLocation(self.player, source.pretty_name, source.id, region)
            location.source_id = source.id
            region.locations.append(location)

    def _add_visit_events(self, regions: dict[str, Region], excluded_nodes: set[str]) -> None:
        # Pre-placed crests are already on their pedestals. Nothing checks those nodes,
        # and the item that would open them is not in the pool.
        for node_id, region in regions.items():
            if node_id in excluded_nodes:
                continue
            region.add_event(
                visited_item_name(node_id),
                visited_item_name(node_id),
                location_type=AlundraLocation,
                item_type=AlundraItem,
                show_in_spoiler=False,
            )

        regions[END_NODE].add_event(
            DEFEAT_MELZAS,
            DEFEAT_MELZAS,
            location_type=AlundraLocation,
            item_type=AlundraItem,
        )

    def _connect_edges(self, regions: dict[str, Region], excluded_nodes: set[str]) -> None:
        used_names: set[str] = set()
        # Two JSON paths with the same ends are alternatives, such as Bomb or Fire Wand.
        # Each one stays its own entrance so either requirement is enough.
        for edge in self.logic_graph.edges:
            if edge.origin in excluded_nodes or edge.destination in excluded_nodes:
                continue
            name = self._entrance_name(edge.origin, edge.destination, used_names)
            regions[edge.origin].connect(regions[edge.destination], name, self._access_rule(edge))

    def _entrance_name(self, origin: str, destination: str, used_names: set[str]) -> str:
        base = f"{origin} -> {destination}"
        name = base
        suffix = 2
        while name in used_names:
            name = f"{base} #{suffix}"
            suffix += 1
        used_names.add(name)
        return name

    def create_items(self) -> None:
        owned = self._precollected_counts()
        for name in REQUIRED_STARTING_ITEMS:
            if owned[name] == 0:
                self.multiworld.push_precollected(self.create_item(name))
                owned[name] = 1
        self._warn_progressive_start(owned)

        for pretty_name, item_name in self._fixed.items():
            location = self.multiworld.get_location(pretty_name, self.player)
            location.place_locked_item(self.create_item(item_name))

        dreamsanity = self._settings.dreamsanity
        for source in GAME_DATA.vanilla_checks:
            if source.dreamsanity and not dreamsanity:
                continue
            if source.vanilla_item is None:
                raise RuntimeError(
                    f"Vanilla check '{source.pretty_name}' has no vanilla item to lock."
                )
            location = self.multiworld.get_location(source.pretty_name, self.player)
            location.place_locked_item(self.create_item(source.vanilla_item))

        # The same shelves the pool closed. A full-variety roll is already stored.
        locks = self._settings.restock_locks or ()
        for pretty_name, item_name in locks:
            location = self.multiworld.get_location(pretty_name, self.player)
            location.place_locked_item(self.create_item(item_name))

        self.multiworld.itempool += [self.create_item(name) for name in self._pool]

    def set_rules(self) -> None:
        self.multiworld.completion_condition[self.player] = (
            lambda state: state.has(DEFEAT_MELZAS, self.player)
        )
        vanilla_ids = {source.id for source in GAME_DATA.vanilla_checks}
        for location in self.multiworld.get_locations(self.player):
            if location.address is None:
                continue
            if location.address in vanilla_ids:
                continue
            source = GAME_DATA.source_by_id[location.address]
            location.item_rule = self._item_rule_for(source)

    def get_filler_item_name(self) -> str:
        # Replaces an item Archipelago removes from the pool, such as one taken
        # by start_inventory_from_pool. Draws from the same filler mix as the pool.
        rng = getattr(self, "_filler_rng", None)
        if rng is None:
            rng = self._filler_rng = random.Random(self.random.getrandbits(64))
        return filler_mix(1, rng)[0]

    def _unreported_locations(self) -> list:
        found = []
        for location in self.multiworld.get_locations(self.player):
            source_id = getattr(location, "source_id", None)
            if source_id is None:
                continue
            if GAME_DATA.source_by_id[source_id].forbid_precious:
                found.append(location)
        return found

    def pre_fill(self) -> None:
        # Same item rules as every other source. These are filled first so they
        # can stay out of the world's location list. A shelf locked to its retail
        # item is already filled, so the fill leaves it alone.
        locations = [
            location for location in self._unreported_locations()
            if location.item is None
        ]
        if not locations:
            return
        from Fill import fill_restrictive
        fill_restrictive(
            self.multiworld,
            self.multiworld.state,
            locations,
            self.multiworld.itempool,
            name="Alundra unreported",
        )

    def pre_output(self) -> None:
        # The fill has already placed an item. These sources cannot be reported,
        # so they are not part of the room's check list.
        for location in self.multiworld.get_locations(self.player):
            source_id = getattr(location, "source_id", None)
            if source_id is None:
                continue
            if GAME_DATA.source_by_id[source_id].forbid_precious:
                location.address = None
        # fill_slot_data and generate_output run together after this returns.
        # The roll has to happen once, here, or the two calls draw different lines.
        self._speaker_hints()

    def _accessibility_spheres(self) -> dict[int, int]:
        """1-based sphere of each of this slot's sendable checks.

        This is the sweep the room's sphere tracker stores. Events, including
        the visit items on each node, are collected before the checks that
        open in the same step. An empty yield is the gap before unreachable
        checks, and those checks take the next number.
        """
        spheres: dict[int, int] = {}
        number = 0
        for sphere in self.multiworld.get_sendable_spheres():
            if not sphere:
                continue
            number += 1
            for location in sphere:
                if location.player != self.player:
                    continue
                source_id = getattr(location, "source_id", None)
                if source_id is None:
                    continue
                spheres[source_id] = number
        return spheres

    def _placements(self) -> dict[int, int | OutsidePlacement]:
        # pre_output has already cleared the shelves that are not checks, so
        # this sweep matches the sphere list written for the room.
        spheres = self._accessibility_spheres()
        placements: dict[int, int | OutsidePlacement] = {}
        vanilla_ids = {source.id for source in GAME_DATA.vanilla_checks}
        for location in self.multiworld.get_locations(self.player):
            source_id = getattr(location, "source_id", None)
            if source_id is None or source_id in vanilla_ids:
                continue
            item = location.item
            if item is None:
                raise RuntimeError(f"Alundra location '{location.name}' has no item.")
            native_id = self._native_item_id(item)
            if native_id is not None:
                placements[source_id] = native_id
                continue
            if item.player == self.player:
                raise RuntimeError(
                    f"Alundra location '{location.name}' holds {item.name}, which is not an Alundra item."
                )
            source = GAME_DATA.source_by_id[source_id]
            if source.forbid_precious:
                raise RuntimeError(
                    f"Alundra location '{location.name}' holds {item.name} for player {item.player}. "
                    "A check that refuses a precious item also refuses a remote item."
                )
            placements[source_id] = self._outside_placement(item, source, spheres.get(source_id))
        return placements

    def _roll_speaker_hints(self) -> tuple[SpeakerHint, ...]:
        placements = self._placements()
        inventory = recorded_starting_inventory(self._precollected_names())
        local_names, remote_progression = hint_search_placements(placements)
        try:
            return roll_hints(
                self.logic_graph,
                GAME_DATA,
                self.random,
                local_names,
                starting_inventory=inventory,
                remote_progression=remote_progression,
                offworld=self._offworld_hint_copies(),
                incoming=self._incoming_item_counts(),
                progressive_items=self._settings.progressive_items,
                split_boots_effects=self._settings.split_boots_effects,
                shopsanity=self._settings.shopsanity,
                dreamsanity=self._settings.dreamsanity,
            )
        except LogicError as error:
            raise RuntimeError(str(error)) from error

    def _speaker_hints(self) -> tuple[SpeakerHint, ...]:
        # An empty tuple is a finished roll: nobody had a line. None is unset.
        cached = getattr(self, "_speaker_hint_cache", None)
        if cached is not None:
            return cached
        rows = self._roll_speaker_hints()
        self._speaker_hint_cache = rows
        return rows

    def generate_output(self, output_directory: str) -> None:
        placements = self._placements()
        hint_rows = self._speaker_hints()

        # Multiworld format
        document = build_placement_document(
            self._settings,
            placements,
            self._precollected_names(),
            player=self.multiworld.get_player_name(self.player),
            hints=hint_rows,
        )
        # Manifest "player" is this slot's number. The document's "player" is the login name.
        with tempfile.TemporaryDirectory() as directory:
            placement_path = Path(directory) / "placement.json"
            write_placement(placement_path, document)
            placement = placement_path.read_bytes()
        base = self.multiworld.get_out_file_name_base(self.player)
        AlundraContainer(
            path=str(Path(output_directory) / f"{base}{AlundraContainer.patch_file_ending}"),
            player=self.player,
            player_name=self.player_name,
            server="",
            placement=placement,
        ).write()

    def fill_slot_data(self) -> dict[str, Any]:
        graph = self.logic_graph
        return {
            "seed": self._settings.seed,
            "crest_count": self._settings.crest_count,
            "crests": list(graph.active_crests),
            "progressive_items": self._settings.progressive_items,
            "split_boots_effects": self._settings.split_boots_effects,
            "skip_last_dungeon": self._settings.skip_last_dungeon,
            "item_id_base": ITEM_ID_BASE,
            "shop_hints": self.options.shop_hints.current_key,
            "shopsanity": bool(self.options.shopsanity.value),
            "dreamsanity": bool(self.options.dreamsanity.value),
            "hint_lurvy_repair": bool(self.options.hint_lurvy_repair.value),
            "speaker_hints": encode_speaker_hints(self._speaker_hints()),
        }

    def write_spoiler(self, spoiler_handle) -> None:
        graph = self.logic_graph
        spoiler_handle.write(f"\nRequired crests ({len(graph.active_crests)}):\n")
        for name in graph.active_crests:
            spoiler_handle.write(f"  {name}\n")
        spoiler_handle.write("Pre-placed crests:\n")
        if graph.excluded_crests:
            for name in graph.excluded_crests:
                spoiler_handle.write(f"  {name}\n")
        else:
            spoiler_handle.write("  (none)\n")

    def extend_hint_information(self, hint_data: dict[int, dict[int, str]]) -> None:
        hint_data[self.player] = {
            source.id: source.region_name
            for source in (*GAME_DATA.sources, *GAME_DATA.vanilla_checks)
        }

    def create_item(self, name: str) -> AlundraItem:
        try:
            record = GAME_DATA.item_by_name[name]
        except KeyError as error:
            raise KeyError(f"Alundra has no item named {name}.") from error
        return AlundraItem(
            name,
            _CLASSIFICATIONS[classification_name_for(name, self._progression_names())],
            record.ap_id,
            self.player,
            record.in_game_id,
        )

    @property
    def logic_graph(self) -> LogicGraph:
        graph = getattr(self, "_graph", None)
        if graph is not None:
            return graph
        settings = getattr(self, "_settings", None)
        if settings is None:
            settings = self._settings_from_options(self._placement_seed())
            # create_item can run before generate_early has chosen the crest subset.
            # Classification does not depend on which crests are active, and generate_early
            # replaces this graph once the slot's random choice exists.
            if settings.active_crests is None and settings.crest_count not in (0, len(CRESTS)):
                settings = replace(settings, crest_count=len(CRESTS))
        self._graph = build_graph(GAME_DATA, settings)
        return self._graph

    def _progression_names(self) -> frozenset[str]:
        # Item classification follows the rewritten logic. The crest subset does not change
        # which names appear on edges, so a seed of 0 matches a later generate_early graph.
        graph = getattr(self, "_graph", None)
        if graph is not None:
            return graph.progression_items
        if getattr(self, "options", None) is None:
            return build_graph(GAME_DATA, LogicSettings(seed=0)).progression_items
        return self.logic_graph.progression_items

    def _placement_seed(self) -> int:
        multiworld = getattr(self, "multiworld", None)
        seed = getattr(multiworld, "seed", None) if multiworld is not None else None
        if seed is None:
            return 0
        # Give each slot its own hash words and output filenames, following FF4FE's
        # seed + slot convention. The value is easy to derive from the spoiler seed.
        return (int(seed) + self.player) & 0xFFFFFFFF

    def _check_fixed_location(self, pretty: str, item_name: Any) -> None:
        if pretty not in GAME_DATA.source_by_pretty_name:
            raise OptionError(f"Fixed location '{pretty}' is not an Alundra location.")
        if not isinstance(item_name, str) or item_name not in GAME_DATA.item_by_name:
            raise OptionError(f"Fixed location '{pretty}' must name an Alundra item.")

    def _check_non_progression_location(self, pretty: str) -> None:
        if pretty not in GAME_DATA.source_by_pretty_name:
            raise OptionError(f"Non-progression location '{pretty}' is not an Alundra location.")

    def _check_locations_enabled(self, settings: LogicSettings) -> None:
        for pretty, _item_name in settings.fixed_item_sources:
            self._check_location_enabled("Fixed location", pretty, settings)
        for pretty in settings.non_progression_locations:
            self._check_location_enabled("Non-progression location", pretty, settings)

    def _check_location_enabled(self, kind: str, pretty: str, settings: LogicSettings) -> None:
        source = GAME_DATA.source_by_pretty_name.get(pretty)
        if source is None:
            return
        option = disabled_option_name(source, settings.shopsanity, settings.dreamsanity)
        if option is not None:
            raise OptionError(f"{kind} '{pretty}' needs {option}, which is off.")

    def _settings_from_options(self, seed: int) -> LogicSettings:
        options = self.options
        fixed: list[tuple[str, str]] = []
        for pretty, item_name in options.fixed_item_sources.value.items():
            self._check_fixed_location(pretty, item_name)
            fixed.append((str(pretty), item_name))

        non_progression: list[str] = []
        for pretty in options.item_sources_without_progression.value:
            self._check_non_progression_location(pretty)
            non_progression.append(str(pretty))

        try:
            return LogicSettings(
                seed=seed & 0xFFFFFFFF,
                progressive_items=bool(options.progressive_items),
                split_boots_effects=bool(options.split_boots_effects),
                skip_last_dungeon=bool(options.skip_last_dungeon),
                crest_count=int(options.crest_count),
                original_game_balance=bool(options.original_game_balance),
                megaliths_enabled_on_start=bool(options.megaliths_enabled_on_start),
                king_snow_death_count=int(options.king_snow_death_count),
                casino_win_count_for_last_reward=int(options.casino_win_count_for_last_reward),
                starting_health=int(options.starting_health),
                starting_mana=int(options.starting_mana),
                starting_gold=int(options.starting_gold),
                allow_spoiler_log=bool(options.allow_spoiler_log),
                gameplay_shoulder_equipment=bool(options.gameplay_shoulder_equipment),
                restocking_shop_items=options.restocking_shop_items.current_key,
                shopsanity=bool(options.shopsanity.value),
                dreamsanity=bool(options.dreamsanity.value),
                meia_puzzles_presolved=bool(options.meia_puzzles_presolved.value),
                fixed_item_sources=tuple(fixed),
                non_progression_locations=tuple(sorted(non_progression)),
            )
        except LogicError as error:
            raise OptionError(str(error)) from error

    def _access_rule(self, edge):
        player = self.player
        items = dict(edge.requirement.items)
        nodes = tuple(visited_item_name(node_id) for node_id in edge.requirement.nodes)

        def rule(state: CollectionState) -> bool:
            if items and not state.has_all_counts(items, player):
                return False
            return all(state.has(name, player) for name in nodes)

        return rule

    def _item_rule_for(self, source: ItemSourceRecord):
        player = self.player
        progression = self.logic_graph.progression_items
        block_progression = source.pretty_name in self._settings.non_progression_locations
        forbid_precious = source.forbid_precious
        shop = source.has_price
        merrick = source.has_merrick

        def rule(item: Item) -> bool:
            # Events use a null code. Real items, including another slot's, have one.
            code = item.code
            if isinstance(code, bool) or not isinstance(code, int) or code <= 0:
                return False
            if item.player != player:
                return allows_outside_item(
                    block_progression=block_progression,
                    progression=bool(ItemClassification.progression & item.classification),
                    forbid_precious=forbid_precious,
                )
            if not isinstance(item, AlundraItem) or item.in_game_id is None:
                return False
            record = GAME_DATA.item_by_id.get(item.in_game_id)
            if record is None or record.name != item.name:
                return False
            if forbid_precious and record.precious:
                return False
            if not priced_shelf_allows_item(source, record):
                return False
            if merrick and record.in_game_id == GILDED_FALCON_ID:
                return False
            if forbid_progression(
                forbid_precious=forbid_precious,
                name=record.name,
                progression=progression,
            ):
                return False
            if block_progression and record.name in progression:
                return False
            return True

        return rule

    def _native_item_id(self, item: Item) -> int | None:
        # Another Alundra slot's item has an in-game id too. It belongs to that slot.
        if item.player != self.player or not isinstance(item, AlundraItem) or item.in_game_id is None:
            return None
        record = GAME_DATA.item_by_id.get(item.in_game_id)
        if record is None or record.name != item.name:
            return None
        return item.in_game_id

    def _outside_placement(
        self, item: Item, source: ItemSourceRecord, sphere: int | None,
    ) -> OutsidePlacement:
        code = item.code
        if isinstance(code, bool) or not isinstance(code, int) or code <= 0:
            raise RuntimeError(
                f"Item {item.name} for player {item.player} has no Archipelago item id."
            )
        flags = int(item.classification)
        price = None
        if remote_shop_price_applies(
            has_price=source.has_price, forbid_precious=source.forbid_precious,
        ):
            if sphere is None:
                raise RuntimeError(
                    f"Alundra location '{source.pretty_name}' has no accessibility sphere."
                )
            price = remote_shop_price_for(flags, sphere)
        return OutsidePlacement(
            player=self.multiworld.get_player_name(item.player),
            item=item.name,
            flags=flags,
            price=price,
        )

    def _items_held_by_other_worlds(self) -> list[tuple[str, object, int]]:
        # This slot's items that the fill placed in someone else's locations.
        held: list[tuple[str, object, int]] = []
        for location in self.multiworld.get_locations():
            if location.player == self.player:
                continue
            item = location.item
            if item is None or item.player != self.player or not isinstance(item, AlundraItem):
                continue
            held.append((item.name, location.address, location.player))
        return held

    def _offworld_hint_copies(self) -> dict[str, tuple[HintLocation, ...]]:
        # A location with no id, such as an event, cannot be registered, so it
        # is not a copy the line can name. The walk still receives that copy.
        copies = [
            (name, address, player)
            for name, address, player in self._items_held_by_other_worlds()
            if address is not None
        ]
        return offworld_hint_copies(copies)

    def _incoming_item_counts(self) -> dict[str, int]:
        # One count per copy other worlds will send, including a location the
        # line cannot name. The walk holds these unless a line is testing that item.
        counts: Counter[str] = Counter()
        for name, _address, _player in self._items_held_by_other_worlds():
            counts[name] += 1
        return dict(counts)

    def _precollected_counts(self) -> Counter[str]:
        counts: Counter[str] = Counter()
        for item in self.multiworld.precollected_items[self.player]:
            if isinstance(item, AlundraItem) and item.in_game_id is not None:
                counts[item.name] += 1
        repeated = sorted(name for name, count in counts.items() if count > 1)
        if repeated:
            raise OptionError(
                "Starting inventory can grant each Alundra item only once "
                f"(the new-game patch sets one bit per item). Repeated: {', '.join(repeated)}."
            )
        return counts

    def _precollected_names(self) -> list[str]:
        counts = self._precollected_counts()
        return [name for name in counts if counts[name]]

    def _warn_progressive_start(self, owned: Counter[str]) -> None:
        if not self._settings.progressive_items:
            return
        replaced = items_replaced_by_upgrades(GAME_DATA, self._settings.split_boots_effects)
        skipped = set(REQUIRED_STARTING_ITEMS)
        warned = sorted(name for name in owned if name in replaced and name not in skipped and owned[name])
        if not warned:
            return
        logger.warning(
            "Alundra progressive mode does not count starting %s as upgrades. "
            "The randomizer rewrites path requirements from the item pool, not from starting inventory.",
            ", ".join(warned),
        )
