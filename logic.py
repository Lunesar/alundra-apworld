"""Logic graph and item pool, using the same transforms as RandomizerWorld::apply_options."""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any

from .data import (
    CREST_NODES,
    CRESTS,
    DEFAULT_DISTRIBUTION,
    FILLER_ITEMS,
    DEFAULT_FIXED_LOCATIONS,
    DEFAULT_NON_PROGRESSION_LOCATIONS,
    HEALING_ITEMS,
    END_NODE,
    LAKE_DESTINATION,
    LAKE_ORIGIN,
    MELZAS_NODE,
    REQUIRED_STARTING_ITEMS,
    SPAWN_NODE,
    UPGRADE_TIER,
    AlundraDataError,
    GameData,
    ItemRecord,
    ItemSourceRecord,
    fillable_sources,
    restocking_shop_sources,
)


class LogicError(AlundraDataError):
    pass


@dataclass(frozen=True)
class LogicSettings:
    seed: int = 0
    progressive_items: bool = True
    split_boots_effects: bool = True
    skip_last_dungeon: bool = True
    crest_count: int = 7
    # None means "no choice was supplied". Crest counts 0 and 7 need no choice.
    # Any other count must name the crests that are still in the pool.
    active_crests: tuple[str, ...] | None = None
    original_game_balance: bool = True
    megaliths_enabled_on_start: bool = True
    king_snow_death_count: int = 0
    casino_win_count_for_last_reward: int = 1
    starting_health: int = 10
    starting_mana: int = 0
    starting_gold: int = 0
    allow_spoiler_log: bool = True
    gameplay_shoulder_equipment: bool = True
    # vanilla, full_variety, or randomized. Full variety keeps every healing
    # item purchasable on the shelves that restock and fills the other shelves
    # from the pool. Randomized fills every one of those shelves.
    restocking_shop_items: str = "full_variety"
    shopsanity: bool = False
    # Dream and nightmare chests. Off leaves them out of the pool. The dreams
    # are not enterable yet, so a seed with this on can require an item that
    # is inside a dream.
    dreamsanity: bool = False
    # Meia's Dream starts with its six puzzles solved. Only the patch uses
    # this, and only with dreamsanity on. The graph and the pool ignore it.
    meia_puzzles_presolved: bool = False
    # None derives the locks from the mode. Full variety stores its roll here
    # so the pool and the locked items use the same shelves.
    restock_locks: tuple[tuple[str, str], ...] | None = None
    starting_inventory: tuple[str, ...] = REQUIRED_STARTING_ITEMS
    fixed_item_sources: tuple[tuple[str, str], ...] = DEFAULT_FIXED_LOCATIONS
    non_progression_locations: tuple[str, ...] = DEFAULT_NON_PROGRESSION_LOCATIONS


@dataclass(frozen=True)
class Requirement:
    items: tuple[tuple[str, int], ...]
    nodes: tuple[str, ...]

    @property
    def is_open(self) -> bool:
        return not self.items and not self.nodes


@dataclass(frozen=True)
class Edge:
    origin: str
    destination: str
    requirement: Requirement


@dataclass(frozen=True)
class LogicGraph:
    edges: tuple[Edge, ...]
    active_crests: tuple[str, ...]
    excluded_crests: tuple[str, ...]
    progression_items: frozenset[str]


@dataclass(frozen=True)
class _SlotGroup:
    upgrade_name: str
    members: tuple[ItemRecord, ...]
    # -1 when the slot is empty. 0 is a real tier, so empty cannot be stored as 0.
    owned_tier: int = -1


def resolve_active_crests(settings: LogicSettings) -> tuple[str, ...]:
    # Crests that must be found, in the standard crest order.
    # A count of 0 or 7 determines the set by itself. Any other count uses
    # settings.active_crests, which the world chose before writing the file.
    count = settings.crest_count
    if not 0 <= count <= len(CRESTS):
        raise LogicError(f"Crest count must be between 0 and {len(CRESTS)}.")
    if settings.active_crests is None:
        if count == len(CRESTS):
            return CRESTS
        if count == 0:
            return ()
        raise LogicError(
            "A crest count below 7 needs the chosen crest names. "
            "The placement file records the ones left on their pedestals."
        )
    if len(settings.active_crests) != count:
        raise LogicError(
            f"Crest count is {count}, but {len(settings.active_crests)} active crests were chosen."
        )
    unknown = [name for name in settings.active_crests if name not in CREST_NODES]
    if unknown:
        raise LogicError(f"Unknown crests: {', '.join(unknown)}.")
    if len(set(settings.active_crests)) != len(settings.active_crests):
        raise LogicError("The active crest list contains a duplicate.")
    chosen = set(settings.active_crests)
    return tuple(name for name in CRESTS if name in chosen)


def _slot_bool(slot_data: Mapping[str, Any], key: str, fallback: bool) -> bool:
    value = slot_data.get(key, fallback)
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    raise LogicError(f"Slot data '{key}' must be true or false.")


def settings_from_slot_data(settings: LogicSettings, slot_data: Mapping[str, Any]) -> LogicSettings:
    """Settings for a Universal Tracker rebuild, taken from the room's slot data.

    The tracker rebuilds the world from default options, or from a YAML that may
    not be the one that generated the seed. Slot data records what the seed
    actually used. A key the room did not send keeps the value already in
    settings, so a seed from an older build still loads.

    "crests" is the subset the seed left in the item pool. Without it, a crest
    count from 1 to 6 would be rolled again and could pick different crests.
    When "crests" is present and "crest_count" is not, the count is the length
    of that list.
    """
    changes: dict[str, Any] = {}
    if "crests" in slot_data:
        crests = slot_data["crests"]
        if isinstance(crests, (str, bytes)) or not isinstance(crests, (list, tuple)):
            raise LogicError("Slot data 'crests' must be a list of crest names.")
        if not all(isinstance(name, str) for name in crests):
            raise LogicError("Slot data 'crests' must be a list of crest names.")
        changes["active_crests"] = tuple(crests)
    if "crest_count" in slot_data:
        count = slot_data["crest_count"]
        if isinstance(count, bool) or not isinstance(count, int):
            raise LogicError("Slot data 'crest_count' must be a whole number.")
        changes["crest_count"] = count
    elif "active_crests" in changes:
        changes["crest_count"] = len(changes["active_crests"])
    for key in ("progressive_items", "split_boots_effects", "skip_last_dungeon", "shopsanity", "dreamsanity"):
        changes[key] = _slot_bool(slot_data, key, getattr(settings, key))
    updated = replace(settings, **changes)
    # Reject a crest list that does not match the count, names an unknown crest,
    # or repeats one, before the graph is built from it.
    if updated.active_crests is not None or updated.crest_count in (0, len(CRESTS)):
        resolve_active_crests(updated)
    elif not 0 <= updated.crest_count <= len(CRESTS):
        raise LogicError(f"Crest count must be between 0 and {len(CRESTS)}.")
    return updated


def choose_active_crests(rng: random.Random, crest_count: int) -> tuple[str, ...]:
    # Each Archipelago slot passes its own rng.
    if crest_count in (0, len(CRESTS)):
        return resolve_active_crests(LogicSettings(crest_count=crest_count))
    if not 0 <= crest_count <= len(CRESTS):
        raise LogicError(f"Crest count must be between 0 and {len(CRESTS)}.")
    chosen = set(rng.sample(CRESTS, crest_count))
    return tuple(name for name in CRESTS if name in chosen)


def preplaced_crest_names(settings: LogicSettings) -> list[str]:
    # Crests already on their pedestals, in the standard crest order.
    active = set(resolve_active_crests(settings))
    return [name for name in CRESTS if name not in active]


def _slot_groups(
    game_data: GameData,
    split_boots: bool,
    starting_inventory: tuple[str, ...] = (),
) -> tuple[_SlotGroup, ...]:
    by_slot: dict[int, list[ItemRecord]] = defaultdict(list)
    for item in game_data.items:
        if item.in_game_id == 0:
            continue
        by_slot[item.slot_id].append(item)
    starting = set(starting_inventory)

    groups: list[_SlotGroup] = []
    for slot_id, slot_items in by_slot.items():
        upgrades = [item for item in slot_items if item.tier == UPGRADE_TIER]
        if not upgrades:
            continue
        if len(upgrades) != 1:
            raise LogicError(f"Slot {slot_id} has more than one upgrade item.")
        upgrade = upgrades[0]
        # Boots stay individual items when their effects are split. The randomizer
        # only converts boots into Boots upgrade when splitBootsEffects is false.
        if split_boots and upgrade.name == "Boots upgrade":
            continue
        members = tuple(item for item in slot_items if item.tier != UPGRADE_TIER)
        owned_tier = -1
        for member in members:
            if member.name in starting:
                owned_tier = max(owned_tier, member.tier)
        groups.append(_SlotGroup(upgrade.name, members, owned_tier))
    return tuple(groups)


def _progressive_groups(game_data: GameData, settings: LogicSettings) -> tuple[_SlotGroup, ...] | None:
    # None keeps every path on its named tiers. Progressive mode rewrites those
    # tiers using the starting inventory the settings actually carry.
    if not settings.progressive_items:
        return None
    return _slot_groups(game_data, settings.split_boots_effects, settings.starting_inventory)


def _upgrades_to_reach(tier: int, owned_tier: int) -> int:
    # Empty slot: the first pickup grants tier 0, so tier T takes T + 1.
    # Owned slot: the next pickup grants owned_tier + 1, so tier T takes T - owned_tier.
    if owned_tier < 0:
        return tier + 1
    return tier - owned_tier


def convert_requirement(required: tuple[str, ...], groups: tuple[_SlotGroup, ...]) -> tuple[tuple[str, int], ...]:
    # This is for RandomizerWorld::handle_progressive_items. A matching tier item
    # becomes the number of upgrade pickups the in-game hook needs to grant it.
    # Short Boots, the Dagger, and Cloth Armor start owned, so Charm Boots
    # (tier 3) is three Boots upgrades and Holy Sword (tier 3) is three Sword
    # upgrades. Hunter's Bow (tier 0, and not owned) is one Bow upgrade.
    counts: Counter[str] = Counter(required)
    for group in groups:
        highest = 0
        found = False
        for member in group.members:
            if counts[member.name] <= 0:
                continue
            counts[member.name] -= 1
            found = True
            highest = max(highest, _upgrades_to_reach(member.tier, group.owned_tier))
        if found and highest > 0:
            counts[group.upgrade_name] += highest
    return tuple(sorted((name, count) for name, count in counts.items() if count > 0))


def convert_distribution(counts: Counter[str], groups: tuple[_SlotGroup, ...]) -> Counter[str]:
    # Move every copy of a tier item onto that slot's upgrade item.
    updated = Counter(counts)
    for group in groups:
        for member in group.members:
            amount = updated[member.name]
            if amount:
                updated[group.upgrade_name] += amount
                updated[member.name] -= amount
    return Counter({name: count for name, count in updated.items() if count > 0})


def _requirement_for(
    required_items: tuple[str, ...],
    required_nodes: tuple[str, ...],
    groups: tuple[_SlotGroup, ...] | None,
) -> Requirement:
    if groups is None:
        counts = Counter(required_items)
        items = tuple(sorted((name, count) for name, count in counts.items() if count > 0))
    else:
        items = convert_requirement(required_items, groups)
    return Requirement(items=items, nodes=tuple(required_nodes))


def build_graph(game_data: GameData, settings: LogicSettings) -> LogicGraph:
    active = resolve_active_crests(settings)
    excluded = tuple(name for name in CRESTS if name not in active)
    excluded_nodes = {CREST_NODES[name] for name in excluded}
    groups = _progressive_groups(game_data, settings)

    edges: list[Edge] = []
    present = {(path.origin, path.destination) for path in game_data.paths}
    lake_adjusted = False
    for path in game_data.paths:
        nodes = path.required_nodes
        if path.origin == LAKE_ORIGIN and path.destination == LAKE_DESTINATION and not lake_adjusted:
            # The first overworld_b1 -> lake_shrine_exterior edge is the crest gate.
            # Excluded crests are set on their pedestals at new game and drop out of the gate.
            nodes = tuple(node_id for node_id in nodes if node_id not in excluded_nodes)
            lake_adjusted = True
        requirement = _requirement_for(path.required_items, nodes, groups)
        edges.append(Edge(path.origin, path.destination, requirement))
        reverse = (path.destination, path.origin)
        if path.two_way and reverse not in present:
            edges.append(Edge(path.destination, path.origin, requirement))

    if not lake_adjusted:
        raise LogicError("Could not find the path from overworld_b1 to lake_shrine_exterior.")

    if settings.skip_last_dungeon:
        edges.append(Edge(LAKE_DESTINATION, MELZAS_NODE, Requirement((), ())))

    # Every crest stays progression, including ones pre-placed on a pedestal.
    # A plando or starting copy of an inactive crest still has to count as one.
    progression: set[str] = set(CRESTS)
    for edge in edges:
        for name, _count in edge.requirement.items:
            progression.add(name)

    return LogicGraph(
        edges=tuple(edges),
        active_crests=active,
        excluded_crests=excluded,
        progression_items=frozenset(progression),
    )


def items_replaced_by_upgrades(game_data: GameData, split_boots: bool) -> frozenset[str]:
    # Tier items that progressive mode rewrites. The upgrade item itself is not included.
    names: set[str] = set()
    for group in _slot_groups(game_data, split_boots):
        for member in group.members:
            names.add(member.name)
    return frozenset(names)


def fixed_location_map(settings: LogicSettings) -> dict[str, str]:
    fixed: dict[str, str] = {}
    for pretty_name, item_name in settings.fixed_item_sources:
        if pretty_name in fixed:
            raise LogicError(f"Location '{pretty_name}' is fixed twice.")
        fixed[pretty_name] = item_name
    return fixed


def _check_fixed_item(pretty_name: str, item_name: str, game_data: GameData, counts: Counter[str]) -> None:
    if pretty_name not in game_data.source_by_pretty_name:
        raise LogicError(f"Fixed location '{pretty_name}' is not an item source.")
    if item_name not in game_data.item_by_name:
        raise LogicError(f"Fixed item '{item_name}' does not exist.")
    if counts[item_name] <= 0:
        raise LogicError(
            f"Fixed location '{pretty_name}' wants a {item_name}, but the item pool has none left."
        )


_RESTOCK_MODES = frozenset({"vanilla", "full_variety", "randomized"})


def choose_restock_locks(
    game_data: GameData, settings: LogicSettings, rng: random.Random,
) -> dict[str, str]:
    # Pretty name to item for shelves locked before the fill. Randomized locks
    # nothing. A shelf named in fixed_item_sources keeps that item instead.
    # Merrick's trades are not restocking shelves, so none of these modes touch them.
    mode = settings.restocking_shop_items
    if mode not in _RESTOCK_MODES:
        raise LogicError(f"Unknown restocking shop mode '{mode}'.")
    if mode == "randomized":
        return {}
    fixed = {pretty_name for pretty_name, _item_name in settings.fixed_item_sources}
    shelves = [
        source for source in restocking_shop_sources(game_data)
        if source.pretty_name not in fixed
    ]
    if mode == "vanilla":
        placed: dict[str, str] = {}
        for source in shelves:
            if source.vanilla_item is None:
                raise LogicError(f"Restocking shelf '{source.pretty_name}' has no vanilla item.")
            placed[source.pretty_name] = source.vanilla_item
        return placed
    if len(shelves) < len(HEALING_ITEMS):
        raise LogicError(
            f"Full variety needs {len(HEALING_ITEMS)} restocking shelves, "
            f"and {len(shelves)} are open."
        )
    chosen = rng.sample(shelves, len(HEALING_ITEMS))
    items = list(HEALING_ITEMS)
    rng.shuffle(items)
    return {source.pretty_name: item for source, item in zip(chosen, items)}


def resolved_restock_locks(game_data: GameData, settings: LogicSettings) -> dict[str, str]:
    # The stored roll wins. Full variety has no roll to derive: the world
    # chooses the shelves once, then the pool and the locks share that choice.
    if settings.restock_locks is not None:
        fixed = {pretty_name for pretty_name, _item_name in settings.fixed_item_sources}
        locks = dict(settings.restock_locks)
        overlap = sorted(set(locks) & fixed)
        if overlap:
            raise LogicError(
                f"Restocking shelves are both fixed and locked: {', '.join(overlap)}."
            )
        return locks
    if settings.restocking_shop_items == "full_variety":
        raise LogicError("Full variety chooses its shelves before the item pool is built.")
    return choose_restock_locks(game_data, settings, random.Random(0))


# Mix for filler that pads the pool or replaces a removed item. Each filler
# item is weighted by its count in DEFAULT_DISTRIBUTION, so padding looks like
# the filler the distribution already has. Wonder Essence is useful and is not
# in the mix.
FILLER_MIX_WEIGHTS: tuple[int, ...] = tuple(DEFAULT_DISTRIBUTION[name] for name in FILLER_ITEMS)


def filler_mix(count: int, rng: random.Random) -> list[str]:
    if count <= 0:
        return []
    return rng.choices(FILLER_ITEMS, weights=FILLER_MIX_WEIGHTS, k=count)


def build_item_pool(
    game_data: GameData,
    settings: LogicSettings,
    rng: random.Random | None = None,
) -> list[str]:
    # Item names to submit to the multiworld pool, not counting locked locations.
    # The length is the number of item sources minus locked placements. Extra copies,
    # from Shopsanity, Dreamsanity, or a lower crest count, are a filler mix.
    # rng chooses that mix. Without one, the mix follows settings.seed, so the
    # same settings give the same pool.
    # A locked restocking shelf is not an open location and does not take its item
    # out of the distribution. One Herbs leaves the pool per locked shelf.
    active = resolve_active_crests(settings)
    groups = _progressive_groups(game_data, settings)
    counts = Counter(DEFAULT_DISTRIBUTION)
    if groups is not None:
        counts = convert_distribution(counts, groups)
    for crest in active:
        counts[crest] += 1

    fixed = fixed_location_map(settings)
    for pretty_name, item_name in fixed.items():
        _check_fixed_item(pretty_name, item_name, game_data, counts)
        counts[item_name] -= 1

    for pretty_name in settings.non_progression_locations:
        if pretty_name not in game_data.source_by_pretty_name:
            raise LogicError(f"Non-progression location '{pretty_name}' is not an item source.")

    # Drop filler after fixed items have taken their copies. A short pool, from a
    # lower crest count, pads the filler mix back at the end of this function.
    closed = resolved_restock_locks(game_data, settings)
    if closed:
        if counts["Herbs"] < len(closed):
            raise LogicError(
                f"{len(closed)} restocking shelves are locked, so {len(closed)} Herbs "
                f"have to leave the item pool, and only {counts['Herbs']} Herbs are left."
            )
        counts["Herbs"] -= len(closed)

    pool: list[str] = []
    for name, count in sorted(counts.items()):
        if count < 0:
            raise LogicError(f"Item pool count for {name} went negative.")
        pool.extend([name] * count)

    empty_locations = len(fillable_sources(
        game_data, settings.shopsanity, settings.dreamsanity,
    )) - len(fixed) - len(closed)
    if len(pool) > empty_locations:
        raise LogicError(
            f"Item pool has {len(pool)} items for {empty_locations} open locations."
        )
    if rng is None:
        rng = random.Random(f"alundra filler mix {settings.seed}")
    pool.extend(filler_mix(empty_locations - len(pool), rng))
    return pool


def explore(graph: LogicGraph, inventory: Counter[str], start: str = SPAWN_NODE) -> set[str]:
    # Nodes reachable with a fixed inventory. Ground items are not collected.
    # Used to check the graph. Generation itself is Archipelago's fill.
    owned = Counter(inventory)
    explored: set[str] = set()
    pending = [start]
    blocked: list[Edge] = []
    outgoing: dict[str, list[Edge]] = defaultdict(list)
    for edge in graph.edges:
        outgoing[edge.origin].append(edge)

    while pending:
        while pending:
            node = pending.pop()
            if node in explored:
                continue
            explored.add(node)
            for edge in outgoing.get(node, ()):
                if _satisfied(edge, owned, explored):
                    if edge.destination not in explored:
                        pending.append(edge.destination)
                else:
                    blocked.append(edge)
        still_blocked: list[Edge] = []
        for edge in blocked:
            if _satisfied(edge, owned, explored) and edge.destination not in explored:
                pending.append(edge.destination)
            elif not _satisfied(edge, owned, explored):
                still_blocked.append(edge)
        blocked = still_blocked
    return explored


def _satisfied(edge: Edge, owned: Counter[str], explored: set[str]) -> bool:
    for name, count in edge.requirement.items:
        if owned[name] < count:
            return False
    return all(node_id in explored for node_id in edge.requirement.nodes)


def full_inventory(graph: LogicGraph) -> Counter[str]:
    # Enough of every progression item to satisfy any single edge.
    needed: Counter[str] = Counter()
    for edge in graph.edges:
        for name, count in edge.requirement.items:
            needed[name] = max(needed[name], count)
    for name in graph.progression_items:
        needed[name] = max(needed[name], 1)
    return needed


def reaches_end(graph: LogicGraph, inventory: Counter[str]) -> bool:
    return END_NODE in explore(graph, inventory)


@dataclass(frozen=True)
class WorldSearch:
    """Nodes reached by one collecting walk, and the inventory that walk ended with."""

    nodes: frozenset[str]
    inventory: tuple[tuple[str, int], ...]

    def reached(self, node_id: str) -> bool:
        return node_id in self.nodes

    def count(self, item_name: str) -> int:
        for name, amount in self.inventory:
            if name == item_name:
                return amount
        return 0


def search_world(
    graph: LogicGraph,
    game_data: GameData,
    placements: Mapping[int, str],
    starting_inventory: Iterable[str] = (),
    *,
    incoming: Mapping[str, int] | None = None,
    forbid_nodes: Collection[str] = (),
    forbid_items: Collection[str] = (),
    start: str = SPAWN_NODE,
) -> WorldSearch:
    """Walk from ``start``, picking up Alundra items in reachable chests.

    ``placements`` maps a source id to the Alundra item in that chest. A source
    left out of the map is not collected. That is another world's item sitting
    in this chest. ``incoming`` is how many of each of this world's items other
    worlds will send. ``forbid_nodes`` leaves every chest in those nodes where
    it is. ``forbid_items`` does the same for every local copy of those names,
    and it withholds the incoming copies too. Copies already in
    ``starting_inventory`` stay owned. ``explore`` does not collect, and this
    walk does.
    """
    if incoming is None:
        incoming = {}
    # Checked once. A bad name would otherwise look like a closed gate.
    _check_search_names(
        game_data, placements, starting_inventory, incoming, forbid_nodes, forbid_items,
    )

    owned = Counter(starting_inventory)
    explored: set[str] = set()
    pending = [start]
    blocked: list[Edge] = []
    outgoing: dict[str, list[Edge]] = defaultdict(list)
    for edge in graph.edges:
        outgoing[edge.origin].append(edge)
    sources_by_node: dict[str, list[ItemSourceRecord]] = defaultdict(list)
    for source in game_data.sources:
        sources_by_node[source.node_id].append(source)
    skipped_nodes = frozenset(forbid_nodes)
    skipped_items = frozenset(forbid_items)

    while True:
        blocked = _expand(pending, blocked, explored, owned, outgoing)
        pending = []
        updated = _owned_items(
            starting_inventory, incoming, explored, sources_by_node, placements,
            skipped_nodes, skipped_items,
        )
        if updated == owned:
            break
        owned = updated
        still_blocked: list[Edge] = []
        for edge in blocked:
            if _satisfied(edge, owned, explored) and edge.destination not in explored:
                pending.append(edge.destination)
            elif not _satisfied(edge, owned, explored):
                still_blocked.append(edge)
        blocked = still_blocked
        if not pending:
            break

    return WorldSearch(frozenset(explored), _inventory_pairs(owned))


def _expand(
    pending: list[str],
    blocked: list[Edge],
    explored: set[str],
    owned: Counter[str],
    outgoing: dict[str, list[Edge]],
) -> list[Edge]:
    # Same node-requirement pass as explore. A visited node can open the next
    # edge without a new item, so the blocked list is retried until it settles.
    while pending:
        while pending:
            node = pending.pop()
            if node in explored:
                continue
            explored.add(node)
            for edge in outgoing.get(node, ()):
                if _satisfied(edge, owned, explored):
                    if edge.destination not in explored:
                        pending.append(edge.destination)
                else:
                    blocked.append(edge)
        still_blocked: list[Edge] = []
        for edge in blocked:
            if _satisfied(edge, owned, explored) and edge.destination not in explored:
                pending.append(edge.destination)
            elif not _satisfied(edge, owned, explored):
                still_blocked.append(edge)
        blocked = still_blocked
    return blocked


def _owned_items(
    starting_inventory: Iterable[str],
    incoming: Mapping[str, int],
    explored: set[str],
    sources_by_node: dict[str, list[ItemSourceRecord]],
    placements: Mapping[int, str],
    skipped_nodes: frozenset[str],
    skipped_items: frozenset[str],
) -> Counter[str]:
    owned = Counter(starting_inventory)
    # A forbidden name withholds what other worlds will send. The starting
    # copy was added above and is still owned: Alundra began with it.
    for name, count in incoming.items():
        if name in skipped_items or count <= 0:
            continue
        owned[name] += count
    for node_id in explored:
        if node_id in skipped_nodes:
            continue
        for source in sources_by_node.get(node_id, ()):
            item_name = placements.get(source.id)
            if item_name is None or item_name in skipped_items:
                continue
            owned[item_name] += 1
    return owned


def _inventory_pairs(counts: Counter[str]) -> tuple[tuple[str, int], ...]:
    return tuple(sorted((name, amount) for name, amount in counts.items() if amount > 0))


def _check_search_names(
    game_data: GameData,
    placements: Mapping[int, str],
    starting_inventory: Iterable[str],
    incoming: Mapping[str, int],
    forbid_nodes: Collection[str],
    forbid_items: Collection[str],
) -> None:
    for source_id, item_name in placements.items():
        if source_id not in game_data.source_by_id:
            raise LogicError(f"Placement names unknown item source {source_id}.")
        if item_name not in game_data.item_by_name:
            raise LogicError(f"Placement on source {source_id} names unknown item '{item_name}'.")
    for item_name in starting_inventory:
        if item_name not in game_data.item_by_name:
            raise LogicError(f"Starting inventory names unknown item '{item_name}'.")
    for item_name, count in incoming.items():
        if item_name not in game_data.item_by_name:
            raise LogicError(f"Incoming item '{item_name}' does not exist.")
        if isinstance(count, bool) or not isinstance(count, int) or count < 0:
            raise LogicError(f"Incoming {item_name} needs a non-negative count.")
    for node_id in forbid_nodes:
        if node_id not in game_data.nodes:
            raise LogicError(f"Forbidden node '{node_id}' does not exist.")
    for item_name in forbid_items:
        if item_name not in game_data.item_by_name:
            raise LogicError(f"Forbidden item '{item_name}' does not exist.")
