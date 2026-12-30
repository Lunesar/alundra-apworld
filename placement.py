"""Placement seed map. --placement-in reads this and patches the disc.

This world always writes the Multiworld format. That file names this
slot, the seed, and version information which the randomizer embeds as a
slot block that the client uses to log in:

    "format": 2, "apworldVersion": "0.3.11", "player": "YourName", "seed": 1

apworldVersion is world_version from archipelago.json. player is this slot's
login name, kept whole. It is not the shortened player on a remote placement.

A remote placement has these keys:

    {"player": "Player", "item": "Key Item", "classification": "progression"}

player is 1..16 printable ASCII characters and item is 1..28, with no backslash.
classification is progression, useful, filler, or trap. A one-time shop shelf
also records price, the gilder that shelf charges. itemsDistribution counts
only the in-game ids. This slot's own items stay those ids.

The randomizer's own --placement-out writes the Alundra format ("format": 1).
That file is only in-game item ids and does not carry apworldVersion or player.

Spoken speaker lines are a "hints" array. Each row is one speaker, the full
sentence, and the one check that sentence registers. A local check is this
world's location id. An unknown-place line also names the other player's slot
and that slot's location id. No other off-world destination is stored. An
empty array means the roll spoke nothing. A file with no "hints" key is older,
and the patcher rolls the lines itself. This world always writes the key.
When the key is present, the patcher writes those sentences onto the
speakers and does not roll again. A speaker with no row keeps the placeholder.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

from .data import (
    GAME_DATA, ITEM_COUNT, REQUIRED_STARTING_ITEMS, GameData, fillable_sources, location_sources,
)
from .hints import SpeakerHint
from .logic import LogicSettings, preplaced_crest_names


class PlacementError(Exception):
    pass


# The disc line is "player - item", 47 characters. These limits are the reader's.
_PLAYER_NAME_MAX = 16
_ITEM_NAME_MAX = 28
_PROGRESSION = 0b00001
_USEFUL = 0b00010
_TRAP = 0b00100
# The JSON field is numeric. This world writes the Multiworld format. The
# randomizer's own --placement-out writes the Alundra format.
FORMAT_ALUNDRA = 1
FORMAT_MULTIWORLD = 2
# world_version in archipelago.json. Three numeric components, nothing else.
_APWORLD_VERSION = re.compile(r"\d+\.\d+\.\d+")


@dataclass(frozen=True)
class OutsidePlacement:
    """An item from another Archipelago slot, placed on an Alundra check.

    price is the gilder a one-time shop shelf charges. Other checks leave it unset.
    """

    player: str
    item: str
    flags: int
    price: int | None = None


def forbid_progression(
    *, forbid_precious: bool, name: str, progression: frozenset[str],
) -> bool:
    """A source that is not a check refuses this progression item.

    forbidPreciousItems marks the restocking shelves. Those sources are filled,
    then left out of the location list, so the room never hears about the
    item. A check may still hold one.
    """
    return forbid_precious and name in progression


def allows_outside_item(
    *, block_progression: bool, progression: bool, forbid_precious: bool = False,
) -> bool:
    """A remote item may fill a check.

    forbidPreciousItems marks the restocking shelves. A precious Alundra item
    cannot sit there. A remote item cannot either: the shelf offers it again.
    A non-progression check still refuses a progression item.
    """
    if forbid_precious:
        return False
    return not (block_progression and progression)


# The purse caps at 9999, so a higher price can never be paid.
_SHOP_PRICE_MAX = 9999
# Sphere 5 and later keep the price Naomi's Life Vessel shelf has on the disc.
_PROGRESSION_PRICE_CAP_SPHERE = 5


def remote_shop_price_applies(*, has_price: bool, forbid_precious: bool) -> bool:
    """A one-time shop shelf charges gilder and can hold a remote item.

    A restocking shelf has a price and refuses a remote item. The repaired
    armor is a one-time check and has no price word.
    """
    return has_price and not forbid_precious


def remote_shop_price(classification: str, sphere: int) -> int:
    """Gilder a remote item costs on a one-time shop shelf.

    Sphere 1 is the first set of checks reachable from the start. A
    progression item costs 100 gilder times that sphere, through sphere 4.
    Sphere 5 and later stay at 500. Useful items cost 250. Filler items cost
    100. Trap items cost 50.
    """
    if classification == "progression":
        if isinstance(sphere, bool) or not isinstance(sphere, int) or sphere < 1:
            raise PlacementError(f"Shop sphere {sphere!r} is not a sphere number.")
        return min(sphere, _PROGRESSION_PRICE_CAP_SPHERE) * 100
    if classification == "useful":
        return 250
    if classification == "filler":
        return 100
    if classification == "trap":
        return 50
    raise PlacementError(
        f"Remote shop classification {classification!r} is not progression, useful, filler, or trap."
    )


# A hint location id is written as a JSON number. The reader stores it in a
# signed 64-bit integer. A slot number fits in a signed 32-bit integer.
_HINT_LOCATION_MAX = 2**63 - 1
_HINT_PLAYER_MAX = 2**31 - 1


def _remote_classification(flags: int) -> str:
    if isinstance(flags, bool) or not isinstance(flags, int) or flags < 0:
        raise PlacementError(f"Remote item classification {flags!r} is not a flag value.")
    # One name, matching the reader. Progression outranks the other flags.
    if flags & _PROGRESSION:
        return "progression"
    if flags & _TRAP:
        return "trap"
    if flags & _USEFUL:
        return "useful"
    return "filler"


def is_remote_progression(placed: OutsidePlacement) -> bool:
    """Another world's item counts as progression only when that flag is set.

    Useful, filler, and trap do not make an area line say something useful.
    Progression outranks the other flags when more than one is set.
    """
    return _remote_classification(placed.flags) == "progression"


def remote_shop_price_for(flags: int, sphere: int) -> int:
    """Price a remote item from its Archipelago classification flags."""
    return remote_shop_price(_remote_classification(flags), sphere)


def _check_shop_price(price: object) -> int:
    if isinstance(price, bool) or not isinstance(price, int) or not 0 <= price <= _SHOP_PRICE_MAX:
        raise PlacementError(
            f"Remote shop price {price!r} must be an integer from 0 to {_SHOP_PRICE_MAX}."
        )
    return price


def _remote_text(text: object, limit: int, fallback: str) -> str:
    # Printable ASCII, no backslash. The disc and the reader both stop there.
    if not isinstance(text, str):
        raise PlacementError(f"Remote item {fallback.lower()} name must be a string.")
    kept = [character for character in text if 0x20 <= ord(character) <= 0x7E and character != "\\"]
    # Dropped characters can leave a double space. The disc line is short.
    cleaned = " ".join("".join(kept).split())
    if not cleaned:
        cleaned = fallback
    return cleaned[:limit]


def _encode_outside(placed: OutsidePlacement) -> dict:
    encoded: dict[str, str | int] = {
        "player": _remote_text(placed.player, _PLAYER_NAME_MAX, "Player"),
        "item": _remote_text(placed.item, _ITEM_NAME_MAX, "Item"),
        "classification": _remote_classification(placed.flags),
    }
    if placed.price is not None:
        encoded["price"] = _check_shop_price(placed.price)
    return encoded


_GAME_SETTING_KEYS = (
    "originalGameBalance",
    "megalithsEnabledOnStart",
    "skipLastDungeon",
    "splitBootsEffects",
    "progressiveItems",
    "kingSnowDeathCount",
    "casinoWinCountForLastReward",
    "startingHealth",
    "startingMana",
    "startingGold",
    "gameplayShoulderEquipment",
    "shopsanity",
    "dreamsanity",
    "meiaPuzzlesPresolved",
)


def _check_seed(seed: int) -> None:
    if not 0 <= seed <= 0xFFFFFFFF:
        raise PlacementError("Placement seed must fit in an unsigned 32-bit value.")


def pinned_randomizer_version() -> str:
    """Return the alundra-randomizer release this world was built against.

    randomizer.lock.json names that release. The slot block in a patched disc
    carries the same string, and the client requires them to match.
    """
    resource = files(__package__).joinpath("randomizer.lock.json")
    try:
        text = resource.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise PlacementError(
            "randomizer.lock.json is missing, so this world has no randomizer release."
        ) from error
    try:
        pin = json.loads(text)
    except json.JSONDecodeError as error:
        raise PlacementError(f"randomizer.lock.json is malformed: {error}") from error
    version = pin.get("version") if isinstance(pin, dict) else None
    if not isinstance(version, str) or _APWORLD_VERSION.fullmatch(version) is None:
        raise PlacementError(
            f"version {version!r} in randomizer.lock.json must be major.minor.patch."
        )
    return version


def apworld_version() -> str:
    """Return world_version from archipelago.json, the version that writes the file."""
    resource = files(__package__).joinpath("archipelago.json")
    try:
        text = resource.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise PlacementError(
            "archipelago.json is missing, so the placement file has no apworld version."
        ) from error
    try:
        manifest = json.loads(text)
    except json.JSONDecodeError as error:
        raise PlacementError(f"archipelago.json is malformed: {error}") from error
    version = manifest.get("world_version") if isinstance(manifest, dict) else None
    if not isinstance(version, str) or _APWORLD_VERSION.fullmatch(version) is None:
        raise PlacementError(
            f"world_version {version!r} in archipelago.json must be major.minor.patch."
        )
    return version


def _check_slot_player(player: object) -> str:
    """Return this slot's login name.

    The room matches this string unchanged. It is not run through the disc-line
    limit that shortens a remote placement's player.
    """
    if not isinstance(player, str) or not player.strip():
        raise PlacementError("The Multiworld placement file needs this slot's player name.")
    if any(ord(character) < 0x20 or ord(character) == 0x7F for character in player):
        raise PlacementError("The slot player name cannot contain a control character.")
    return player


def _check_location_ids(
    placements: dict[int, int | OutsidePlacement],
    game_data: GameData,
    shopsanity: bool = False,
    dreamsanity: bool = False,
) -> None:
    expected = {
        source.id
        for source in fillable_sources(game_data, shopsanity, dreamsanity)
    }
    got = set(placements)
    if got != expected:
        missing = sorted(expected - got)
        extra = sorted(got - expected)
        raise PlacementError(f"Placement locations do not match item sources. Missing {missing}, extra {extra}.")


def _encode_placements(
    placements: dict[int, int | OutsidePlacement], game_data: GameData,
) -> tuple[dict[str, int | dict], Counter[str]]:
    # Location ids become the placement map. In-game items are counted for
    # itemsDistribution. Another slot's item is an object and is not counted.
    counted: Counter[str] = Counter()
    encoded: dict[str, int | dict] = {}
    for location_id in sorted(placements):
        placed = placements[location_id]
        if isinstance(placed, OutsidePlacement):
            if placed.price is not None:
                source = game_data.source_by_id[location_id]
                if not remote_shop_price_applies(
                    has_price=source.has_price, forbid_precious=source.forbid_precious,
                ):
                    raise PlacementError(
                        f"Location {location_id} ({source.pretty_name}) has a shop price "
                        "and is not a one-time shop shelf."
                    )
            encoded[str(location_id)] = _encode_outside(placed)
            continue
        if isinstance(placed, bool) or not isinstance(placed, int) or not 0 <= placed < ITEM_COUNT:
            raise PlacementError(f"Location {location_id} has item id {placed}, which is not a game item.")
        record = game_data.item_by_id[placed]
        counted[record.name] += 1
        encoded[str(location_id)] = placed
    return encoded, counted


def _check_distribution_counts(counted: Counter[str]) -> None:
    # The randomizer reads each distribution count into a uint8_t.
    overflow = sorted(name for name, count in counted.items() if count > 255)
    if overflow:
        raise PlacementError(
            "These items are placed more than 255 times, which does not fit the randomizer's "
            f"distribution count: {', '.join(overflow)}."
        )


def hint_search_placements(
    placements: Mapping[int, int | OutsidePlacement],
    game_data: GameData = GAME_DATA,
) -> tuple[dict[int, str], tuple[int, ...]]:
    """Alundra item names by source, and sources holding a remote progression item.

    A remote check is left out of the name map. The search treats a missing
    source as nothing to pick up. Only a remote progression item is returned
    beside that map.
    """
    names: dict[int, str] = {}
    progression: list[int] = []
    for source_id, placed in placements.items():
        if isinstance(placed, OutsidePlacement):
            if is_remote_progression(placed):
                progression.append(source_id)
            continue
        if isinstance(placed, bool) or not isinstance(placed, int):
            raise PlacementError(f"Location {source_id} has item id {placed}, which is not a game item.")
        record = game_data.item_by_id.get(placed)
        if record is None:
            raise PlacementError(f"Location {source_id} has item id {placed}, which is not a game item.")
        names[source_id] = record.name
    return names, tuple(sorted(progression))


def _hint_sentence(speaker: str, text: object) -> str:
    if (
        not isinstance(text, str)
        or not text
        or any(ord(character) < 0x20 or ord(character) == 0x7F for character in text)
    ):
        raise PlacementError(f"Hint for '{speaker}' needs a sentence without control characters.")
    return text


def _hint_location_id(speaker: str, location: object) -> int:
    if isinstance(location, bool) or not isinstance(location, int) or not 0 <= location <= _HINT_LOCATION_MAX:
        raise PlacementError(f"Hint for '{speaker}' needs an integer location id.")
    return location


def _encode_hint(row: SpeakerHint, checks: set[int]) -> dict[str, str | int]:
    speaker = row.speaker
    encoded: dict[str, str | int] = {
        "speaker": speaker,
        "text": _hint_sentence(speaker, row.text),
        "location": _hint_location_id(speaker, row.check.location),
    }
    player = row.check.player
    if player is None:
        if encoded["location"] not in checks:
            raise PlacementError(
                f"Hint for '{speaker}' names location {encoded['location']}, which is not a check."
            )
        return encoded
    if isinstance(player, bool) or not isinstance(player, int) or not 1 <= player <= _HINT_PLAYER_MAX:
        raise PlacementError(f"Hint for '{speaker}' needs the other player's slot.")
    encoded["player"] = player
    return encoded


def _encode_hints(rows: Sequence[SpeakerHint], game_data: GameData) -> list[dict[str, str | int]]:
    # A string is a sequence. It is not a list of rows.
    if isinstance(rows, (str, bytes)):
        raise PlacementError("Speaker hints must be a list of rows.")
    checks = {source.id for source in location_sources(game_data)}
    known = {speaker.id for speaker in game_data.hint_sources}
    seen: set[str] = set()
    encoded: list[dict[str, str | int]] = []
    for row in rows:
        if not isinstance(row, SpeakerHint):
            raise PlacementError("A speaker hint row must name a speaker, a sentence, and one check.")
        if row.speaker not in known:
            raise PlacementError(f"Hint speaker '{row.speaker}' is not a hint source.")
        if row.speaker in seen:
            raise PlacementError(f"Speaker '{row.speaker}' has more than one hint row.")
        seen.add(row.speaker)
        encoded.append(_encode_hint(row, checks))
    return encoded


def _starting_inventory(names: list[str], game_data: GameData) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    for name in list(REQUIRED_STARTING_ITEMS) + list(names):
        # The new-game patch sets a bit per item id, so a repeat does nothing.
        if name in seen:
            continue
        if name not in game_data.item_by_name:
            raise PlacementError(f"Starting inventory item '{name}' does not exist.")
        seen.add(name)
        ordered.append(name)
    return ordered


def _check_required_starting_items(inventory: list[str]) -> None:
    for name in REQUIRED_STARTING_ITEMS:
        if name not in inventory:
            raise PlacementError(f"Starting inventory is missing {name}.")


def recorded_starting_inventory(names: list[str], game_data: GameData = GAME_DATA) -> list[str]:
    """The starting inventory the placement file records, required items included."""
    inventory = _starting_inventory(names, game_data)
    _check_required_starting_items(inventory)
    return inventory


def _game_settings(settings: LogicSettings) -> dict:
    game_settings = {
        "originalGameBalance": settings.original_game_balance,
        "megalithsEnabledOnStart": settings.megaliths_enabled_on_start,
        "skipLastDungeon": settings.skip_last_dungeon,
        "splitBootsEffects": settings.split_boots_effects,
        "progressiveItems": settings.progressive_items,
        "kingSnowDeathCount": settings.king_snow_death_count,
        "casinoWinCountForLastReward": settings.casino_win_count_for_last_reward,
        "startingHealth": settings.starting_health,
        "startingMana": settings.starting_mana,
        "startingGold": settings.starting_gold,
        "gameplayShoulderEquipment": settings.gameplay_shoulder_equipment,
        "shopsanity": settings.shopsanity,
        "dreamsanity": settings.dreamsanity,
        "meiaPuzzlesPresolved": settings.meia_puzzles_presolved,
    }
    if set(game_settings) != set(_GAME_SETTING_KEYS):
        raise PlacementError("gameSettings keys drifted from the randomizer reader.")
    return game_settings


def _randomizer_settings(settings: LogicSettings, inventory: list[str], counted: Counter[str]) -> dict:
    return {
        "allowSpoilerLog": settings.allow_spoiler_log,
        "startingInventory": inventory,
        "crestCount": settings.crest_count,
        "prePlacedCrests": preplaced_crest_names(settings),
        "fixedItemSources": {pretty: item for pretty, item in settings.fixed_item_sources},
        "itemSourcesWithoutProgression": list(settings.non_progression_locations),
        "itemsDistribution": {name: count for name, count in sorted(counted.items()) if count},
    }


def build_placement_document(
    settings: LogicSettings,
    placements: dict[int, int | OutsidePlacement],
    starting_inventory: list[str],
    game_data: GameData = GAME_DATA,
    *,
    player: str | None = None,
    hints: Sequence[SpeakerHint] | None = None,
) -> dict:
    """Return the Multiworld placement document --placement-in accepts.

    The file always records apworldVersion and this slot's player beside seed,
    so a disc patched from it can log in. A file of only in-game item ids is
    still that format. The randomizer writes the Alundra format itself.

    ``hints`` is the spoken rows. None leaves the key off, which is an older
    file. An empty sequence writes an empty array: the roll ran, and no
    speaker had a line.
    """
    _check_seed(settings.seed)
    _check_location_ids(placements, game_data, settings.shopsanity, settings.dreamsanity)
    encoded, counted = _encode_placements(placements, game_data)
    _check_distribution_counts(counted)
    inventory = recorded_starting_inventory(starting_inventory, game_data)
    document = {
        "format": FORMAT_MULTIWORLD,
        "apworldVersion": apworld_version(),
        "player": _check_slot_player(player),
        "seed": settings.seed,
        "gameSettings": _game_settings(settings),
        "randomizerSettings": _randomizer_settings(settings, inventory, counted),
        "placements": encoded,
    }
    if hints is not None:
        document["hints"] = _encode_hints(hints, game_data)
    return document


def write_placement(path: Path, document: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, indent=4) + "\n", encoding="utf-8")
