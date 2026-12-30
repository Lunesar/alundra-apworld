# Client memory contract

Address map for the USA 1.1 image. The BizHawk client in this world follows it, and a later client has to follow it too. Players want [setup_en.md](setup_en.md). This file is left out of the apworld.

Addresses below are ones the randomizer already writes, ones those routines load and store, or ones read from save-state RAM. Anything not in that set is **TBD**. Do not fill a TBD by assuming the next field continues the pattern.

Addresses are KSEG0 (the `0x80xxxxxx` the executable uses). In BizHawk's MainRAM domain, drop the top bits: offset = address & `0x001FFFFF` (so `0x801DD334` is MainRAM `0x1DD334`). Multi-byte values are little-endian.

The patcher prepends code and lowers the EXE load address by the same amount, so the function entry points in this document stay at these addresses on a patched image. One built EXE (load address shifted down by `0x1000`) still had `TryIncrease` at `0x8004FBE4`. A client can sanity-check that entry: the first instruction is `addiu sp, sp, -32` (`27 BD FF E0`).

A Multiworld patch also writes a slot block as the first injected blob. It stays at KSEG0 `0x8001F780` (MainRAM `0x1F780`) because later injections are inserted below it. The block is 0x80 bytes. `ALAP` at byte 0, block version u16 `1` at `0x04`, seed u32 at `0x08`, the randomizer version at `0x0C` (16 bytes, NUL-terminated), the apworld version at `0x1C` (16 bytes), and the login name at `0x2C` (64 bytes). The client requires this block, and it requires the randomizer version in the block to be the release named in `randomizer.lock.json`. A vanilla disc has the `TryIncrease` prologue and does not have the block. A block from another randomizer release is left alone.

## Work RAM

`Flag` offsets in `src/constants/flags.hpp` are offsets into one work region. Byte 0 of that region is `0x801D0000`, so flag offset `0xD334` is `0x801DD334`. The new-game patch builds this with `lui` of `0x801E` and a halfword store at the flag offset; that offset is a signed 16-bit displacement, which is why the comments in `game_data.cpp` say `0x1DD403` for offset `0xD403`.

The new-game patch allocates a `0x1000`-byte image of offsets `0xD000`–`0xDFFF` (`0x801DD000`–`0x801DDFFF`) and stores the non-zero flag halfwords. That buffer is not "the memory card save" and it is not all event flags. Inside it, the fields the randomizer actually uses are:

| What | Address | Size |
| --- | --- | --- |
| Save spawn map id | `0x801DD324` | u32, a `map_codes.hpp` id |
| Save spawn X, Y, Z | `0x801DD328`, `0x801DD32C`, `0x801DD330` | u32 each |
| Event-flag bits | `0x801DD334` | 256 bytes (see below) |
| Player stat block | `0x801DD81C` | see below |
| Inventory records | `0x801DD82E` | 128 × 4 bytes |

Map-variant ids (which version of a map is active, not where Alundra is standing) are also u16s in this region. The new-game patch writes these and only these:

| Variant | Address | Value the patch stores |
| --- | --- | --- |
| Overworld C4 (Merrick's shop open) | `0x801DD44C` | `MAP_OVERWORLD_C4_MERRICK_OPEN_VARIANT` (407) |
| Overworld E1 (Nirude) | `0x801DD456` | `0x01B7` (439) |
| Inoa | `0x801DD578` and `0x801DD586` | `MAP_INOA_RANDOMIZER` (241) |
| Jess's house, chest openable | `0x801DD618` | `MAP_JESS_HOUSE_CHEST_OPENABLE` (260) |
| Inoa, blue chest openable | `0x801DD63A` | `MAP_INOA_RANDOMIZER` (241) |

Save states of Wendell's Dream (map 44) were consistent with one u16 per map starting at `0x801DD434`, so entry `i` is at `0x801DD434 + 2*i`. Entry 12 is the C4 variant, entry 162 is Inoa, and entry 242 is Jess's house. The extent of that table is **TBD**.

Two pointers are filled by the inventory init at `0x8004F114` and are the indirection the item routines use:

| Pointer | Address | Points at |
| --- | --- | --- |
| Stat block | `0x80119AE8` | `0x801DD81C` |
| Inventory records | `0x80119AEC` | `0x801DD82E` |

The init writes those constants. A client can use the constants, or read the pointers if it wants to notice a future patch that moves the block.

## Inventory and collected items

There is no separate "collected items" bitfield in work RAM. Owning an item means its quantity halfword is greater than 0. The `0x80` bit in the EXE's second item-info table is only the new-game preset: at the end of new game the loop at `0x80031E40` walks item ids 0..97 in id order, and for each id whose ROM byte has bit `0x80` set it calls `TryIncrease` from `0x80031E5C` (item id in `a0`). On a randomized image with progressive items, that call goes through the progressive hook at `0x8004FBF4` like any other `TryIncrease` call. That ROM byte is not live state. Do not poke it to grant an item.

### Stat block (`0x801DD81C`)

| Offset | Address | Type | What the setters do |
| --- | --- | --- | --- |
| +0 | `0x801DD81C` | s16 | Current HP. Second new-game HP store (`0x8004F3A8`). Clamped to max HP. |
| +2 | `0x801DD81E` | s16 | Max HP. First new-game HP store (`0x8004F2DC`). Values above 50 are stored as 50. |
| +4 | `0x801DD820` | s16 | Current MP. Second new-game MP store (`0x8004F540`). Clamped to max MP. |
| +6 | `0x801DD822` | s16 | Max MP. First new-game MP store (`0x8004F474`). Values above 4 are stored as 4. |
| +8 | `0x801DD824` | s16 | Gilders. New-game gold store (`0x8004F60C`). Values above 9999 are stored as 9999. |
| +10 | `0x801DD826` | s16 | Equipped weapon item id. `0x8004FB28` writes it only for -1 or for ids 1..6. |
| +12 | `0x801DD828` | s16 | Written by `0x8004FB80`, which has no direct callers. Meaning **TBD**. |
| +14 | `0x801DD82A` | u16 | Gilded Falcon pending. `0x8004FDB4` adds to it and caps it at 50, then ORs `0x400` into the word at `0x801DD3E8`. That bit is event `0x05AA`, bit 2 of the byte at `0x801DD3E9`. Merrick's talk tests it before folding pending into the total. |
| +16 | `0x801DD82C` | u16 | Gilded Falcon total. `0x8004FE04` adds pending into this, caps the result at 50, clears pending, and clears `0x05AA`. `GetTotal` at `0x8004FE5C` returns only this halfword. Merrick compares it with 15, 20, 25, 30, 35, 40, 45, 50. The printers at `0x8005620C` and `0x80058BE4` add pending to it. |

`TryIncrease` does not equip anything. New game grants the starting gear and then calls `0x8004FB28` with item id 1 so the dagger is in hand. A client that only increments a weapon's quantity has granted the weapon; it has not equipped it.

### Inventory records (`0x801DD82E`)

128 records, 4 bytes each, item id 0 through 127. Init zeroes both halfwords of all 128. The runtime id limit lives in the u32 at `0x8012E234`, which init sets to 99: `TryIncrease` rejects an id that is negative or `>=` that word. Randomizer item ids (`item_codes.hpp`) stop at `0x59`, which is inside that range. Records 126 and 127 are past that limit. The client stores its received-item count there. See Receiving a remote item.

| Field | Location |
| --- | --- |
| Record for item id `I` | `0x801DD82E + I*4` |
| Quantity (the owned/collected value) | s16 at record + 2, i.e. `0x801DD830 + I*4` |
| Record + 0 | s16, cleared to 0 and not read by the owned check. Meaning **TBD**. |

`GetQuantity` is `0x8004FAC4` (item id in `a0`, returns the s16). `FindOwnedItemOfBestTierForSlot` is `0x8004F810` (slot id in `a0`, slot must be `< 32`, returns an item id or -1). It treats quantity `> 0` as owned.

The boots patch loads a word at the quantity address and tests it as a signed word (`0x801DD898` Long Boots `0x1A`, `0x801DD89C` Merman Boots `0x1B`, `0x801DD8A0` Charm Boots `0x1C`). That matches "quantity > 0" only while the following record's first halfword stays 0, which is what init writes and what the quantity routines leave alone. Clients should read the s16, not the word.

Stack sizes come from the ROM item-info table, not from the save. Table at `0x800BBE50`, 10 bytes per item id, for ids the quantity routine will touch:

| Offset | Type | Meaning |
| --- | --- | --- |
| +0 | u16 | Slot id (`item.json` `"slot"`) |
| +2 | u16 | Bit 0 set: `FindOwned` keeps this item and looks for a higher tier. Bit 0 clear on the first owned item in the slot: it returns that item and stops. A later item replaces the kept one only when its tier is higher. |
| +4 | u16 | Tier |
| +6 | s16 | Max quantity. Herbs is 9, the Key is 99, a normal unique item is 1. |

Items with max quantity 0 (Nothing, item `0x3A`, the gilder pickups, Gilded Falcon, Magic Seed, the two crystals, the three life pickups, Life Vessel) never stick in the inventory array. `TryIncrease` sees quantity 0 equal to max 0 and does not increment. They are granted by the paths in the next section.

## What "give item" means

Two different operations, and they are not interchangeable.

**Inventory write.** Store the s16 quantity at `0x801DD830 + id*4`. That is enough for a normal item whose max is at least 1, and it is what the owned check reads. It does not run the progressive-item hook, does not equip, does not add gilders, and does not move HP or MP. Writing the quantity of an upgrade id (`0x0B` sword upgrade, `0x0C` flail, `0x0D` bow, `0x0F` armor, `0x15`–`0x18` magic, `0x1D` boots) does not turn it into the next real tier.

**The game's give routine.** `TryIncrease` at `0x8004FBE4`, item id in `a0`. If quantity is already equal to the max in the item-info table it returns the current quantity and writes nothing. Otherwise it stores quantity + 1 and returns that. New game grants starting items by calling this, not by writing the s16 itself.

On a randomized image the progressive patch overwrites the two instructions at `0x8004FBF4` with a call that may replace `a0`/`a1` with the next tier before the increment. The entry point stays `0x8004FBE4`. Calling it is how an upgrade id becomes a real sword, flail, bow, armor, spell, or boots. A raw quantity write of the upgrade id skips that, and an owned upgrade row outranks the top real tier in `FindOwned`. The connector cannot enter MIPS, so the client performs that replacement itself and writes the resolved item's quantity. See Receiving a remote item.

`TryIncrease` does not play the chest fanfare. The routine that does, and that also handles the items `TryIncrease` cannot represent, is `GiveItem` at `0x800344D4`. Its only caller (`0x8007EB4C`) passes:

- `a0` = `0x801AC6F8` (a fixed global, not a value loaded from a register)
- `a1` = item id

`GiveItem` then dispatches:

| Item ids | What it actually does |
| --- | --- |
| `0x45`–`0x48` (1 / 5 / 10 / 30 Gilder) | `AddGold` at `0x8004F668` with `a0` = 1, 5, 10, or 30. Adds to the gilders s16 and caps at 9999. No inventory write. |
| `0x49`–`0x4E` (Sluice Key through Zolist Stone) | `TryIncrease` |
| `0x4F` Gilded Falcon | Adds 1 to the pending u16 at `0x801DD82A` and caps that halfword at 50. Then ORs `0x400` into the word at `0x801DD3E8`. The folded total is the u16 at `0x801DD82C`. |
| `0x50` Magic Seed | Adds 1 to max MP (cap 4) and sets current MP to that max, then calls effect routines. |
| `0x51` Small Crystal | Adds 1 to current MP, clamped to max MP, then calls effect routines. |
| `0x52` Large Crystal | Sets current MP to max MP, then calls effect routines. |
| `0x53` Life Vessel | Adds 1 to the u32 at `0x801AC710` and sets the u32 at `0x801AC70C` equal to it, then calls effect routines. |
| `0x54` Dew of Life | Adds 2 to the u32 at `0x801AC70C`, clamped to the u32 at `0x801AC710`. No effect call in this handler. |
| `0x55` Drop of Life | Adds max HP / 4 to the u32 at `0x801AC70C`, at least 1, and clamps to the u32 at `0x801AC710`. Then calls an effect routine. |
| `0x56` Water of Life | Adds max HP / 2 to that current HP, at least 5, and clamps to max. Then calls an effect routine. |
| Any other id, including crests and keys | `TryIncrease` |

The u32 pair at `0x801AC70C` / `0x801AC710` is not the save HP s16 pair at `0x801DD81C` / `0x801DD81E`. Life Vessel does not call the HP setters. How the two pairs stay in sync is **TBD**. Do not poke one and assume the other moved.

For a client that cannot enter MIPS, write the stores above and skip the effect calls. The BizHawk client does that for every id in `item.json`. Which bytes move, and which caps are counted, are in Receiving a remote item.

`GiveItem` itself is the wrong call while a map is loading, because of those effect calls. `TryIncrease`, `AddGold`, and the s16 stores do not call them. They are also what new game uses before any map is running.

## Checked locations (chests and other sources)

A taken source is an event-flag bit, not a byte next to the inventory record. Map scripts turn bits on with opcode `0x05` (`FlagOn`) and test them with `0x30` / `0x31` (`IfFlagOn` / `IfFlagOff`). The same bits are what `flags.hpp` names. `item_source.json` stores that bit index as `eventCode` when the code is known, and omits the key when it is unknown. `eventCode` is the bit index passed to `FlagOn`. It is not a RAM address. `address` and `spriteAddress` are offsets in `DATAS.BIN` where the patch writes the item id. The patcher does not read `eventCode`.

The client watches every source that has `eventCode`, except sources that set `forbidPreciousItems`. Those codes stay in the JSON. The watcher does not read them. They are left out of the world's location list, and after the fill they are left out of the room's check list. The check name is the source pretty name: the JSON `name`, plus ` (vanillaItem)` when a vanilla item is set. The location id is the source `id`.

Dungeon key chests in `item_sources_unused.json` that have an `id` and `eventCode` are watched the same way. They stay out of `item_source.json`, so the patcher does not write them and the fill does not place them. The locked vanilla item is Key or Elevator Key. Speakers do not hint them. Location ids 292–313, and dream key ids 353–364.

dreamsanity adds the dream and nightmare chests. Ids 314–352 are the 39 chests in `item_source.json`. Ids 353–364 are the 12 dream keys in `item_sources_unused.json`. Those keys stay Key. Both sets are locations only while slot data `dreamsanity` is on. The client lists every one of those event codes. A set bit is sent only when that location is still missing. Olen's Nightmare falcon is record `0x4F9F570`. Its collected halfword at `0x4F9F580` is 0 on the retail disc, and the Gilded Falcon is the byte at `0x4F9F582`. `PatchDreamChestFlags` writes `0x0703` into that halfword. `0x0703` is `FLAG_OLENS_NIGHTMARE_FALCON`, bit 3 of flag byte `0xD414`, MainRAM `0x801DD414`, mask `0x08`. The item byte is left for placement. The two Elene's Dream records beside the Meia head that both stored `0x0428` (1064), `0xD67220` and `0xD67234`, are not chests. They are not locations, and `PatchDreamChestFlags` leaves both halfwords on `0x0428`. Bit 5 of flag byte `0xD414` (`0x0705`) is spare again. Bit 6 of that byte is Meia's Life Vessel (`0x0706`) and is left alone. The JSON `address` of an entity chest is the item-id byte at record + 0x12. Map 442's Life Vessel, record `0x5FF7AA4`, is not a check.

The watcher sends the set bits only when `gameplay_ready` is true, the same gate as a remote grant: the HUD flag is on, the loaded map matches the requested map, no menu or text word is set, and the HP, MP, gilder, and stack fields are a live game. The flag array is work RAM. It can hold bits from before new-game setup clears it. A watch while that gate is closed sends nothing, and the same bits are reported on the first ready watch if they are still set.

A chest that lives in a map entity record stores its collected event code in the u16 at record + 0x10, and the item id in the byte at record + 0x12. That byte is the source `address` only for those entity chests. A shop slot stores the item id as the argument byte of opcode `0x82`. That byte is the source `address`. The two bytes before it are not a flag. Merrick trades and NPC gifts also store an item id in script bytes, and the two bytes before that id are not a flag. Code 0, and any code whose low 15 bits are `>= 0x800`, is omitted. A code shared by two sources that can be collected separately is omitted. On the retail disc, a source whose entity records carry two different codes is omitted too. The two Overworld C4 chests below are the exception: the randomizer patch makes the loaded record use one code, and that code is what `item_source.json` stores. Jess's blue chest is one exception: one opening sets one bit after both gives, and both sources store that code. Miming's reward scene is the other: `0x0510` is set after the Topaz give and before the Aqua Cape give, and ids 247 and 248 both store that code.

Watched locations are the `eventCode` fields in `item_source.json`, except sources that set `forbidPreciousItems`, plus vanilla dungeon key checks 292–313 and dream key checks 353–364. Fairy Pond chests 139–145 are watched. Their event codes are 959, 957, 950, 954, 955, 956, and 952. Vanilla map 161 entity 6, record `0x24A57B4`, stores collected halfword 0 at `0x24A57C4` and the Fiend Blade at contents byte `0x24A57C6`. `maybegetcontents` at `0x80033154` copies that halfword to entity+0x40 and treats 0 as no collected bit, so the chest would be full again on a later visit. The open path at `0x8007EB5C` loads parent+0x40 and calls `FlagOn` `0x80033240`, which returns immediately when the flag is 0. `PatchFairyPond` writes `0x03B8` into that halfword before item placement. Opening the chest sets the bit. A later visit sees the chest empty. `0x03B8` is 952, bit 0 of flag byte `0x77`, MainRAM `0x801DD3AB`, mask `0x01`. New game clears the flag array and does not set this bit. No DATAS script reads or writes it. `PatchFairyPond` skips that `FlagOn` with `Goto +3` (`02 03 00`), which lands on the `End` at `0x24A56B9`. Opcode `0x01` returns an advance of 0 and would leave the scene stuck on that byte. Map 158 B[4], the entrance pad at tiles (5,54)-(6,55), is the only way out. Its `WaitUntilFlagOn 0x03A3` is the same `Goto +3`, so the following `ChangeMap` to map 7 runs whenever the pad is stepped on, including before Stenia's scene. Vanilla lands at (2, 29), the middle of the whirlpool tiles x=1-3, y=28-30, and map 7 B[3] sends anyone standing there back into the pond. The landing is now (2, 27), the walkable tile north of that block. Maps 158, 159, and 160 still wait on `0x03A3` before they spawn the blocks, and map 7 B[3] still removes the whirlpool only when `0x03A3` is on. The seal bit stays clear, so the blocks never spawn and the whirlpool stays. The whirlpool's `ChangeMap` used to land on the pad at (5, 55). An always-live pad would warp that spawn straight back out, so the entry tile is (5, 53), the floor just north of the pad. Tarn's Manor table (id 129) is event code 953 (`0x03B9`, `FLAG_TARNS_MANOR_TABLE`, bit 1 of `0x801DD3AB`, mask `0x02`). Map 117 B[1] gives the item with opcode `0x82` at `0x1BA572F`. The argument at `0x1BA5730` is the source address. `PatchTarnManor` sets `0x03B9` when that give succeeds, and a later visit does not activate the sprite. Story flag `0x006C` still gates the follow-up and is not the check. New game does not set `0x03B9`.

Jess's blue chest is map 260 script C[8], entry `0x3AEAB6C`. The chest entity's collected flag is 0. The script consumes the Small Key, gives Jess's Letter with `0x82` at `0x3AEAB90` (id 2), gives the Broken Armor with `0x82` at `0x3AEABD1` (id 3), then sets `FlagOn 0x0046` at `0x3AEABEC`. No branch sits between the two gives. A walk from the script entries finds that one `FlagOn`, and no script tests the bit. New game does not set it. `0x0046` is 70, bit 6 of flag byte `0x08`, MainRAM `0x801DD33C`, mask `0x40`. Ids 2 and 3 both store 70. `checked_locations` appends both location ids when the bit is on, and the watcher sends that list. The same script also sets `0x00DB`. New game already sets that bit as `FLAG_CHANGE_SIGN_TO_CLIFFS_OF_MADNESS` (`Flag(0xD34F, 3)`), and map 274 clears it while advancing Inoa. `PatchAdaptBlueChest` still runs both gives and the `FlagOn`. Its first skip is the HUD `FlagOff` at `0x3AEABEF`.

The falling Diamond Crest (id 253) is sent when Zorgia is beaten. Map 432 script B[1], entry `0x5D7372C`, gives the crest with `0x82` at `0x5D73781`, then the scene warps to map 321. Map 321 script B[1] sets `FlagOn 0x03D0` at `0x477A804` after the fight. That is the check. `0x03D0` is 976, bit 0 of flag byte `0x7A`, MainRAM `0x801DD3AE`, mask `0x01`. Id 253 stores 976. New game does not set it. The stone is earlier: map 432 script C[1] sets `FlagOn 0x03CF` (975) at `0x5D7388E` when it gives Zolist's Stone. Id 253 does not store 975.

Miming's boss reward is map 17 script B[20], entry `0x5477D0`. Map 439 runs the same script. The scene takes control, gives the Topaz Crest with `0x82` at `0x54791C` (id 247), sets `FlagOn 0x0510` at `0x54784F`, plays text 163, then gives the Aqua Cape with `0x82` at `0x547935` (id 248). Map 439 gives the Topaz at `0x5F3C928`, sets the same bit at `0x5F3C85B`, and gives the cape at `0x5F3C941`. No branch sits between the flag and the cape give. Control returns at `0x5478E4`, after the cape and the gilder. `0x0510` is 1296, bit 0 of flag byte `0xA2`, MainRAM `0x801DD3D6`, mask `0x01`. Ids 247 and 248 both store 1296. The bit turns on during text 163. The watcher reports both locations once gameplay is ready. The scene sets `0x00DA` later, after the cape. Jess's chest clears `0x00DA`. `PatchNeutralizeMapVariantChanges` writes opcode `0xC5` over the `SetMapVariant` at `0x5478DA` and `0x5F3C8E6` and leaves the `FlagOn 0x0510` in place.

Overworld C4 left coast (id 33) and the forest chest near the right border (id 36) disagree on the retail disc. Map 12, the closed shop, stores `0x06D6` (Magic Elixyr, x `0x0D`) and `0x06D7` (Strength Elixyr, x `0x5F`). Map 407, the open shop, stores `0x0540` (Strength Tonic, x `0x0C`) and `0x0542` (Magic Elixyr, x `0x5E`). `PatchFixMapInconsistencies` runs before item placement and copies the map 12 flag, position, and vanilla item onto the map 407 records: `set_word(0x584D6C8, 0xD606)` and `set_word(0x584D6B4, 0xD706)`. `set_word` writes the high byte first, so the stored bytes are `D6 06` and `D7 06`, little-endian flags `0x06D6` and `0x06D7`. New game writes 407 into the halfword at `0x801DD44C`, so the square loads map 407. The chest routine sets the flag in that loaded record. The client watches `0x06D6` (1750) and `0x06D7` (1751). New game does not set either bit. Neither bit is named in `flags.hpp`. No `FlagOn` of either code (`05 D6 06` or `05 D7 06`) exists in `DATAS.BIN`.

A one-time shop purchase sets its flag with opcode `0x05` on the path that has already taken the gilder and called `0x82`. The same script tests that bit, so the shelf does not come back. The client watches the bit the same way it watches a chest. New game does not set these bits. None of them is named in `flags.hpp`.

| Source | Id | Map script | FlagOn | When it is set |
| --- | --- | --- | --- | --- |
| Lurvy's Shop: Item #5 (Leather Armor) | 266 | 398 B[5] | `0x03F1` | `0x82` returned success. The script begins with `IfFlagOn 0x03F1` and does not offer the item when the bit is set. |
| Lurvy's Shop: Item #5 replacement when bought once (Life Vessel) | 267 | 398 B[6] | `0x0454` | After the gilder is taken and `0x82` runs. The script does not test `0x82`'s result. Offered only when `0x03F1` is on and `0x0454` is off. |
| Naomi's Shop: Item #4 (Life Vessel) | 273 | 258 B[5] | `0x02C4` | After the gilder is taken and `0x82` runs. The script does not test `0x82`'s result. Script B[1] activates the shelf entity only while the bit is off. Shop variants 298 and 302 set the same bit on their own purchase. The randomizer keeps Inoa on map 241, whose shop door is 258, and neutralizes later Inoa variant changes. |
| Lurvy's Shop: Item obtained after repairing Broken Armor (Ancient Armor) | 269 | 398 C[2] | `0x0455` | After `UseItem` consumes Broken Armor (item `0x21`) and `0x82` gives the repaired item (item `0x13`). Nothing else in `DATAS.BIN` reads or writes this bit. |

King Snow and the three casino second rewards set a normal flag in the script that calls `0x82`. New game does not set these bits. A walk from each script entry finds one `FlagOn` of each bit.

King Snow is map 7 script B[10]. Opcode `0xC2` at `0x29B4BC` compares the death count with the next byte (`0x14`, 20). `PatchSetKingSnowDeathCount` writes that byte at `0x29B4BD`. When the test fails, `Goto` at `0x29B4F7` lands at `0x29B550`, past the reward. When it passes, `0x82` at `0x29B52F` gives the item and `FlagOn 0x06FB` at `0x29B54B` follows. Nothing else reads or writes `0x06FB`.

Each casino script skips the give when its reward bit is already on, sets that bit, then calls `0x82`. The win-count test just above that `FlagOn` is a different bit. `PatchSetCasinoWinCount` rewrites the win-count halfword and leaves the reward `FlagOn` in place. `flags.hpp` names `0x0616` `FLAG_CASINO_SHOOTING_RANGE_BANNED` and `0x0622` `FLAG_CASINO_SLIME_BANNED`. `0x061C` is the next bit after the Wheel of Fortune chest flag `0x061B`.

| Source | Id | Map script | FlagOn | Give |
| --- | --- | --- | --- | --- |
| Overworld B3: King Snow reward for dying a specified amount of times (Legend Sword) | 55 | 7 B[10] | `0x06FB` | `0x82` at `0x29B52F`, then `FlagOn` at `0x29B54B` |
| Riverside Casino: 'Wheel of Fortune' second reward (Gilded Falcon) | 57 | 474 B[10] | `0x061C` | `FlagOn` at `0x65FD0B4`, then `0x82` at `0x65FD0C0`. Win test is `0x061A` at `0x65FD0AF`. |
| Riverside Casino: 'Hit Your Mark' second reward (Gilded Falcon) | 59 | 473 B[9] | `0x0616` | `FlagOn` at `0x65C7A72`, then `0x82` at `0x65C7A7F`. Win test is `0x0614` at `0x65C7A6D`. |
| Riverside Casino: 'Slime Smash' second reward (Gilded Falcon) | 61 | 472 B[10] | `0x0622` | `FlagOn` at `0x65978EC`, then `0x82` at `0x65978F8`. Win test is `0x0620` at `0x65978E7`. |

Restocking shelves set no bit in the 2048-flag array. Lurvy items 1–4 (ids 262–265), Lurvy's third Item #5 (Wonder Essence, id 268), and Naomi items 1–3 (ids 270–272) only toggle flags whose bit 15 is set (`0x8384` on map 398, `0x81F4` on map 258). Bit 15 selects the array at `0x801E6378`, and the script clears the bit before it returns control. There is no event code to store, so those sources stay out of the watch table.

A ready watch scouts shop checks from the loaded map id at `0x801F5358`. Map 398 scouts ids 266 and 267. Map 258 scouts id 273. Map 134 scouts ids 254–261, in that order. Slot data `shop_hints` is `all` or `next`. `all` scouts every one of those whose purchase bit is clear. `next` scouts every check still on the counter. shopsanity, slot data `shopsanity`, adds ids 365–367 on map 258 and 368–371 on map 398 to that counter. The unique sale sets `0x02C1`–`0x02C3` at Naomi and `0x0448`–`0x044B` at Lurvy. Id 269 is the repair and is not scouted from the shop doorway. The packet is `LocationScouts` with `create_as_hint` 2. A set purchase bit, or a location the server already has checked, is left out. A flag byte missing from the read sends nothing.

The chimney secret is event code `0x067F`, `Flag(0xD403, 7)`, bit 7 of MainRAM `0x801DD403`, mask `0x80`. Map 398 script C[2] tests tile (6, 12) at z=4. The first landing, while the bit is clear, plays the secret and sets `FlagOn 0x067F` at `0x56BFE07`. A later landing does not set it again. New game sets bit 6 of that byte (`FLAG_HUD_ALLOWED`, `0x40`) and leaves bit 7 clear. No other script writes `0x067F`. The same script's repair talk branches on the bit: clear asks for gilder, set thanks you for keeping the secret and skips the charge at `0x56BFEEC`. The give still sets `0x0455`, which is the check. Slot data `hint_lurvy_repair` defaults to true. A ready watch scouts id 269 while `0x067F` is set and `0x0455` is clear. False sends nothing.

Slot data `speaker_hints` is the spoken rows without the sentence. Each row is `speaker` and `location`. An unknown-place row also has `player`, the other slot. A ready watch sends when that speaker's line bit is set. A local check is `LocationScouts` with `create_as_hint` 2, and only while the location is still missing. An unknown-place check is `CreateHints` with `player` set to that slot and `locations` set to their location id. Neither spends hint points. Jess has no line bit. While this client is connected, an NPC text word at `0x80107570` or `0x801076C0` on map 260 latches his row. A later watch sends it once gameplay is ready and the loaded map is still 260, using those same packets. Closing the client clears the latch, and the next connection waits for another conversation. Opening the blue chest warps to map 242 before control returns, and that map change clears the latch. Checking the chest with no Small Key ends on map 260 after its refusal text, so that conversation sends the hint too. A local check that is already found is remembered and sends nothing. The other speakers:

| Speaker | Event code | Where the bit is set |
| --- | --- | --- |
| Lars | `0x015C` | Map 25, the retail `FlagOn` after the line. |
| Jeal | `0x0303` | Map 84 and map 411, the retail `FlagOn` after the line. String 59 is written on both. |
| Miming | `0x0053` | Maps 17 and 439, spliced in after the line. String 37 is written on both. |
| Vul | `0x06A1` | Map 76, the retail `FlagOn` after the line and before the chest. |
| Wilda | `0x0054` | Map 325, in place of the 30-frame wait after the line. |
| Uma | `0x0372` | Map 95, the retail `FlagOn` after the line. The same bit is her chest, which opens in that scene. |
| Zazan (Coal Mine) | `0x0055` | Map 329, spliced in after the line. |
| Priest | `0x0056` | Map 30, spliced in after the box closes, in place of the two 20-frame pauses. `PlayMusic` stays. |
| Stenia | `0x0057` | Map 161, in the three bytes that used to set `0x03A3`. `0x03A3` stays clear. |
| Zazan (Great Tree) | `0x0645` | Map 154, the retail `FlagOn` after the spawned enemies are gone. String 48 is written on maps 153 and 154. |
| Nava | `0x0059` | Map 432. B[2] sets it before the warp home. C[1] sets it after the post-diamond speech, before that warp. The interact script at `0x5D73940` stays. |

Map 394 B[2] sets one bit when that Riverside bar prize sign's text is dismissed: `0x005A` Slime Smash, `0x005B` Hit Your Mark, `0x005C` Wheel of Fortune. A ready watch scouts that sign's two prize locations, chest then second reward, with `LocationScouts` and `create_as_hint` 2. A prize already found is left out. The exit sign does not set a bit. A connect clears the signs this client has already handled.

A Merrick trade sets its flag in the trade script he spawns, on map 134. Talk script C[1], and C[2] once a trade is already underway, spawns one trade entity and then sets latch `0x8065`. The trade script waits for that latch, calls `FlagOn` for its own bit, plays text 145, and calls `0x82`. The `FlagOn` runs before `0x82`, and the script does not test `0x82`'s result. `0x8065` has bit 15 set, so it lives in the array at `0x801E6378`. The trade script clears it after the give, and other maps use the same latch. It does not name a trade.

The eight bits are `Flag(0xD3E7, 1)` through `Flag(0xD3E7, 7)`, then `Flag(0xD3E8, 0)`. New game does not set them. The new-game Merrick bits are `0x0596`, `0x0597`, `0x0598`, and `0x05A9`. None of the trade bits is named in `flags.hpp`. A walk that starts at each script entry finds each `FlagOn` in exactly one script, the trade script below. `0x059A`, `0x059C`, `0x059E`, and `0x059F` are also tested by B[2], B[3], B[4], and B[1]. Those scripts activate a prop for a later talk and do not give the item again. `0x05A0` is also tested by C[1] and C[2]: when it is on, Merrick uses the finished dialog (text 150) and offers no further trade.

`0x05A1` through `0x05A7` choose which trade entity to spawn. Map scripts only test them, and only on map 134. The completion bits are the eight codes in the table.

A linear walk of a code blob reports `FlagOn 0x05A0` at map 49 address `0xC15FE3`. That halfword is C[19]'s script offset. The C table base there is `0xC15F74`, and `0xC15F74 + 0x05A0` is the script. The same halfword runs sit in other maps' script tables. A walk from each script entry reaches `FlagOn` for these eight codes only in the map 134 trade scripts.

| Source | Id | Map script | FlagOn |
| --- | --- | --- | --- |
| Merrick's Shop: Item traded for 15 Gilded Falcons (Life Vessel) | 254 | 134 C[4] | `0x0599` |
| Merrick's Shop: Item traded for 20 Gilded Falcons (Olga's Ring) | 255 | 134 C[5] | `0x059A` |
| Merrick's Shop: Item traded for 25 Gilded Falcons (Life Vessel) | 256 | 134 C[9] | `0x059B` |
| Merrick's Shop: Item traded for 30 Gilded Falcons (Silver Armlet) | 257 | 134 C[6] | `0x059C` |
| Merrick's Shop: Item traded for 35 Gilded Falcons (Life Vessel) | 258 | 134 C[10] | `0x059D` |
| Merrick's Shop: Item traded for 40 Gilded Falcons (Recovery Ring) | 259 | 134 C[7] | `0x059E` |
| Merrick's Shop: Item traded for 45 Gilded Falcons (Life Vessel) | 260 | 134 C[11] | `0x059F` |
| Merrick's Shop: Item traded for 50 Gilded Falcons (Spirit Wand) | 261 | 134 C[8] | `0x05A0` |

### Event-flag encoding

Bits are packed little-endian at `0x801DD334`. The script event code, which is `Flag::event_code()`, is the bit index:

```
event_code = ((flag_offset - 0xD334) << 3) + bit
byte       = 0x801DD334 + (event_code >> 3)
mask       = 1 << (event_code & 7)
```

`FLAG_CASINO_ROULETTE_2_WINS` is declared as bit 8 of offset `0xD3F6`. That is the same bit as `FLAG_CASINO_ROULETTE_3_WINS` (bit 0 of `0xD3F7`, event code `0x0618`). They are one flag, not two.

The flag reader at `0x80033154` ignores a code whose low 15 bits are `>= 2048`, so the array it indexes is 2048 bits: `0x801DD334` through `0x801DD433` inclusive. A code with bit 15 set uses a different array at `0x801E6378` instead. Nothing in `flags.hpp` sets that bit. Leave that array alone.

```
temporary byte = 0x801E6378 + ((event_code & 0x7FFF) >> 3)
temporary mask = 1 << (event_code & 7)
```

Codes `0x8xxx` are temporary per-map flags. Scripts use them to signal between actors in a scene, and they are cleared when the map is left. For example, the vanilla Zane scene on map 363 sets `0x8006` to start the engine, and leaving the map clears it. A neighboring bit is a different flag: `0x0661` and `0x0667` are bits 1 and 7 of the same byte, `0x801DD400`, masks `0x02` and `0x80`. Change one flag by its mask only.

### Spare persistent event codes

A code from `1` through `0x7FF` is spare when a walk of every map script finds no flag operand for it, no entity record stores it in the collected halfword at record + 0x10, `flags.hpp` does not name it, and `item_source.json` does not store it. The walk advances by the size of each script opcode. A matching byte pair in the middle of another instruction does not count. New game does not set these codes. `0x03B8` was in this set and is now `FLAG_FAIRY_POND_REWARD_CHEST`. `0x03B9` is now `FLAG_TARNS_MANOR_TABLE`. `0x0703` is `FLAG_OLENS_NIGHTMARE_FALCON`. `0x0705` is spare. `0x0053` through `0x0057` and `0x0059` are the speaker line bits above. `0x0058` is still spare. `0x005A`, `0x005B`, and `0x005C` are the Riverside bar prize signs. `0x02C1`–`0x02C3` and `0x0448`–`0x044B` are now the shopsanity unique purchases. `0x0667` and `0x066A`–`0x066D` are now the dream boss bits. `0x066E`–`0x066F` are still spare.

630 codes remain:

`0x0012`, `0x0014`, `0x002B`–`0x002C`, `0x002E`–`0x002F`, `0x0031`, `0x0040`–`0x0043`, `0x0050`–`0x0051`, `0x0058`, `0x005D`–`0x0066`, `0x0069`, `0x006B`, `0x0076`, `0x007C`–`0x007D`, `0x008C`–`0x009B`, `0x009D`–`0x00B8`, `0x00BA`–`0x00C3`, `0x00C5`–`0x00C7`, `0x00E2`–`0x00E4`, `0x0103`, `0x0107`–`0x010B`, `0x010D`, `0x011A`, `0x011F`, `0x0136`–`0x014A`, `0x014D`–`0x014E`, `0x0175`–`0x0185`, `0x019F`–`0x01A0`, `0x01A2`, `0x01AC`–`0x01B9`, `0x01BE`, `0x01E6`–`0x01E9`, `0x01F3`, `0x01FE`–`0x0207`, `0x0230`, `0x0238`, `0x0247`, `0x024B`–`0x024E`, `0x025D`, `0x0264`, `0x026B`, `0x027C`, `0x028E`, `0x0295`, `0x02B8`–`0x02BB`, `0x02C5`, `0x02CC`–`0x02CF`, `0x02ED`, `0x02FA`, `0x02FD`–`0x02FE`, `0x0301`, `0x0308`–`0x0309`, `0x030B`, `0x0324`, `0x0339`–`0x033A`, `0x0368`–`0x036F`, `0x0375`, `0x037C`–`0x0383`, `0x0386`, `0x038B`, `0x0392`, `0x0394`–`0x0395`, `0x0399`–`0x039A`, `0x039D`–`0x03A1`, `0x03A7`–`0x03AB`, `0x03D2`–`0x03D3`, `0x03E8`, `0x0421`, `0x043F`–`0x0441`, `0x0450`, `0x047F`, `0x0481`–`0x0482`, `0x048B`–`0x048C`, `0x0491`–`0x049B`, `0x04A2`–`0x04A5`, `0x04AF`, `0x04B9`, `0x04BB`–`0x04C3`, `0x04DF`, `0x04FB`–`0x04FF`, `0x050D`, `0x0511`–`0x0513`, `0x0515`–`0x0518`, `0x0521`–`0x0527`, `0x0529`–`0x052F`, `0x0531`–`0x0533`, `0x0535`–`0x053B`, `0x053D`–`0x053E`, `0x0549`–`0x054A`, `0x0551`–`0x0553`, `0x0555`–`0x0557`, `0x0559`–`0x055F`, `0x0561`–`0x0567`, `0x0569`, `0x0571`, `0x057F`, `0x0581`, `0x0589`–`0x058B`, `0x05B1`–`0x05B3`, `0x05B9`–`0x05BD`, `0x05BF`–`0x05C7`, `0x05CB`–`0x05CF`, `0x05D1`, `0x05DA`–`0x05DB`, `0x05DD`–`0x05DF`, `0x05E1`–`0x05E3`, `0x05E5`, `0x05EA`–`0x05EB`, `0x05ED`–`0x05EF`, `0x05FF`, `0x0601`–`0x0603`, `0x0609`–`0x060D`, `0x0623`, `0x0635`, `0x066E`–`0x066F`, `0x0671`, `0x06B3`, `0x06B7`, `0x06E2`–`0x06E3`, `0x06F2`–`0x06F3`, `0x0707`, `0x070D`–`0x070F`, `0x0713`, `0x0718`–`0x071B`, `0x071F`, `0x0721`–`0x0723`, `0x0725`–`0x072F`, `0x0731`–`0x0737`, `0x0739`–`0x07CF`, `0x07D1`–`0x07E3`, `0x07E5`–`0x07FE`.

Map 159 uses `0x03B7` (`IfFlagOff` at `0x242ED8C`, `WaitUntilFlagOn` at `0x242F374`, `FlagOn` at `0x242F3C8`). `0x03B8` is the reward chest and `0x03B9` is the Tarn's Manor table. The other bits of flag byte `0xD3AB` are already used.

| Event code | Decimal | Byte | Bit | Mask | Declaration |
| --- | --- | --- | --- | --- | --- |
| `0x0392` | 914 | `0x801DD3A6` | 2 | `0x04` | `Flag(0xD3A6, 2)` |
| `0x0394` | 916 | `0x801DD3A6` | 4 | `0x10` | `Flag(0xD3A6, 4)` |
| `0x0395` | 917 | `0x801DD3A6` | 5 | `0x20` | `Flag(0xD3A6, 5)` |
| `0x0399` | 921 | `0x801DD3A7` | 1 | `0x02` | `Flag(0xD3A7, 1)` |
| `0x039A` | 922 | `0x801DD3A7` | 2 | `0x04` | `Flag(0xD3A7, 2)` |
| `0x039D` | 925 | `0x801DD3A7` | 5 | `0x20` | `Flag(0xD3A7, 5)` |
| `0x039E` | 926 | `0x801DD3A7` | 6 | `0x40` | `Flag(0xD3A7, 6)` |
| `0x039F` | 927 | `0x801DD3A7` | 7 | `0x80` | `Flag(0xD3A7, 7)` |
| `0x03A0` | 928 | `0x801DD3A8` | 0 | `0x01` | `Flag(0xD3A8, 0)` |
| `0x03A1` | 929 | `0x801DD3A8` | 1 | `0x02` | `Flag(0xD3A8, 1)` |
| `0x03A7` | 935 | `0x801DD3A8` | 7 | `0x80` | `Flag(0xD3A8, 7)` |
| `0x03A8` | 936 | `0x801DD3A9` | 0 | `0x01` | `Flag(0xD3A9, 0)` |
| `0x03A9` | 937 | `0x801DD3A9` | 1 | `0x02` | `Flag(0xD3A9, 1)` |
| `0x03AA` | 938 | `0x801DD3A9` | 2 | `0x04` | `Flag(0xD3A9, 2)` |
| `0x03AB` | 939 | `0x801DD3A9` | 3 | `0x08` | `Flag(0xD3A9, 3)` |

Decimal is the value `item_source.json` stores as `eventCode`.

Named flags, in the order `flags.hpp` declares them. "Set on new game" covers every starting flag the randomizer writes: `GameData::init_starting_flags` and `PatchRemoveCutscenes` are unconditional ("yes"), and `GameData::apply_options` and `PatchDreams` add flags only for the options named in the row. These flags are written only when a new game starts. An existing save or save state does not get them.

| Flag | Byte | Bit | Event code | Set on new game |
| --- | --- | --- | --- | --- |
| `FLAG_HUD_ALLOWED` | `0x801DD403` | 6 | `0x067E` | yes |
| `FLAG_NAOMI_SHOP_1_UNIQUE` | `0x801DD38C` | 1 | `0x02C1` | no. Mask `0x02`. shopsanity unique purchase, Naomi's Shop Item #1 (map 258, location 365). `PatchShopsanity` sets it after the sale. |
| `FLAG_NAOMI_SHOP_2_UNIQUE` | `0x801DD38C` | 2 | `0x02C2` | no. Mask `0x04`. shopsanity unique purchase, Naomi's Shop Item #2 (map 258, location 366). `PatchShopsanity` sets it after the sale. |
| `FLAG_NAOMI_SHOP_3_UNIQUE` | `0x801DD38C` | 3 | `0x02C3` | no. Mask `0x08`. shopsanity unique purchase, Naomi's Shop Item #3 (map 258, location 367). `PatchShopsanity` sets it after the sale. |
| `FLAG_LURVY_SHOP_1_UNIQUE` | `0x801DD3BD` | 0 | `0x0448` | no. Mask `0x01`. shopsanity unique purchase, Lurvy's Shop Item #1 (map 398, location 368). `PatchShopsanity` sets it after the sale. |
| `FLAG_LURVY_SHOP_2_UNIQUE` | `0x801DD3BD` | 1 | `0x0449` | no. Mask `0x02`. shopsanity unique purchase, Lurvy's Shop Item #2 (map 398, location 369). `PatchShopsanity` sets it after the sale. |
| `FLAG_LURVY_SHOP_3_UNIQUE` | `0x801DD3BD` | 2 | `0x044A` | no. Mask `0x04`. shopsanity unique purchase, Lurvy's Shop Item #3 (map 398, location 370). `PatchShopsanity` sets it after the sale. |
| `FLAG_LURVY_SHOP_4_UNIQUE` | `0x801DD3BD` | 3 | `0x044B` | no. Mask `0x08`. shopsanity unique purchase, Lurvy's Shop Item #4 (map 398, location 371). `PatchShopsanity` sets it after the sale. |
| `FLAG_SEPTIMUS_WAKE_UP_TALKING_ABOUT_RONAN` | `0x801DD358` | 0 | `0x0120` | yes |
| `FLAG_SYBILL_HOLY_SWORD_VISION_1` | `0x801DD3F3` | 6 | `0x05FE` | yes |
| `FLAG_SYBILL_HOLY_SWORD_VISION_2` | `0x801DD3F3` | 5 | `0x05FD` | yes |
| `FLAG_UNDERGROUND_WATERWAY_OPENED` | `0x801DD370` | 4 | `0x01E4` | yes |
| `FLAG_REMOVED_TREE_TO_CLIFFS_OF_MADNESS` | `0x801DD35F` | 5 | `0x015D` | yes |
| `FLAG_CHANGE_SIGN_TO_CLIFFS_OF_MADNESS` | `0x801DD34F` | 3 | `0x00DB` | yes |
| `FLAG_CAN_ACTIVATE_MEGALITHS` | `0x801DD3E6` | 0 | `0x0590` | only if megaliths start on |
| `FLAG_LEARNED_ABOUT_MERRICK_WANTING_FALCONS` | `0x801DD3E6` | 6 | `0x0596` | yes |
| `FLAG_TALKED_WITH_MERRICK` | `0x801DD3E6` | 7 | `0x0597` | yes |
| `FLAG_TALKED_WITH_MERRICK_ABOUT_FALCONS` | `0x801DD3E7` | 0 | `0x0598` | yes |
| `FLAG_ACCEPTED_MERRICK_DEAL_ABOUT_FALCONS` | `0x801DD3E9` | 1 | `0x05A9` | yes |
| `FLAG_OPENED_LAKE_SHRINE_EXTERIOR_MAIN_GATE` | `0x801DD3B2` | 7 | `0x03F7` | only if the last dungeon is skipped |
| `FLAG_LAKE_SHRINE_EXTERIOR_RIGHT_GARDEN_BUTTON` | `0x801DD3C1` | 7 | `0x046F` | only if the last dungeon is skipped |
| `FLAG_LAKE_SHRINE_EXTERIOR_LEFT_GARDEN_BUTTON` | `0x801DD3C2` | 0 | `0x0470` | only if the last dungeon is skipped |
| `FLAG_LAKE_SHRINE_EXTERIOR_GARDEN_MIDDLE_GATE` | `0x801DD3C2` | 6 | `0x0476` | only if the last dungeon is skipped |
| `FLAG_LAKE_SHRINE_INTERIOR_MELZAS_INTRO_CUTSCENE_1` | `0x801DD3B3` | 2 | `0x03FA` | only if the last dungeon is skipped |
| `FLAG_LAKE_SHRINE_INTERIOR_MELZAS_INTRO_CUTSCENE_2` | `0x801DD3B3` | 3 | `0x03FB` | only if the last dungeon is skipped |
| `FLAG_LAKE_SHRINE_NW_SEAL_BROKEN` | `0x801DD3B3` | 4 | `0x03FC` | only if the last dungeon is skipped |
| `FLAG_LAKE_SHRINE_W_SEAL_BROKEN` | `0x801DD3B3` | 5 | `0x03FD` | only if the last dungeon is skipped |
| `FLAG_LAKE_SHRINE_SW_SEAL_BROKEN` | `0x801DD3B3` | 6 | `0x03FE` | only if the last dungeon is skipped |
| `FLAG_LAKE_SHRINE_SE_SEAL_BROKEN` | `0x801DD3B3` | 7 | `0x03FF` | only if the last dungeon is skipped |
| `FLAG_LAKE_SHRINE_E_SEAL_BROKEN` | `0x801DD3B4` | 0 | `0x0400` | only if the last dungeon is skipped |
| `FLAG_LAKE_SHRINE_NE_SEAL_BROKEN` | `0x801DD3B4` | 1 | `0x0401` | only if the last dungeon is skipped |
| `FLAG_CAN_ENTER_LARS_CRYPT` | `0x801DD351` | 0 | `0x00E8` | no |
| `FLAG_OTHER_FLOWERS_ARE_IN_GRAVEYARD` | `0x801DD34D` | 7 | `0x00CF` | yes |
| `FLAG_CAN_PUT_FLOWERS_IN_GRAVEYARD` | `0x801DD351` | 1 | `0x00E9` | no |
| `FLAG_CAN_EXIT_LARS_CRYPT` | `0x801DD34E` | 0 | `0x00D0` | yes |
| `FLAG_MAGYSCAR_WALL_IS_CRACKED` | `0x801DD357` | 5 | `0x011D` | yes |
| `FLAG_MAGYSCAR_BOSS_BEATEN` | `0x801DD34E` | 7 | `0x00D7` | no |
| `FLAG_POST_MAGYSCAR_STORY` | `0x801DD38D` | 0 | `0x02C8` | no |
| `FLAG_COAL_MINE_BOSS_BEATEN` | `0x801DD395` | 5 | `0x030D` | no |
| `FLAG_NIRUDE_IS_BROKEN` | `0x801DD34F` | 5 | `0x00DD` | no |
| `FLAG_TORLA_GEYSERS_ACTIVE` | `0x801DD37A` | 3 | `0x0233` | yes |
| `FLAG_NIRUDE_STATUES_VULNERABLE` | `0x801DD3CC` | 6 | `0x04C6` | no. Do not set this at new game; it is the statues' one-shot wake-up. |
| `FLAG_SAW_NIRUDE_STATUES_ACTIVATION_CUTSCENE` | `0x801DD3D0` | 0 | `0x04E0` | no |
| `FLAG_NIRUDE_SAW_TOP_LEFT_CUTSCENE` | `0x801DD3CE` | 6 | `0x04D6` | no |
| `FLAG_NIRUDE_LOWER_BOULDER_REMOVED` | `0x801DD3CE` | 7 | `0x04D7` | yes |
| `FLAG_PLACED_RUBY_CREST` | `0x801DD3CA` | 0 | `0x04B0` | only for a crest excluded from the seed |
| `FLAG_PLACED_SAPPHIRE_CREST` | `0x801DD3CA` | 1 | `0x04B1` | only for a crest excluded from the seed |
| `FLAG_PLACED_TOPAZ_CREST` | `0x801DD3CA` | 2 | `0x04B2` | only for a crest excluded from the seed |
| `FLAG_PLACED_AGATE_CREST` | `0x801DD3CA` | 5 | `0x04B5` | only for a crest excluded from the seed |
| `FLAG_PLACED_EMERALD_CREST` | `0x801DD3CA` | 4 | `0x04B4` | only for a crest excluded from the seed |
| `FLAG_PLACED_GARNET_CREST` | `0x801DD3CA` | 3 | `0x04B3` | only for a crest excluded from the seed |
| `FLAG_PLACED_DIAMOND_CREST` | `0x801DD3CA` | 6 | `0x04B6` | only for a crest excluded from the seed |
| `FLAG_LARS_CRYPT_SAGES_IN_GOOD_ORDER` | `0x801DD3C8` | 6 | `0x04A6` | no |
| `FLAG_LARS_CRYPT_TALKED_WITH_MASTER_SAGE_ONCE` | `0x801DD3C8` | 7 | `0x04A7` | yes. `PatchRemoveCutscenes` sets it, so the master sage only has to be talked to once. |
| `FLAG_LARS_CRYPT_SAGES_CUTSCENE_ACTIVE` | `0x801DD343` | 7 | `0x007F` | no |
| `FLAG_CASINO_SHOOTING_RANGE_1_WIN` | `0x801DD3F6` | 1 | `0x0611` | no |
| `FLAG_CASINO_SHOOTING_RANGE_2_WINS` | `0x801DD3F6` | 2 | `0x0612` | no |
| `FLAG_CASINO_SHOOTING_RANGE_3_WINS` | `0x801DD3F6` | 3 | `0x0613` | no |
| `FLAG_CASINO_SHOOTING_RANGE_4_WINS` | `0x801DD3F6` | 4 | `0x0614` | no |
| `FLAG_CASINO_SHOOTING_RANGE_BANNED` | `0x801DD3F6` | 6 | `0x0616` | no |
| `FLAG_CASINO_ROULETTE_1_WIN` | `0x801DD3F6` | 7 | `0x0617` | no |
| `FLAG_CASINO_ROULETTE_2_WINS` | `0x801DD3F7` | 0 | `0x0618` | no. Same bit as roulette 3. |
| `FLAG_CASINO_ROULETTE_3_WINS` | `0x801DD3F7` | 0 | `0x0618` | no. Same bit as roulette 2. |
| `FLAG_CASINO_ROULETTE_4_WINS` | `0x801DD3F7` | 1 | `0x0619` | no |
| `FLAG_CASINO_ROULETTE_BANNED` | `0x801DD3F7` | 3 | `0x061B` | no |
| `FLAG_CASINO_SLIME_1_WIN` | `0x801DD3F7` | 5 | `0x061D` | no |
| `FLAG_CASINO_SLIME_2_WINS` | `0x801DD3F7` | 6 | `0x061E` | no |
| `FLAG_CASINO_SLIME_3_WINS` | `0x801DD3F7` | 7 | `0x061F` | no |
| `FLAG_CASINO_SLIME_4_WINS` | `0x801DD3F8` | 0 | `0x0620` | no |
| `FLAG_CASINO_SLIME_BANNED` | `0x801DD3F8` | 2 | `0x0622` | no |
| `FLAG_LURVY_WELCOMED_US_ONCE` | `0x801DD3BE` | 2 | `0x0452` | yes |
| `FLAG_OVERWORLD_D3_MURGG_AMBUSH_DONE` | `0x801DD402` | 2 | `0x0672` | yes. Map 15 B[1] skips the Murgg ambush at the Tarn's Manor door. |
| `FLAG_ANCIENT_SHRINE_SYBOLS_PILLAR_ROOM_CLEARED` | `0x801DD3F8` | 7 | `0x0627` | no |
| `FLAG_JESS_TALKED_LEAVING_HOUSE_ON_GAME_START` | `0x801DD334` | 7 | `0x0007` | no. Reused by the randomizer as the Magyscar bush flag. |
| `FLAG_FAIRY_POND_REWARD_CHEST` | `0x801DD3AB` | 0 | `0x03B8` | no. Reward chest on Fairy Pond map 161. `PatchFairyPond` leaves vanilla seal bit `0x03A3` clear. |
| `FLAG_TARNS_MANOR_TABLE` | `0x801DD3AB` | 1 | `0x03B9` | no. Table in Tarn's Manor map 117. `PatchTarnManor` sets it when the give succeeds. |
| `FLAG_OLENS_NIGHTMARE_FALCON` | `0x801DD414` | 3 | `0x0703` | no. Mask `0x08`. Gilded Falcon on Olen's Nightmare map 362, after the four Murggs. |
| `FLAG_WENDELLS_DREAM_BOSS` | `0x801DD400` | 7 | `0x0667` | no. Mask `0x80`. Wendell's Dream boss cleared (map 44). Shares its byte with `FLAG_WENDELLS_DREAM_SLIMES_SCENE_SEEN`. |
| `FLAG_WENDELLS_DREAM_SLIMES_SCENE_SEEN` | `0x801DD400` | 1 | `0x0661` | only if dreamsanity is on. Mask `0x02`. Wendell's Dream (map 44) slimes scene seen. Enables the levers. |
| `FLAG_KLINES_DREAM_BOSS` | `0x801DD401` | 2 | `0x066A` | no. Mask `0x04`. Kline's Nightmare boss cleared (map 123). |
| `FLAG_BONAIRES_DREAM_BOSS` | `0x801DD401` | 3 | `0x066B` | no. Mask `0x08`. Bonaire's Dream boss cleared (map 47). |
| `FLAG_GILES_DREAM_BOSS` | `0x801DD401` | 4 | `0x066C` | no. Mask `0x10`. Giles's Dream cleared (map 107 or map 449). |
| `FLAG_NESTUS_DREAM_BOSS` | `0x801DD401` | 5 | `0x066D` | no. Mask `0x20`. Nestus's Dream boss cleared (map 109). |
| `FLAG_BONAIRES_DREAM_CAVE_SCENE_SEEN` | `0x801DD389` | 1 | `0x02A9` | only if dreamsanity is on. Mask `0x02`. Bonaire's Dream (map 42) scene where Sara leads Bonaire through the cave. |
| `FLAG_BONAIRES_DREAM_BRIDGE_SCENE_SEEN` | `0x801DD389` | 2 | `0x02AA` | only if dreamsanity is on. Mask `0x04`. Bonaire's Dream (map 41) scene on the bridge before the boss door. |
| `FLAG_OLENS_NIGHTMARE_ENGINE_STARTED` | `0x801DD353` | 0 | `0x00F8` | only if dreamsanity is on. Mask `0x01`. Olen's Nightmare (map 363): Zane has opened the gate and started the engine. |
| `FLAG_MEIAS_DREAM_PUZZLE_1_SOLVED` | `0x801DD375` | 3 | `0x020B` | only if dreamsanity and `meiaPuzzlesPresolved` are on. Mask `0x08`. Meia's Dream puzzle 1 solved. Set by platform script 441 B[2]. |
| `FLAG_MEIAS_DREAM_PUZZLE_2_SOLVED` | `0x801DD375` | 4 | `0x020C` | only if dreamsanity and `meiaPuzzlesPresolved` are on. Mask `0x10`. Meia's Dream puzzle 2 solved. Set by platform script 441 B[4]. |
| `FLAG_MEIAS_DREAM_PUZZLE_3_SOLVED` | `0x801DD375` | 5 | `0x020D` | only if dreamsanity and `meiaPuzzlesPresolved` are on. Mask `0x20`. Meia's Dream puzzle 3 solved. Set by platform script 441 B[3]. |
| `FLAG_MEIAS_DREAM_PUZZLE_4_SOLVED` | `0x801DD375` | 6 | `0x020E` | only if dreamsanity and `meiaPuzzlesPresolved` are on. Mask `0x40`. Meia's Dream puzzle 4 solved. Set by platform script 441 B[1]. |
| `FLAG_MEIAS_DREAM_PUZZLE_5_SOLVED` | `0x801DD375` | 7 | `0x020F` | only if dreamsanity and `meiaPuzzlesPresolved` are on. Mask `0x80`. Meia's Dream puzzle 5 solved. Set by platform script 442 B[2]. |
| `FLAG_MEIAS_DREAM_PUZZLE_6_SOLVED` | `0x801DD376` | 0 | `0x0210` | only if dreamsanity and `meiaPuzzlesPresolved` are on. Mask `0x01`. Meia's Dream puzzle 6 solved. Set by platform script 442 B[5]. |
| `FLAG_MEIAS_DREAM_DOOR_1_OPEN` | `0x801DD372` | 4 | `0x01F4` | only if dreamsanity and `meiaPuzzlesPresolved` are on. Mask `0x10`. Meia's Dream hub (map 440) door 1 open, leading to puzzle 1. Read by B[1]. |
| `FLAG_MEIAS_DREAM_DOOR_2_OPEN` | `0x801DD372` | 5 | `0x01F5` | only if dreamsanity and `meiaPuzzlesPresolved` are on. Mask `0x20`. Meia's Dream hub (map 440) door 2 open, leading to puzzle 2. Read by B[2]. |
| `FLAG_MEIAS_DREAM_DOOR_3_OPEN` | `0x801DD372` | 7 | `0x01F7` | only if dreamsanity and `meiaPuzzlesPresolved` are on. Mask `0x80`. Meia's Dream hub (map 440) door 3 open, leading to puzzle 3. Read by B[3]. |
| `FLAG_MEIAS_DREAM_DOOR_4_OPEN` | `0x801DD373` | 1 | `0x01F9` | only if dreamsanity and `meiaPuzzlesPresolved` are on. Mask `0x02`. Meia's Dream hub (map 440) door 4 open, leading to puzzle 4. Read by B[4]. |
| `FLAG_MEIAS_DREAM_DOOR_5_OPEN` | `0x801DD373` | 4 | `0x01FC` | only if dreamsanity and `meiaPuzzlesPresolved` are on. Mask `0x10`. Meia's Dream hub (map 440) door 5 open, leading to puzzle 5. Read by B[5]. |
| `FLAG_MEIAS_DREAM_DOOR_6_OPEN` | `0x801DD375` | 1 | `0x0209` | only if dreamsanity and `meiaPuzzlesPresolved` are on. Mask `0x02`. Meia's Dream hub (map 440) door 6 open, leading to puzzle 6. Read by B[6]. |
| `FLAG_SPEAKER_HINT_NIRUDE` | `0x801DD33E` | 3 | `0x0053` | no. Mask `0x08`. Miming's hint line dismissed (maps 17 and 439). |
| `FLAG_SPEAKER_HINT_WILDA` | `0x801DD33E` | 4 | `0x0054` | no. Mask `0x10`. Wilda's hint line dismissed (map 325). |
| `FLAG_SPEAKER_HINT_COAL_MINE` | `0x801DD33E` | 5 | `0x0055` | no. Mask `0x20`. Zazan's Coal Mine hint line dismissed (map 329). |
| `FLAG_SPEAKER_HINT_ANCIENT_SHRINE` | `0x801DD33E` | 6 | `0x0056` | no. Mask `0x40`. Priest's hint line dismissed (map 30). |
| `FLAG_SPEAKER_HINT_STENIA` | `0x801DD33E` | 7 | `0x0057` | no. Mask `0x80`. Stenia's hint line dismissed (map 161). |
| `FLAG_SPEAKER_HINT_NAVA` | `0x801DD33F` | 1 | `0x0059` | no. Mask `0x02`. Nava's hint line dismissed (map 432). |
| `FLAG_CASINO_SIGN_SLIME_SMASH` | `0x801DD33F` | 2 | `0x005A` | no. Mask `0x04`. Riverside bar (map 394) Slime Smash prize sign dismissed. |
| `FLAG_CASINO_SIGN_HIT_YOUR_MARK` | `0x801DD33F` | 3 | `0x005B` | no. Mask `0x08`. Riverside bar (map 394) Hit Your Mark prize sign dismissed. |
| `FLAG_CASINO_SIGN_WHEEL_OF_FORTUNE` | `0x801DD33F` | 4 | `0x005C` | no. Mask `0x10`. Riverside bar (map 394) Wheel of Fortune prize sign dismissed. |

Crests the seed did not roll are placed by setting the matching `FLAG_PLACED_*` bit, not by putting the crest in inventory. A placement file that names the pedestal crests decides these bits instead of the seed shuffle. Owning a crest is still its inventory quantity. The placed bit is the pedestal.

Boss and clear bits a client can watch without a per-location table:

- Coal Mine boss: `FLAG_COAL_MINE_BOSS_BEATEN`
- Magyscar boss: `FLAG_MAGYSCAR_BOSS_BEATEN`. `FLAG_POST_MAGYSCAR_STORY` is the later Ronan dialog, not the kill.
- Ancient Shrine symbols-pillar room: `FLAG_ANCIENT_SHRINE_SYBOLS_PILLAR_ROOM_CLEARED`. The vanilla bush near Magyscar used this same bit; the randomizer moves that bush to `FLAG_JESS_TALKED_LEAVING_HOUSE_ON_GAME_START`.
- Lake Shrine seals and the exterior gate: the `FLAG_LAKE_SHRINE_*` bits. Beating Melzas is not one of those bits. The goal the client sends is the ending phase word, below.
- Nirude broken: `FLAG_NIRUDE_IS_BROKEN`. `FLAG_NIRUDE_STATUES_VULNERABLE` is not a clear flag.

Clear flags for Lars Crypt, the Coastal Cave, the Reptile Lair, the Great Tree, Torla, and the Fairy Pond are **TBD**. They are not named in `flags.hpp`. `FLAG_FAIRY_POND_REWARD_CHEST` is the reward chest. `PatchFairyPond` leaves vanilla seal bit `0x03A3` clear. The entrance pad no longer waits on that bit.

## Dream progress flags

With dreamsanity on, `PatchDreams` changes the dream maps and adds starting flags. With dreamsanity off, the dream maps stay as they were and none of these dreamsanity starting flags is set. `PatchDreams` adds starting flags only at new game, so an existing save still plays the scenes it has not seen.

The boss bits are set only by the dream's exit while playing: `0x0667` Wendell, `0x066A` Kline, `0x066B` Bonaire, `0x066C` Giles, and `0x066D` Nestus. Meia and Elene have no boss bit. Meia has no boss, and Elene's clear is the talk after the four eyes. `0x0668` and `0x0669`, on the same byte as `0x066A`–`0x066D`, are live bits that the randomizer leaves alone.

### Wendell's Dream (map 44)

| Event code | Flag | Byte | Bit | Mask | Set on new game | What it controls |
| --- | --- | --- | --- | --- | --- | --- |
| `0x0661` | `FLAG_WENDELLS_DREAM_SLIMES_SCENE_SEEN` | `0x801DD400` | 1 | `0x02` | dreamsanity | B[2] sets it at the end of the scene by the first lever, where Wendell calls for help while five slimes surround him. When it is on, B[2] skips that scene, the levers (D[8], entities 7–12) work, and the five slimes (C[18]–C[22]) move to the spots the boss intro waits on. |
| `0x0662` | not named in `flags.hpp` | `0x801DD400` | 2 | `0x04` | no | Set by the eight-slime ambush, B[3]. B[3] skips that ambush when it is on. The randomizer leaves it as in vanilla. |
| `0x0663` | not named in `flags.hpp` | `0x801DD400` | 3 | `0x08` | no | Vanilla completion bit. The dreamsanity exit leaves it clear, because the Inoa well (map 475) reads it to choose a story line. |
| `0x0667` | `FLAG_WENDELLS_DREAM_BOSS` | `0x801DD400` | 7 | `0x80` | no | Set by the dreamsanity exit on B[5] when the boss is cleared. A later visit that reaches the boss tile warps to Inoa without the fight. |

Wendell's script, C[17], has no early exit of its own. With dreamsanity on, it jumps to the point where it waits for `0x0661` and then moves to where the finished scene leaves him, next to where the boss appears. The entry scene, B[1], sets no flag and is unchanged.

### Bonaire's Dream (maps 41, 42, and 47)

| Event code | Flag | Byte | Bit | Mask | Set on new game | What it controls |
| --- | --- | --- | --- | --- | --- | --- |
| `0x02A8` | not named in `flags.hpp` | `0x801DD389` | 0 | `0x01` | no | Set in the dream's opening scene, map 41 B[1], which also sets `0x02AD`. The randomizer leaves that scene as it is. |
| `0x02AD` | not named in `flags.hpp` | `0x801DD389` | 5 | `0x20` | no | Also set by the map 41 opening scene. |
| `0x02A9` | `FLAG_BONAIRES_DREAM_CAVE_SCENE_SEEN` | `0x801DD389` | 1 | `0x02` | dreamsanity | Map 42 B[1]: Sara leads Bonaire through the cave, both are removed, and B[1] sets this flag. B[1] starts by waiting (opcode `0x35`) for the flag to be off, so with it on the scene never starts. |
| `0x02AA` | `FLAG_BONAIRES_DREAM_BRIDGE_SCENE_SEEN` | `0x801DD389` | 2 | `0x04` | dreamsanity | Map 41 B[2]: the scene on the bridge before the boss door. The script sets this flag, then spawns three enemies and the rolling ball. With it on, B[2] jumps straight to that spawn. The vanilla scene also removes entities 25–30; on this path they stay, as on a vanilla return visit. |
| `0x012B` | not named in `flags.hpp` | `0x801DD359` | 3 | `0x08` | no | Vanilla completion bit, read by Bonaire's house (map 196). The dreamsanity exit leaves it clear. |
| `0x066B` | `FLAG_BONAIRES_DREAM_BOSS` | `0x801DD401` | 3 | `0x08` | no | Set by the dreamsanity exit on map 47 B[1], after the victory fanfare. The scene after the fanfare is skipped. Apart from vanilla `0x012B`, it sets only temporary flags. A later visit warps to Inoa. |

### Olen's Nightmare (maps 362 and 363)

| Event code | Flag | Byte | Bit | Mask | Set on new game | What it controls |
| --- | --- | --- | --- | --- | --- | --- |
| `0x00F8` | `FLAG_OLENS_NIGHTMARE_ENGINE_STARTED` | `0x801DD353` | 0 | `0x01` | dreamsanity | Map 363 C[1] sets it in the scene where Zane opens the gate and starts the engine. It controls both. When it is on, A[3] puts Zane by the levers, C[4] keeps the gate raised, C[7] starts the engine, and talking to Zane (C[1]) only repeats the lever order. No script edit is needed. |
| `0x0703` | `FLAG_OLENS_NIGHTMARE_FALCON` | `0x801DD414` | 3 | `0x08` | no | Gilded Falcon on map 362, after the four Murggs. See Checked locations. |
| `0x00CC` | not named in `flags.hpp` | `0x801DD34D` | 4 | `0x10` | no | Vanilla flags of the timer's ending on map 362 B[2]. When the timer ends, vanilla clears `0x00CC` and sets `0x00CD`, which sends Jess to make the Bomb, and warps to map 366. |
| `0x00CD` | not named in `flags.hpp` | `0x801DD34D` | 5 | `0x20` | no | See `0x00CC`. |

With `0x00F8` on from the start, the engine room can be skipped entirely. Olen, or the player's own bomb, blows up the wall in the first room. Which flag that room reads to allow this was not checked in the map's scripts. The timer on map 362 starts when the wall is bombed, not on arrival. When the timer ends, dreamsanity returns control and warps to Overworld C2, by Olen's sign, without setting `0x00CD`.

### Kline's Nightmare (map 123)

| Event code | Flag | Byte | Bit | Mask | Set on new game | What it controls |
| --- | --- | --- | --- | --- | --- | --- |
| `0x066A` | `FLAG_KLINES_DREAM_BOSS` | `0x801DD401` | 2 | `0x04` | no | Set by the dreamsanity exit on map 123 B[1] when the boss is cleared. A later visit that reaches the same tile warps to Inoa. |

Kline's Nightmare has no dreamsanity starting flag. With dreamsanity off, the vanilla ending warps to Kline's house (map 229), which sets `0x00FF`, `0x0100`, and `0x0101`. The dreamsanity exit sets none of those. The dreamsanity boss intro still takes control and stops Alundra before Kline walks.

### Giles's Dream (maps 107 and 449)

| Event code | Flag | Byte | Bit | Mask | Set on new game | What it controls |
| --- | --- | --- | --- | --- | --- | --- |
| `0x011C` | not named in `flags.hpp` | `0x801DD357` | 4 | `0x10` | no | Vanilla completion bit, read by Giles's house (map 240). The dreamsanity exits leave it clear. |
| `0x066C` | `FLAG_GILES_DREAM_BOSS` | `0x801DD401` | 4 | `0x10` | no | Set by either dreamsanity exit: stepping on the south tile of map 107 (B[2], a clear even while entity 0 is alive), or clearing the Soul Leech on map 449 (B[1]). On a later visit to map 449, B[1] warps to Inoa before the fight. |

Giles's Dream has no dreamsanity starting flag.

### Meia's Dream (maps 440, 441, and 442)

Map 440 is the hub. Maps 441 and 442 hold the six puzzle rooms. With dreamsanity on and the presolved option off, every puzzle still has to be solved, and the six door scenes on the hub still play. The presolved option is `meiaPuzzlesPresolved` in the randomizer and `meia_puzzles_presolved` in this world. It does nothing when dreamsanity is off.

| Event code | Flag | Byte | Bit | Mask | Set on new game | What it controls |
| --- | --- | --- | --- | --- | --- | --- |
| `0x020B` | `FLAG_MEIAS_DREAM_PUZZLE_1_SOLVED` | `0x801DD375` | 3 | `0x08` | dreamsanity and `meiaPuzzlesPresolved` | Puzzle 1 solved. Platform script 441 B[2] sets it once Alundra stands on the platform and the statue is gone. Vanilla then clears `FLAG_HUD_ALLOWED` and warps to a flashback on map 309. With dreamsanity on, the platform instead returns control and reloads the same room at the flashback's return spot, keeping `FLAG_HUD_ALLOWED`. This flag makes Meia appear on the hub to open door 2. |
| `0x020C` | `FLAG_MEIAS_DREAM_PUZZLE_2_SOLVED` | `0x801DD375` | 4 | `0x10` | dreamsanity and `meiaPuzzlesPresolved` | Puzzle 2 solved. Platform script 441 B[4] sets it once Alundra stands on the platform and the statue is gone. Vanilla then clears `FLAG_HUD_ALLOWED` and warps to a flashback on map 309. With dreamsanity on, the platform instead returns control and reloads the same room at the flashback's return spot, keeping `FLAG_HUD_ALLOWED`. This flag makes Meia appear on the hub to open door 3. |
| `0x020D` | `FLAG_MEIAS_DREAM_PUZZLE_3_SOLVED` | `0x801DD375` | 5 | `0x20` | dreamsanity and `meiaPuzzlesPresolved` | Puzzle 3 solved. Platform script 441 B[3] sets it once Alundra stands on the platform and the statue is gone. Vanilla then clears `FLAG_HUD_ALLOWED` and warps to a flashback on map 309. With dreamsanity on, the platform instead returns control and reloads the same room at the flashback's return spot, keeping `FLAG_HUD_ALLOWED`. This flag makes Meia appear on the hub to open door 4. |
| `0x020E` | `FLAG_MEIAS_DREAM_PUZZLE_4_SOLVED` | `0x801DD375` | 6 | `0x40` | dreamsanity and `meiaPuzzlesPresolved` | Puzzle 4 solved. Platform script 441 B[1] sets it once Alundra stands on the platform and the statue is gone. Vanilla then clears `FLAG_HUD_ALLOWED` and warps to a flashback on map 309. With dreamsanity on, the platform instead returns control and reloads the same room at the flashback's return spot, keeping `FLAG_HUD_ALLOWED`. This flag makes Meia appear on the hub to open door 5. |
| `0x020F` | `FLAG_MEIAS_DREAM_PUZZLE_5_SOLVED` | `0x801DD375` | 7 | `0x80` | dreamsanity and `meiaPuzzlesPresolved` | Puzzle 5 solved. Platform script 442 B[2] sets it once Alundra stands on the platform and the statue is gone. Vanilla then clears `FLAG_HUD_ALLOWED` and warps to a flashback on map 308. With dreamsanity on, the platform instead returns control and reloads the same room at the flashback's return spot, keeping `FLAG_HUD_ALLOWED`. This flag makes Meia appear on the hub to open door 6. |
| `0x0210` | `FLAG_MEIAS_DREAM_PUZZLE_6_SOLVED` | `0x801DD376` | 0 | `0x01` | dreamsanity and `meiaPuzzlesPresolved` | Puzzle 6 solved. Platform script 442 B[5] sets it once Alundra stands on the platform and the statue is gone. Vanilla then clears `FLAG_HUD_ALLOWED` and warps to a flashback on map 310. With dreamsanity on, the platform instead returns control and reloads the same room at the flashback's return spot, keeping `FLAG_HUD_ALLOWED`. This flag makes Spy the Guy appear on the hub. |
| `0x01F4` | `FLAG_MEIAS_DREAM_DOOR_1_OPEN` | `0x801DD372` | 4 | `0x10` | dreamsanity and `meiaPuzzlesPresolved` | Hub door 1 open. Map 440 B[1] keeps the door shut until this is on. Meia sets it at the end of her door scene. B[1] activates Meia for this door without waiting for a puzzle. |
| `0x01F5` | `FLAG_MEIAS_DREAM_DOOR_2_OPEN` | `0x801DD372` | 5 | `0x20` | dreamsanity and `meiaPuzzlesPresolved` | Hub door 2 open. Map 440 B[2] keeps the door shut until this is on. Meia sets it at the end of her door scene. B[2] activates Meia for this door when puzzle 1 is solved. |
| `0x01F7` | `FLAG_MEIAS_DREAM_DOOR_3_OPEN` | `0x801DD372` | 7 | `0x80` | dreamsanity and `meiaPuzzlesPresolved` | Hub door 3 open. Map 440 B[3] keeps the door shut until this is on. Meia sets it at the end of her door scene. B[3] activates Meia for this door when puzzle 2 is solved. |
| `0x01F9` | `FLAG_MEIAS_DREAM_DOOR_4_OPEN` | `0x801DD373` | 1 | `0x02` | dreamsanity and `meiaPuzzlesPresolved` | Hub door 4 open. Map 440 B[4] keeps the door shut until this is on. Meia sets it at the end of her door scene. B[4] activates Meia for this door when puzzle 3 is solved. |
| `0x01FC` | `FLAG_MEIAS_DREAM_DOOR_5_OPEN` | `0x801DD373` | 4 | `0x10` | dreamsanity and `meiaPuzzlesPresolved` | Hub door 5 open. Map 440 B[5] keeps the door shut until this is on. Meia sets it at the end of her door scene. B[5] activates Meia for this door when puzzle 4 is solved. |
| `0x0209` | `FLAG_MEIAS_DREAM_DOOR_6_OPEN` | `0x801DD375` | 1 | `0x02` | dreamsanity and `meiaPuzzlesPresolved` | Hub door 6 open. Map 440 B[6] keeps the door shut until this is on. Meia sets it at the end of her door scene. B[6] activates Meia for this door when puzzle 5 is solved. |

The reload after a skipped flashback matters: in the rooms of puzzles 2 and 6, platforms are gone at the end of the puzzle and come back when the room loads. The hub's opening scene (map 440 B[10], which activates entity `0x12`, C[6]) has no flag and in vanilla plays on every entry through the sign. With dreamsanity on, B[10] no longer activates that entity, but it still moves Alundra to (36, 57).

The door scenes also set these six flags. They are not named in `flags.hpp`, and the presolved option leaves them clear. No script read them on the maps checked for this (41, 42, 44, 47, 123, 241, 248, 308–310, 387, 393, 440–442, and 449). The dream's save room (map 468) was not checked. Their further meaning is **TBD**.

| Event code | Flag | Byte | Bit | Mask | Set on new game | What it controls |
| --- | --- | --- | --- | --- | --- | --- |
| `0x01F6` | not named in `flags.hpp` | `0x801DD372` | 6 | `0x40` | no | Set by map 440 C[15] before that entity removes itself. |
| `0x01F8` | not named in `flags.hpp` | `0x801DD373` | 0 | `0x01` | no | Set by map 440 C[17] before that entity removes itself. |
| `0x01FA` | not named in `flags.hpp` | `0x801DD373` | 2 | `0x04` | no | Set by map 440 C[19] before that entity removes itself. |
| `0x01FB` | not named in `flags.hpp` | `0x801DD373` | 3 | `0x08` | no | Set by map 440 C[20] before that entity removes itself. |
| `0x01FD` | not named in `flags.hpp` | `0x801DD373` | 5 | `0x20` | no | Set by map 440 C[22] before that entity removes itself. |
| `0x0208` | not named in `flags.hpp` | `0x801DD375` | 0 | `0x01` | no | Set by map 440 C[23] before that entity removes itself. |

| Event code | Flag | Byte | Bit | Mask | Set on new game | What it controls |
| --- | --- | --- | --- | --- | --- | --- |
| `0x020A` | not named in `flags.hpp` | `0x801DD375` | 2 | `0x04` | no | Winning Spy the Guy (map 440 C[25]) sets it. B[7] keeps the exit door, the middle north door of the hub, shut until then, and activates Spy the Guy once `0x0210` is on. It stays on, so the exit is open on later visits. It is the only record that Meia's Dream is cleared. |
| `0x01E4` | `FLAG_UNDERGROUND_WATERWAY_OPENED` | `0x801DD370` | 4 | `0x10` | yes | Opens the underground waterway. Spy the Guy also sets it. Vanilla Myra's bedroom (map 387) reads it to play the water mill scene. |
| `0x067E` | `FLAG_HUD_ALLOWED` | `0x801DD403` | 6 | `0x40` | yes | HUD allowed. Vanilla platform scripts clear it before the flashback, which sets it again. With dreamsanity on, the platform leaves it on. |

With dreamsanity on, both portals of the hub's exit door, (25, 9) and (26, 9) at `0x5F57CA8` and `0x5F57CB4`, lead straight to Inoa (map 241) at (20, 20), z 10, with transition 4 and sound `0x49`. In vanilla they lead to Myra's bedroom (map 387). The unused exit on map 442 B[6] is left as it is.

## Goal (beating the game)

Beating Melzas returns the player to the Lake Shrine. Map 347 script B[6] (entry `0x4CBEFD0`) requires persistent flag `0x047A`, waits until the player stands on tile x=39–40, y=56, plays a short scene, then calls opcode `0xBB` at `0x4CBF02D`.

The `0xBB` handler is `0x800425B8`. It reads the loaded map id at `0x801F5358`. When that map is not 477, it stores 9 in the u32 at `0x801F11F8` (MainRAM `0x1F11F8`). The map loop at `0x8002C6A8` treats 9 as the request to load `END.EXE`. Map 477's own `0xBB` stores 10 or 11 instead, and those are not the goal. 8 is another mode change. The only store of the constant 9 is that handler.

`0x047A` is set on map 323 when the fight entity is gone, in the same script tick as the warp toward Melzas. Map 347 B[6] tests it. `0x047B` is set once, at `0x485BF68` on map 327 script B[1], immediately before `ChangeMap` 471. No script reads `0x047B`. It is not named in `flags.hpp`. The client does not wait on it.

The BizHawk client reads MainRAM `0x1F11F8` until the goal is sent. The little-endian value 9 sends `StatusUpdate` with `CLIENT_GOAL` and logs `Goal completed.`. A read while the client is not logged in does not count. The word is still 9 on the next watch, until `END.EXE` replaces the image. After the credits the word is gone, so a reconnect does not see it again.

## Disc callbacks

libcd's live callbacks are MainRAM `0xCA13C` (cb0) and `0xCA140` (cb1). A file read saves the previous pair at `0xCA478` and `0xCA47C`, installs the file-read callback `0x8008C8B8` in cb1 with cb0 cleared, and copies the saved pair back when the read finishes. The music pair is cb0 `0x80089F20` and cb1 `0x80089F48`.

The client warns when both pairs are `0` and `0x8008C8B8`. A normal read leaves the music pair in the saved slots, so it does not warn. The client log repeats every 60 seconds until the live pair is the music pair again, and it names the map and both pairs. The on-screen line repeats on that same clock and tells the player to load a memory-card save from the title screen. When the live pair is the music pair again, the log and the screen say the sound player is no longer stuck.

## Current map, and when not to grant

| What | Address | Size | Notes |
| --- | --- | --- | --- |
| Ending phase | `0x801F11F8` | u32 | Four bytes before the requested map id. Opcode `0xBB` stores 9 here to boot `END.EXE`. See Goal. |
| Requested map id | `0x801F11FC` | u32 | New game and the spawn-apply path store the save spawn map (`0x801DD324`) here. Values are `map_codes.hpp` ids. |
| Map id last passed to the loader | `0x801F5358` | u32 | `0x8002C440` copies the requested id here when it changes, then calls `0x80083F04`. The save-capture path copies this word back to `0x801DD324`. |

Those two words are equal again as soon as the copy happens, which is at the start of the load, not at the end. Inequality is not a "still loading" latch. A fade byte is **TBD**. The menu and text words the client waits on are in Receiving a remote item.

Grants that are only `TryIncrease`, `AddGold`, or an s16/u16 store do not wait on the map. They are safe in the same way new game is, which runs them before the map starts. Do not call `GiveItem` from the client. Its effect calls are unsafe while a map is loading, and the connector cannot enter MIPS. The client writes the stores itself, and it waits on the same gate for every remote item. See Receiving a remote item.

Live X/Y/Z are not the save spawn words. The spawn-apply path scales them before storing elsewhere (`X` becomes `((x * 3) << 3) + 12`, shifted up 16 bits). The live coordinates are in Alundra's entity record, `0x801AC6F8`:

| What | Address | Encoding |
| --- | --- | --- |
| Live X, Y, Z | `0x801AC80C`, `0x801AC810`, `0x801AC814` | 16.16 fixed point, pixels |
| Tile X, Y, Z | `0x801AC818`, `0x801AC81C`, `0x801AC820` | tiles |

A tile is 24 pixels wide (X) and 16 deep (Y). The Z scale the spawn-apply path uses is **TBD**. A client granting items does not need these.

## Script state

The loaded map's script state can be read from a save state by comparing two states, one before a scene and one after it, and looking at which flag bits and which script counters changed.

| What | Address | Records | Start | Program counter |
| --- | --- | --- | --- | --- |
| Code base | `0x801F2EF0` | one pointer | | |
| Map events | `0x8013C288` | `0x48` bytes each | `+0x10` | `+0x14` |
| Entities | `0x801AC6F8` | `0x294` bytes each | `+0x234` | `+0x238` |

The start and the program counter are u32 RAM pointers. Subtract the code base pointer to get the offset of that instruction in the map's code, and add the offset of that code in `DATAS.BIN` to get the address the patcher writes. The code base itself moves with the loaded map. Entity 0, at `0x801AC6F8`, is Alundra. Other fields of these records are **TBD** unless this document names them.

Flags are read as described in Event-flag encoding: a persistent code is bit `code % 8` of the byte at `0x801DD334 + code / 8`, and a code `0x8xxx` is a temporary per-map flag in the array at `0x801E6378`.

### Script opcodes

| Opcode | Size | Encoding after the opcode | Meaning |
| --- | --- | --- | --- |
| `0x00` | 1 | | Break. The script continues on a later frame. |
| `0x01` | 1 | | Does not advance. A script that reaches it stays there, so it is not a way to skip code. |
| `0x02` | 3 | s16 offset | Goto. |
| `0x05` | 3 | u16 event code | `FlagOn`. |
| `0x06` | 3 | u16 event code | `FlagOff`. |
| `0x10` | 1 | | `PlayerLoseControl`. |
| `0x11` | 1 | | `PlayerGainControl`. |
| `0x1A` | 2 | u8 animation | `SetAnim`. `0x1A 00` stops the current entity. |
| `0x1E` | 3 | u16 distance | `Walk`. Records the start position and waits until the entity is at least that many pixels away. It does not give up on a collision, so a blocked entity waits forever. `0x1F` is the walk that stops on a collision. |
| `0x30` | 5 | u16 event code, s16 offset | `IfFlagOn`. Jumps when the flag is on. `0x31` is `IfFlagOff`, with the same encoding. |
| `0x36` | 3 | u16 event code | `WaitUntilFlagOn`. `0x35` is `WaitUntilFlagOff`. Some opcode lists have the labels of `0x35` and `0x36` swapped. |
| `0x53` | 8 | u16 map, u8 x, u8 y, u8 z, u8 transition, u8 sound | `ChangeMap`. |
| `0x78` | 3 | s16 offset | Call. Remembers the address after itself, per script, and jumps. |
| `0x7D` | 1 | | Return to the address the call remembered. |
| `0xFF` | 1 | | End of the script. |

Every jump offset is a signed 16-bit little-endian value relative to the address of the opcode itself: `target = opcode address + offset`. For example, `30 61 06 50 00` at `0xB00130` on map 44 jumps to `0xB00180` when `0x0661` is on. A `ChangeMap` of `53 F1 00 14 14 0A 04 49` warps to Inoa (map 241) at (20, 20), z 10, with the dream transition 4 and sound `0x49`.

### Control lock

Bit `0x04` at `0x801F0060` is the control lock. When it is set, the player has no control. `PlayerLoseControl` (handler `0x8003E0F4`) only sets this bit. It does not clear Alundra's animation, so he keeps moving as he was until a script stops him, for example with `SetAnim` 0. Other bits at this address are **TBD**.

### Warps during the map setup pass

While loading a map, the game runs one setup pass over the map scripts (`Update(1)` at `0x8002C588`). `ChangeMap` (handler `0x8003F630`) records the destination, writing the requested map at `0x801F11FC`, and sets the warp request at `0x801F11F4`. At the end of the setup pass, `Update` clears that request (`0x8002BE90`), so the main loop (`0x8002C5FC`) never acts on it. The script goes on after the warp, and the player stays in the room. The requested map can still differ from the loaded map at `0x801F5358` afterward, with the transition and sound left in memory.

A warp that can run as soon as a map loads therefore needs a Break (`0x00`) before it, so it runs on the next frame. The revisit exits of Giles's Dream (map 449) and Bonaire's Dream (map 47) do this. A player stuck like this is softlocked while the game keeps running: in the Giles case the CPU was in the normal frame-sync loop at `0x8008D144`.

## Receiving a remote item

The BizHawk client grants an item the server sends because a check in another game held this slot's item. It asks for items from other worlds only. A check in Alundra still grants its own item through the chest script, and the new-game patch still grants starting gear. Asking the server for this world's own items would grant them twice.

The client remembers how many of those items it has already granted. That count cannot be derived from HP or from a quantity, because a local Life Vessel and a remote one add to the same counters. It is stored in inventory records 126 and 127, above the runtime id limit of 99 (`0x8012E234`), so `TryIncrease` will not touch them.

| What | Address | Size |
| --- | --- | --- |
| Record 126, magic | `0x801DDA26` | u16. `0x4150` once any item has been granted. `0` on a fresh file, together with a count of 0. |
| Record 126, quantity | `0x801DDA28` | u16. Stays 0. |
| Record 127, count | `0x801DDA2A` | u16. How many remote items have been granted. |
| Record 127, quantity | `0x801DDA2C` | u16. Stays 0. |

Both quantity halfwords stay 0 so the owned check (quantity > 0) ignores the records. A menu that lists owned items never looks up a name for them. A fresh file is magic 0 and count 0. Magic `0x4150` with both quantities at 0 is a stored count. A non-zero quantity, magic 0 with a non-zero count, or any other magic means the game used the record. The client leaves it alone, and it grants nothing until the record is recognizable again.

The decomp save image includes all 128 inventory records. If a real memory-card save does not copy records 126 and 127, loading that save puts the count back at 0. The client then grants the queue again and HP climbs a second time.

The client grants one item per watch, and only when the previous watch saw the same state. It waits, and leaves the count where it is, when any of these is true:

- `FLAG_HUD_ALLOWED` (byte `0x801DD403` bit 6) is off.
- The requested map id at `0x801F11FC` and the loader map id at `0x801F5358` differ. They become equal at the start of a load, so this alone is not a still-loading latch.
- Any of these words is nonzero. Each is a u32, and `1` means that window is open. `0x80107570`, `0x80107618`, and `0x801076C0` are the same field in three records spaced `0xA8` bytes apart. NPC text uses the first and third. The menu uses the middle one. `0x801531BC` is a second menu word and it moved with `0x80107618` in the passing samples.

| State | Address | Gameplay | Menu | NPC text |
| --- | --- | --- | --- | --- |
| Text | `0x80107570` | `0` | `0` | `1` |
| Menu | `0x80107618` | `0` | `1` | `0` |
| Text | `0x801076C0` | `0` | `0` | `1` |
| Menu | `0x801531BC` | `0` | `1` | `0` |

- Save max HP is outside 1..50, save current HP is outside 0..max, or the actor u32 pair at `0x801AC70C` / `0x801AC710` does not equal the save s16 pair.
- Save max MP is outside 0..4, or save current MP is outside 0..max.
- Gilders are outside 0..9999.
- Falcon pending or falcon total is above 50.
- Any inventory quantity for item ids 0..89 is outside 0..99.

`0x800DC4B8` does not change when the menu opens or when NPC text is open, so the client does not read it. `0x8010755C` stays `0` at the start of NPC text and turns on only after the box is already up, so the client does not read that either. The control-lock bit is bit `0x04` at `0x801F0060` (see Script state). The client does not read it. A fade byte and a forced-sequence bit are still **TBD**.

The write is a guarded compare of every byte just read. That includes the 14 bytes at `0x801DD820` (current MP, max MP, gilders, equipped weapon, the unread halfword at +12, falcon pending, falcon total), the byte at `0x801DD3E9`, and the 90 inventory records at `0x801DD82E` (360 bytes). The quantity is the s16 at record + 2. The first halfword of each record is guarded and is not part of the play state. A load that changes any guarded byte fails the write, and the same item is tried again. The count moves only together with the item's own bytes. The falcon grant ORs bit 2 of `0x801DD3E9`, so a change to any other bit in that byte fails the write and the grant is tried again.

The client does not call `GiveItem` or `TryIncrease`. It writes the bytes those routines would store and skips their effect calls. No chest fanfare plays. BizHawk shows `Received <name>`. The name is the item that was written. A sword upgrade that became the Fiend Blade shows `Received Fiend Blade`. When the top tier is already owned, the name stays the upgrade. A full stack of Herbs shows `Received 5 Gilder for Herbs`. Strength Tonic, Strength Elixyr, Magic Elixyr, and Wonder Essence use their own prices: 20, 50, 30, and 200. The log can add a suffix, such as `Already carrying Legend Sword` or `Gilders are already at maximum`. The toast does not show that suffix.

| Ids | What is written | When it waits |
| --- | --- | --- |
| Inventory item with max quantity at least 1, other than the rows below | Quantity s16 at `0x801DD830 + id*4`, plus 1. Two bytes, so the next record's first halfword is left alone. Nothing is equipped. Herbs (max 9), Strength Tonic, Strength Elixyr, Magic Elixyr, and Wonder Essence leave that quantity alone when it is already at max and add `goldValue` to the gilders s16. That is the same store as a gilder pickup. The amounts are 5, 20, 50, 30, and 200. A sum past 9999 is stored as 9999. | Never. A full healing stack is paid out and counted. At 9999 gilder the receipt is counted and the purse is left alone. The Key caps at 99, and a full stack is counted with the quantity left alone. A unique already at 1 is counted the same way. |
| Tier 64: sword, flail, bow, armor, the four magic upgrades, boots | The next real tier's quantity. Nothing owned in the slot selects tier 0. Otherwise the best owned tier comes from `FindOwnedItemOfBestTierForSlot`, and the grant is the first id in 0..60 with that slot and best tier + 1. Slot and tier come from `item.json`. Flag bit 0 comes from the vanilla item-info halfword at +2, which the randomizer does not patch. | Never. If that next item is already owned, the receipt is counted. If no further tier exists, the receipt is counted and the upgrade row stays at quantity 0. |
| `0x45`–`0x48` (1 / 5 / 10 / 30 Gilder) | Add that amount to the s16 at `0x801DD824`. A sum past 9999 is stored as 9999. | Never. Already at 9999 is counted and the purse is left alone. |
| `0x4F` Gilded Falcon | Add 1 to the pending u16 at `0x801DD82A`, and OR `0x04` into the byte at `0x801DD3E9` (event `0x05AA`). The other bits in that byte stay. The total at `0x801DD82C` stays for Merrick's dialog to fold. | Never. The fold stores pending plus total and caps that sum at 50. At 50 the falcon is counted. |
| `0x50` Magic Seed | Add 1 to max MP, cap 4, and set current MP to that max. One 4-byte write at `0x801DD820`. | Never. At 4 the seed is counted. If current is already 4, the only write is the received count. |
| `0x51` Small Crystal, `0x52` Large Crystal | Small adds 1 to current MP, clamped to max. Large sets current MP to max MP. `item.json` names these Item `0x51` and Item `0x52`. Their ROM max quantity is 0, so they are not inventory rows. | Never. Already full is counted and MP is left alone. |
| `0x53` Life Vessel | Add 1 to max HP, cap 50, and set current HP to that max. The actor u32 pair and the save s16 pair are both written to those numbers. | Never. At 50 the vessel is counted. If current is below 50 it is filled to 50. |
| `0x54` Dew, `0x55` Drop, `0x56` Water | Heal current HP and write both pairs to the same numbers. Dew adds 2. Drop adds max/4, at least 1. Water adds max/2, at least 5. The result clamps to max. `item.json` names these Item `0x54`, Item `0x55`, and Item `0x56`. | Never. Already at max HP is counted and both pairs are left alone. |
| `0x00` Nothing, `0x3A` | No inventory write. ROM max quantity is 0. `item.json` omits max on `0x3A`, so the parsed max is 1, and that number is not used. | Never. The receipt is counted so the queue moves. |

An item id with no `item.json` record stays at the front of the queue. The client logs that once and waits. A later item is not granted ahead of it. Life Vessel, Magic Seed, Gilded Falcon, the two crystals, gilders, Dew, Drop, and Water, and a full healing stack do not wait: past the cap they are counted and the stored value stays clamped. The healing payout clamps the purse at 9999 and leaves the stack where it is.

The sync routine between the actor HP pair and the save HP pair is still unidentified. The client writes both pairs itself.
