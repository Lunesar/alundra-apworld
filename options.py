"""Player options.

Patch settings are written into the placement file. Shop Hints and Hint
Lurvy's Repair are sent to the client in slot data and do not change the disc.
"""

from __future__ import annotations
from dataclasses import dataclass
from Options import Choice, OptionDict, OptionGroup, OptionSet, PerGameCommonOptions, Range, Toggle
from .data import (
    DEFAULT_FIXED_LOCATIONS,
    DEFAULT_NON_PROGRESSION_LOCATIONS,
    GAME_DATA,
    location_sources,
)


class ProgressiveItems(Toggle):
    """Replace weapon, armor, and spell tiers with upgrade items.
    Boots stay separate unless Split Boots Effects is off.
    """
    display_name = "Progressive Items"
    default = 1


class SplitBootsEffects(Toggle):
    """Each pair of boots gives only its own effect.
    - On: Boots only give one ability such as swimming
    - Off: Boots also give earlier boots' effects,
      and become Boots Upgrades if Progressive Items is on.
    """
    display_name = "Split Boots Effects"
    default = 1


class SkipLastDungeon(Toggle):
    """Open the Lake Shrine gates at new game,
    so the crests lead straight to Melzas.
    """
    display_name = "Skip Last Dungeon"
    default = 1


class CrestCount(Range):
    """How many of the seven crests are in the
    item pool. The rest start on their pedestals.
    """
    display_name = "Crest Count"
    range_start = 0
    range_end = 7
    default = 7


class OriginalGameBalance(Toggle):
    """Use the Japanese enemy balance instead of
    the US (Working Designs) balance.
    """
    display_name = "Original Game Balance"
    default = 1


class MegalithsEnabledOnStart(Toggle):
    """Skip Berue's memory minigame.
    Each megalith still needs one visit.
    """
    display_name = "Megaliths Enabled On Start"
    default = 1


class KingSnowDeathCount(Range):
    """Deaths needed before King Snow gives his item.
    0 to 255; default 0.
    """
    display_name = "King Snow Death Count"
    range_start = 0
    range_end = 255
    default = 0


class CasinoWinCount(Range):
    """Wins needed on each casino game before its second prize.
    1 to 4; default 1.
    """
    display_name = "Casino Win Count For Last Reward"
    range_start = 1
    range_end = 4
    default = 1


class StartingHealth(Range):
    """Health at new game.
    1 to 50; default 10."""
    display_name = "Starting Health"
    range_start = 1
    range_end = 50
    default = 10


class StartingMana(Range):
    """Mana at new game.
    0 to 4; default 0."""
    display_name = "Starting Mana"
    range_start = 0
    range_end = 4
    default = 0


class StartingGold(Range):
    """Gilders at new game.
    0 to 9999; default 0."""
    display_name = "Starting Gold"
    range_start = 0
    range_end = 9999
    default = 0


class AllowSpoilerLog(Toggle):
    """Let the randomizer write the full
    spoiler log when it patches the disc.
    """
    display_name = "Allow Spoiler Log"
    default = 1


class GameplayShoulderEquipment(Toggle):
    """L1/R1 cycle your equipped item and L2/R2
    cycle your weapon during gameplay, in
    pause-menu order. Start still opens the menu.
    """
    display_name = "Gameplay Shoulder Equipment"
    default = 1


class FixedItemSources(OptionDict):
    """Checks that always hold a chosen item.
    Format: "Check name": "Item name"
    Default: Spirit Wand on Merrick's
    50 Gilded Falcon trade.
    """
    display_name = "Fixed Item Sources"
    valid_keys = {source.pretty_name for source in location_sources(GAME_DATA)}
    default = dict(DEFAULT_FIXED_LOCATIONS)


class ItemSourcesWithoutProgression(OptionSet):
    """Checks that never hold a progression item.
    Default: The three 2nd casino prizes and
    Merrick's 40 and 45 falcon trades.
    """
    display_name = "Item Sources Without Progression"
    valid_keys = {source.pretty_name for source in location_sources(GAME_DATA)}
    default = set(DEFAULT_NON_PROGRESSION_LOCATIONS)


class RestockingShopItems(Choice):
    """What the restocking shelves at Naomi's
    and Lurvy's sell. These shelves aren't checks.

    - Full Variety (default): One of each healing
      item, plus three from the item pool.
    - Vanilla: The original stock.
    - Randomized: All eight from the item pool.
    """
    display_name = "Restocking Shop Items"
    option_vanilla = 0
    option_full_variety = 1
    option_randomized = 2
    default = 1


class Dreamsanity(Toggle):
    """Adds all eight dream dungeons and
    the 51 chests as checks. Dreams are
    entered from signs in front of houses.
    The 12 dream keys are not randomized.
    Off by default.
    """
    display_name = "Dreamsanity"
    default = 0


class SkipMeiaPuzzles(Toggle):
    """Start Meia's Dream with its six puzzles
    solved and their doors open.
    Only applies with dreamsanity on.
    """
    display_name = "Skip Meia's Puzzles"
    default = 0


class Shopsanity(Toggle):
    """Add a one-time check in front of each
    restocking shelf at Naomi's and Lurvy's:
    Naomi's Items #1-#3 and Lurvy's Items #1-#4.
    Off by default.
    """
    display_name = "Shopsanity"
    default = 0


class ShopHints(Choice):
    """Which checks are hinted when you enter
    Naomi's, Lurvy's, or Merrick's.
    - Next (default): Only what's currently available.
    - All: All possible shop checks.
    """
    display_name = "Shop Hints"
    option_all = 0
    option_next = 1
    default = 1


class HintLurvyRepair(Toggle):
    """Hint the repaired armor when
    you jump down Lurvy's chimney.
    On by default.
    """
    display_name = "Hint Lurvy's Repair"
    default = True


@dataclass
class AlundraOptions(PerGameCommonOptions):
    progressive_items: ProgressiveItems
    split_boots_effects: SplitBootsEffects
    skip_last_dungeon: SkipLastDungeon
    crest_count: CrestCount
    restocking_shop_items: RestockingShopItems
    dreamsanity: Dreamsanity
    skip_meia_puzzles: SkipMeiaPuzzles
    shopsanity: Shopsanity
    original_game_balance: OriginalGameBalance
    starting_health: StartingHealth
    starting_mana: StartingMana
    starting_gold: StartingGold
    megaliths_enabled_on_start: MegalithsEnabledOnStart
    king_snow_death_count: KingSnowDeathCount
    casino_win_count_for_last_reward: CasinoWinCount
    gameplay_shoulder_equipment: GameplayShoulderEquipment
    shop_hints: ShopHints
    hint_lurvy_repair: HintLurvyRepair
    fixed_item_sources: FixedItemSources
    item_sources_without_progression: ItemSourcesWithoutProgression
    allow_spoiler_log: AllowSpoilerLog


option_groups = [
    OptionGroup("Locations", [
        Dreamsanity,
        SkipMeiaPuzzles,
        Shopsanity,
    ]),
    OptionGroup("Difficulty", [
        OriginalGameBalance,
        StartingHealth,
        StartingMana,
        StartingGold,
    ]),
    OptionGroup("Quality of Life", [
        MegalithsEnabledOnStart,
        KingSnowDeathCount,
        CasinoWinCount,
        GameplayShoulderEquipment,
    ]),
    OptionGroup("Hints", [
        ShopHints,
        HintLurvyRepair,
    ]),
    OptionGroup("Advanced", [
        FixedItemSources,
        ItemSourcesWithoutProgression,
        AllowSpoilerLog,
    ]),
]
