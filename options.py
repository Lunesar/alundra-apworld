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

    Boots stay as separate items unless Split Boots Effects is off.
    A path requires enough upgrades for the in-game grant to reach that tier.
    Short Boots, the Dagger, and Cloth Armor start owned, so Charm Boots is
    three Boots upgrades. An empty slot still takes one more than the tier.
    """
    display_name = "Progressive Items"
    default = 1


class SplitBootsEffects(Toggle):
    """Each pair of boots grants only its own effect.

    Turn this off, with Progressive Items on, converts boots into Boots Upgrades.
    """
    display_name = "Split Boots Effects"
    default = 1


class SkipLastDungeon(Toggle):
    """Open the Lake Shrine gates at new game, so the crests lead straight to Melzas.

    The exterior and interior checks behind the bow, flail, and Spring Bean stay
    in the world either way.
    """
    display_name = "Skip Last Dungeon"
    default = 1


class CrestCount(Range):
    """How many crests are in the item pool.

    The rest are already on their pedestals. Generation chooses which crests
    those are and writes the list into the placement file. The randomizer
    reads that list when it patches the disc.
    """
    display_name = "Crest Count"
    range_start = 0
    range_end = 7
    default = 7


class OriginalGameBalance(Toggle):
    """Use the Japanese enemy balance instead of the Working Designs US changes."""
    display_name = "Original Game Balance"
    default = 1


class MegalithsEnabledOnStart(Toggle):
    """Skip Berue's memory minigame. Each megalith still has to be visited once.

    The logic graph does not model that minigame either way. This only changes
    the flag the patch writes.
    """
    display_name = "Megaliths Enabled On Start"
    default = 1


class KingSnowDeathCount(Range):
    """Deaths required before King Snow gives his item. The logic does not count deaths."""
    display_name = "King Snow Death Count"
    range_start = 0
    range_end = 255
    default = 0


class CasinoWinCount(Range):
    """Wins required on each casino game before its second prize. The logic does not count wins."""
    display_name = "Casino Win Count For Last Reward"
    range_start = 1
    range_end = 4
    default = 1


class StartingHealth(Range):
    """Health given at new game."""
    display_name = "Starting Health"
    range_start = 1
    range_end = 50
    default = 10


class StartingMana(Range):
    """Mana given at new game."""
    display_name = "Starting Mana"
    range_start = 0
    range_end = 4
    default = 0


class StartingGold(Range):
    """Gilders given at new game."""
    display_name = "Starting Gold"
    range_start = 0
    range_end = 9999
    default = 0


class AllowSpoilerLog(Toggle):
    """Let --placement-in write the full hint and spoiler log."""
    display_name = "Allow Spoiler Log"
    default = 1


class GameplayShoulderEquipment(Toggle):
    """During gameplay, L1 and R1 cycle the equipped item and L2 and R2 cycle the equipped weapon.

    Order follows the pause-menu grid: L moves left, R moves right, and the right
    end of a row continues at the left of the next row. Empty slots are skipped.
    Start still opens the pause menu. While paused, L1 and R1 still switch the
    two status screens.
    """
    display_name = "Gameplay Shoulder Equipment"
    default = 1


class FixedItemSources(OptionDict):
    """Locations that always contain one item. Keys are location names, values are item names.

    The locked item is removed from the pool. The default keeps Spirit Wand behind
    the 50 Gilded Falcon trade, matching the randomizer preset.
    """
    display_name = "Fixed Item Sources"
    valid_keys = {source.pretty_name for source in location_sources(GAME_DATA)}
    default = dict(DEFAULT_FIXED_LOCATIONS)


class ItemSourcesWithoutProgression(OptionSet):
    """Locations that will not contain a progression item.

    These match the randomizer preset: the second casino prizes, and Merrick's
    40 and 45 falcon trades.
    """
    display_name = "Item Sources Without Progression"
    valid_keys = {source.pretty_name for source in location_sources(GAME_DATA)}
    default = set(DEFAULT_NON_PROGRESSION_LOCATIONS)


class RestockingShopItems(Choice):
    """What the shelves that restock at Lurvy's and Naomi's sell.

    Full Variety is the default. It shuffles the eight shelves and keeps every
    healing item purchasable. One each of Herbs, Strength Tonic, Strength
    Elixyr, Magic Elixyr, and Wonder Essence is always somewhere on them, in
    any order, at either shop. The other three shelves are filled from the
    item pool. They refuse a progression item. A useful item such as a ring
    can still land on one. A full stack of one of these healing items, sent
    from another game, is sold for gilder. These shelves are where the player
    buys a replacement.

    Vanilla keeps their retail stock, and that stock can be bought again.
    Lurvy sells all five of those items. Naomi sells Herbs, Strength Tonic,
    and Magic Elixyr. Wonder Essence replaces Lurvy's one-time shelf after
    that shelf has been bought twice.

    Randomized fills all eight shelves from the item pool. They are still not
    checks, and they still refuse a precious item, a progression item, and an
    item from another slot.
    The one-time shelves stay checks in every mode. Merrick's trades are checks
    and are not part of this option.
    """
    display_name = "Restocking Shop Items"
    option_vanilla = 0
    option_full_variety = 1
    option_randomized = 2
    default = 1


class Dreamsanity(Toggle):
    """Add the chests inside the eight dream and nightmare dungeons.

    Off is the default. Those chests stay out of the item pool. On adds 39
    chests and watches the 12 vanilla dream keys. The keys stay Key. They are
    checks, and they are not shuffled.

    The dreams cannot be entered yet. The entrances and exits are not patched.
    Turning this on places checks the logic can reach, and a seed can require
    an item that is inside a dream you cannot walk into. Leave this off until
    those warps exist.
    """
    display_name = "Dreamsanity"
    default = 0


class MeiaPuzzlesPresolved(Toggle):
    """Start Meia's Dream with its six puzzles already solved.

    Off is the default. You solve the six puzzles to reach the end of the
    dream. On starts the game with all six solved and their doors open, so
    you can go straight to the Spy the Guy game. You still have to win that
    game to leave.

    This only has an effect while dreamsanity is on. It does not change the
    logic. Both chests are on the hub, and the dream still needs the Merman
    Boots.
    """
    display_name = "Meia Puzzles Presolved"
    default = 0


class Shopsanity(Toggle):
    """Put a one-time purchase in front of every restocking shelf at Naomi's and Lurvy's.

    Off is the default. Those shelves restock from the first visit, and they
    are not checks. On adds seven unique checks: Naomi's Items #1-#3 and
    Lurvy's Items #1-#4. Buying one replaces that shelf with the restocking
    item Restocking Shop Items already placed. Naomi's Item #4, Lurvy's Item
    #5 chain, the Silver Armor display, the armor repair, and Merrick stay
    as they are. The unique shelves can hold any item, including another
    slot's. You cannot buy that unique item again.
    """
    display_name = "Shopsanity"
    default = 0


class ShopHints(Choice):
    """Which checks the client reports to the room when you enter a shop.

    Next is the default. With control inside Naomi's, Lurvy's, or Merrick's,
    the room learns every check on the counter. That is Naomi's Item #4,
    Lurvy's Item #5 until it is bought and then its replacement, or Merrick's
    lowest remaining falcon trade. Shopsanity adds Naomi's Items #1-#3 and
    Lurvy's Items #1-#4 to that counter, and Next reports all of them that
    are still for sale.

    All also reports checks the shop still has that are not on the counter
    yet. Lurvy's Life Vessel replacement waits behind Item #5. Merrick's
    later trades wait behind the lowest remaining one. A shelf that restocks
    is not a check. Lurvy's armor repair is not reported from the shop.

    A check already found is left alone. The report does not spend hint points.
    """
    display_name = "Shop Hints"
    option_all = 0
    option_next = 1
    default = 1


class HintLurvyRepair(Toggle):
    """Report the repaired Ancient Armor when you learn Lurvy's secret.

    Jumping down his chimney sets the secret. The room learns what that
    repair gives. Handing over the Broken Armor is still the check. Off
    leaves the chimney silent.
    """
    display_name = "Hint Lurvy's Repair"
    default = True


@dataclass
class AlundraOptions(PerGameCommonOptions):
    progressive_items: ProgressiveItems
    split_boots_effects: SplitBootsEffects
    skip_last_dungeon: SkipLastDungeon
    crest_count: CrestCount
    original_game_balance: OriginalGameBalance
    megaliths_enabled_on_start: MegalithsEnabledOnStart
    king_snow_death_count: KingSnowDeathCount
    casino_win_count_for_last_reward: CasinoWinCount
    starting_health: StartingHealth
    starting_mana: StartingMana
    starting_gold: StartingGold
    allow_spoiler_log: AllowSpoilerLog
    fixed_item_sources: FixedItemSources
    item_sources_without_progression: ItemSourcesWithoutProgression
    restocking_shop_items: RestockingShopItems
    shopsanity: Shopsanity
    dreamsanity: Dreamsanity
    meia_puzzles_presolved: MeiaPuzzlesPresolved
    shop_hints: ShopHints
    hint_lurvy_repair: HintLurvyRepair
    gameplay_shoulder_equipment: GameplayShoulderEquipment


option_groups = [
    OptionGroup("Logic", [
        ProgressiveItems,
        SplitBootsEffects,
        SkipLastDungeon,
        CrestCount,
        FixedItemSources,
        ItemSourcesWithoutProgression,
        RestockingShopItems,
        Shopsanity,
        Dreamsanity,
    ]),
    OptionGroup("Client", [
        ShopHints,
        HintLurvyRepair,
    ]),
    OptionGroup("Patch", [
        OriginalGameBalance,
        MegalithsEnabledOnStart,
        KingSnowDeathCount,
        CasinoWinCount,
        StartingHealth,
        StartingMana,
        StartingGold,
        AllowSpoilerLog,
        GameplayShoulderEquipment,
        MeiaPuzzlesPresolved,
    ]),
]
