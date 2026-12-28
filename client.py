"""BizHawk client for Alundra.

Archipelago ships the Lua connector (`data/lua/connector_bizhawk_generic.lua`).
This module is the handler that connector talks to. It claims a PlayStation
image, logs in to a room, reports locations listed in ``checks.py``, scouts
the shop checks named there when you enter Naomi's, Lurvy's, or Merrick's,
registers a speaker hint when that line's event bit is set, registers Jess's
hint from NPC text in his house while this client is connected, registers the
two prizes on a Riverside bar sign when that sign's bit is set, grants an item
the server sends from another game, sends the goal when the ending is
requested, and warns when the disc callbacks are stuck on the file-read pair.
"""

from __future__ import annotations

import asyncio
import enum
import logging
import struct
import sys
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar

import worlds._bizhawk as bizhawk
from NetUtils import ClientStatus
from worlds._bizhawk.client import BizHawkClient

from Utils import async_start

from .checks import (
    EVENT_FLAGS,
    GOAL_PHASE,
    WATCHED_LOCATION_IDS,
    SpeakerHintPlan,
    casino_hints_outstanding,
    checked_locations,
    flag_read,
    game_beaten,
    jess_talk_step,
    lurvy_repair_hint_locations,
    lurvy_repair_hints_enabled,
    names_for,
    pending_casino_hints,
    pending_jess_hint,
    pending_speaker_hints,
    shop_hint_locations,
    speaker_hints_outstanding,
)
from .placement import apworld_version, pinned_randomizer_version
from .receive import (
    LOADED_MAP,
    READS,
    Hold,
    checks_ready,
    hold_message,
    parse_play_state,
    pending_ap_id,
    plan,
)
from .slot import SLOT_MAIN_RAM, SLOT_SIZE, parse_slot_block, room_seed_matches
from .title_detect import (
    ADOPT,
    BIOS_WAIT_POLL_S,
    BIOS_WAIT_TIMEOUT_S,
    PSX_EXE_HEADER_MAIN_RAM,
    PSX_EXE_MAGIC,
    TITLE_SIG,
    TITLE_SIG_MAIN_RAM,
    INCOMPATIBLE,
    KEEP,
    MISMATCH,
    REPLACE,
    WAIT_TITLE,
    TitleNotice,
    live_slot_action,
    psx_exe_loaded,
    should_wait_for_bios_boot,
    slot_bytes_unchanged,
    title_screen_detected,
)
from .sound_player import (
    LIVE_CALLBACKS,
    SAVED_CALLBACKS,
    CLEARED_MESSAGE,
    SCREEN_MESSAGE,
    next_sound_warning,
    sound_log_line,
    sound_player_healthy,
    sound_player_stuck,
)

logger = logging.getLogger("Client")

if TYPE_CHECKING:
    from worlds._bizhawk.context import BizHawkClientContext

# TryIncrease, KSEG0 0x8004FBE4. MainRAM offset is address & 0x001FFFFF.
# docs/client_memory.md prints addiu sp, sp, -32 as the word 27 BD FF E0.
# The connector returns RAM order, little-endian, so the bytes are E0 FF BD 27.
# The BIOS screen and the PlayStation logos do not have this word yet, so
# validate_rom cannot use it there. The title screen also lacks it: that
# screen runs an executable loaded at 0x80020000, and the patched gameplay
# executable is not loaded until a save or a new game starts. The title
# executable signature at MainRAM 0x20000 is present on the title screen,
# so validate_rom can claim Alundra then and wait for the slot block.
_TRY_INCREASE = 0x4FBE4
_TRY_INCREASE_PROLOGUE = 0x27BDFFE0.to_bytes(4, "little")
_MAIN_RAM = "MainRAM"

# Remote items only (protocol bit 0). A check in this game grants its own
# item through the chest script, so own-world items would be granted twice.
# Starting gear is already applied by the new-game patch.
_ITEMS_FROM_OTHER_WORLDS = 0b001


class CreateAsHint(enum.IntEnum):
    """``LocationScouts`` field. The item reply is sent either way.

    ``NO_HINT`` stores nothing. ``ONLY_NEW`` stores a hint and stays quiet
    when the server already has it. Any other non-zero value stores the hint
    and tells the room again. None of these spends hint points.
    """

    NO_HINT = 0
    ONLY_NEW = 2

# On 3.11 and newer the connector wraps a script error in ExceptionGroup.
# A refused read has to return False so the watcher retries, same as a timeout.
_READ_ERRORS: tuple[type[BaseException], ...] = (bizhawk.RequestFailedError, bizhawk.ConnectorError)
if sys.version_info >= (3, 11):
    _READ_ERRORS = (*_READ_ERRORS, ExceptionGroup)


@dataclass(frozen=True)
class _Pending:
    location_watch: bool
    speaker_rows: object
    speaker_hint_pending: bool
    jess_hint_pending: bool
    casino_hint_pending: bool
    send_goal: bool
    received: list

    def idle(self) -> bool:
        return not (
            self.location_watch
            or self.speaker_hint_pending
            or self.received
            or self.send_goal
            or self.jess_hint_pending
            or self.casino_hint_pending
        )

    def reads_flags(self) -> bool:
        return self.location_watch or self.speaker_hint_pending or self.casino_hint_pending


def _watcher_reads(
    send_goal: bool, flag: tuple[int, int] | None, need_play: bool,
) -> list[tuple[int, int, str]]:
    # Goal word, then the flag window, then the play-state block.
    reads: list[tuple[int, int, str]] = []
    if send_goal:
        reads.append((GOAL_PHASE, 4, _MAIN_RAM))
    if flag is not None:
        offset, length = flag
        reads.append((offset, length, _MAIN_RAM))
    if need_play:
        reads.extend((address, size, _MAIN_RAM) for address, size in READS)
    return reads


class AlundraClient(BizHawkClient):
    system: ClassVar[str] = "PSX"
    game: ClassVar[str] = "Alundra"

    def __init__(self) -> None:
        super().__init__()
        # Locations already written to the log for this connection. The server
        # still receives a repeat until it drops the id from missing_locations.
        self._reported: set[int] = set()
        # Shop checks already scouted for this connection. A repeat would
        # broadcast the hint again only when the first packet never landed,
        # so a new login clears this and the next shop visit sends it.
        self._shop_hinted: set[int] = set()
        # Speakers whose line was already handled this connection. Two rows
        # can name one location, so this is the speaker id, not the location.
        self._speaker_hinted: set[str] = set()
        # Prize signs whose bit was handled this connection. The bit stays on
        # in the save, so a new login looks again.
        self._casino_hinted: set[str] = set()
        # NPC text was seen on map 260, and the box has not yet closed there.
        # A connect clears it. Closing the client loses it, so the next
        # session waits for another conversation.
        self._jess_talk_seen = False
        # Previous watch's play state. A grant waits until two watches agree,
        # so a one-frame change during a load is not applied.
        self._stable = None
        # Hold lines already logged for this connection.
        self._holds: set[str] = set()
        # Slot read from the executable. None until a block this client knows is loaded.
        self._slot = None
        self._slot_raw: bytes | None = None
        self._title_notice = TitleNotice()
        # ROM hash whose BIOS boot already used up the bounded wait.
        # _bios_wait_recorded distinguishes "never waited" from a wait whose
        # hash was None, so a missing hash still cannot wait forever.
        self._bios_waited_hash: str | None = None
        self._bios_wait_recorded = False
        self._noted_missing_block = False
        self._unknown_version: str | None = None
        self._unknown_randomizer: str | None = None
        self._client_version: str | None = None
        self._randomizer_version: str | None = None
        # Wall time of the last stuck-sound warning. None after the music
        # pair returns, so the next episode warns on its first watch.
        self._sound_warned_at: float | None = None

    async def validate_rom(self, ctx: "BizHawkClientContext") -> bool:
        """Claim the image when it is this client's patched executable.

        The TryIncrease prologue distinguishes Alundra from another PlayStation
        image. The slot block distinguishes a Multiworld patch from a vanilla
        disc. A block written by an apworld version this client is not, or by
        a randomizer release other than the one this world pins, is left alone.

        Before that executable is loaded, the title screen still has the
        title executable signature at MainRAM 0x20000. Claiming then keeps
        BizHawk from reporting
        that no handler was found. The slot name is not available yet, so
        login waits until the slot block appears.

        During the PlayStation BIOS and Sony logo, neither signature is in
        MainRAM yet, and the PS-X EXE header at 0xD070 is still empty. This
        method polls for up to 15 seconds so BizHawk does not report that
        no handler was found before the disc can be identified. The wait
        ends as soon as Alundra appears or another PlayStation executable's
        header is loaded. If the timeout expires, the same ROM hash is
        not waited on again, and a later different hash gets a fresh wait.
        """
        slices = await self._read_validation(ctx)
        if slices is None:
            return False
        claimed = self._claim_validation(*slices[:3], ctx)
        if claimed is not None:
            return claimed
        if not should_wait_for_bios_boot(False, False, psx_exe_loaded(slices[3])):
            return False
        if self._bios_wait_already_done(ctx):
            return False
        return await self._wait_for_bios_boot(ctx)

    async def _read_validation(
        self, ctx: "BizHawkClientContext"
    ) -> tuple[bytes, bytes, bytes, bytes] | None:
        """Read the prologue, slot block, title signature, and PS-X EXE header."""
        try:
            # One read: the prologue and the block are both in the loaded executable.
            prologue, block_bytes, sig_bytes, exe_header = await bizhawk.read(
                ctx.bizhawk_ctx,
                [
                    (_TRY_INCREASE, len(_TRY_INCREASE_PROLOGUE), _MAIN_RAM),
                    (SLOT_MAIN_RAM, SLOT_SIZE, _MAIN_RAM),
                    (TITLE_SIG_MAIN_RAM, len(TITLE_SIG), _MAIN_RAM),
                    (PSX_EXE_HEADER_MAIN_RAM, len(PSX_EXE_MAGIC), _MAIN_RAM),
                ],
            )
        except _READ_ERRORS:
            return None
        return prologue, block_bytes, sig_bytes, exe_header

    def _claim_validation(
        self,
        prologue: bytes,
        block_bytes: bytes,
        sig_bytes: bytes,
        ctx: "BizHawkClientContext",
    ) -> bool | None:
        """Claim Alundra, reject a loaded non-match, or return None while unidentified.

        None means neither the gameplay prologue nor the title signature is
        present. The caller decides whether the BIOS is still booting.
        """
        if prologue == _TRY_INCREASE_PROLOGUE:
            if not self._accept_slot(block_bytes, ctx):
                return False
            self._clear_bios_wait()
            ctx.game = self.game
            ctx.items_handling = _ITEMS_FROM_OTHER_WORLDS
            return True
        if not title_screen_detected(sig_bytes):
            return None
        self._clear_bios_wait()
        self._slot = None
        self._slot_raw = None
        # Leave the title notice unarmed. Archipelago logs "Running handler for
        # Alundra" after this returns, and the next set_auth or game_watcher
        # read then logs the title message once, after that line. Resetting it
        # here also re-arms the notice when this handler is claimed again.
        self._title_notice.note(False)
        ctx.game = self.game
        ctx.items_handling = _ITEMS_FROM_OTHER_WORLDS
        return True

    def _bios_wait_key(self, ctx: "BizHawkClientContext") -> str | None:
        rom_hash = getattr(ctx, "rom_hash", None)
        return rom_hash if isinstance(rom_hash, str) else None

    def _bios_wait_already_done(self, ctx: "BizHawkClientContext") -> bool:
        """True when this ROM hash already used the bounded BIOS wait."""
        if not self._bios_wait_recorded:
            return False
        return self._bios_wait_key(ctx) == self._bios_waited_hash

    def _record_bios_wait(self, ctx: "BizHawkClientContext") -> None:
        self._bios_waited_hash = self._bios_wait_key(ctx)
        self._bios_wait_recorded = True

    def _clear_bios_wait(self) -> None:
        self._bios_waited_hash = None
        self._bios_wait_recorded = False

    async def _wait_for_bios_boot(self, ctx: "BizHawkClientContext") -> bool:
        """Poll until Alundra, another PS-X EXE, or the BIOS wait timeout.

        The wait ends early when the title signature or gameplay prologue
        appears, and when a PS-X EXE header for a different game appears.
        A read error or a closing client ends the wait without recording it,
        so a later poll can wait again. A timeout records this ROM hash so
        the next validate_rom call returns False immediately.
        """
        deadline = time.monotonic() + BIOS_WAIT_TIMEOUT_S
        while True:
            exit_event = getattr(ctx, "exit_event", None)
            if exit_event is not None and exit_event.is_set():
                return False
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            await asyncio.sleep(min(BIOS_WAIT_POLL_S, remaining))
            slices = await self._read_validation(ctx)
            if slices is None:
                return False
            prologue, block_bytes, sig_bytes, exe_header = slices
            claimed = self._claim_validation(prologue, block_bytes, sig_bytes, ctx)
            if claimed is not None:
                return claimed
            if psx_exe_loaded(exe_header):
                return False
        self._record_bios_wait(ctx)
        return False

    def _usable_slot(self, block_bytes: bytes):
        """Return the slot block when this client can log in with it."""
        block = parse_slot_block(block_bytes)
        if block is None:
            if not self._noted_missing_block:
                self._noted_missing_block = True
                logger.info("This disc has no Alundra slot block. The handler leaves it alone.")
            return None
        if self._client_version is None:
            self._client_version = apworld_version()
        if block.apworld_version != self._client_version:
            if block.apworld_version != self._unknown_version:
                self._unknown_version = block.apworld_version
                logger.info(
                    "This ROM was patched by alundra-apworld %s, and this client is %s.",
                    block.apworld_version,
                    self._client_version,
                )
            return None
        if self._randomizer_version is None:
            self._randomizer_version = pinned_randomizer_version()
        if block.randomizer_version != self._randomizer_version:
            if block.randomizer_version != self._unknown_randomizer:
                self._unknown_randomizer = block.randomizer_version
                logger.info(
                    "This ROM was patched by alundra-randomizer %s, and this world expects %s.",
                    block.randomizer_version,
                    self._randomizer_version,
                )
            return None
        self._noted_missing_block = False
        self._unknown_version = None
        self._unknown_randomizer = None
        return block

    def _accept_slot(self, block_bytes: bytes, ctx: "BizHawkClientContext") -> bool:
        """Store the slot block when it is one this client can log in with."""
        block = self._usable_slot(block_bytes)
        if block is None:
            self._slot = None
            self._slot_raw = None
            self._title_notice.cancel()
            return False
        self._slot = block
        self._slot_raw = block_bytes
        self._note_game_loaded(ctx)
        return True

    def _note_game_loaded(self, ctx: "BizHawkClientContext") -> None:
        """Log the reconnect line when a game loads after the title message.

        The line is logged only while the server connection is live and logged
        in as the loaded slot. Otherwise it stays pending until on_package
        sees the Connected packet for that slot.
        """
        if self._slot is None:
            return
        player = self._slot.player
        message = self._title_notice.game_loaded(player, _logged_in_as(ctx, player))
        if message is not None:
            logger.info("%s", message)

    def _clear_session_state(self) -> None:
        self._reported.clear()
        self._shop_hinted.clear()
        self._speaker_hinted.clear()
        self._casino_hinted.clear()
        self._jess_talk_seen = False
        self._stable = None
        self._holds.clear()
        self._sound_warned_at = None

    async def _drop_connection(self, ctx: "BizHawkClientContext", message: str) -> None:
        logger.info("%s", message)
        self._slot = None
        self._slot_raw = None
        self._title_notice.cancel()
        ctx.auth = None
        self._clear_session_state()
        await ctx.disconnect()

    async def _read_live_slot(self, ctx: "BizHawkClientContext"):
        try:
            prologue, block_bytes, sig_bytes = await bizhawk.read(
                ctx.bizhawk_ctx,
                [
                    (_TRY_INCREASE, len(_TRY_INCREASE_PROLOGUE), _MAIN_RAM),
                    (SLOT_MAIN_RAM, SLOT_SIZE, _MAIN_RAM),
                    (TITLE_SIG_MAIN_RAM, len(TITLE_SIG), _MAIN_RAM),
                ],
            )
        except _READ_ERRORS:
            return None
        return prologue, block_bytes, sig_bytes

    async def _refresh_live_slot(self, ctx: "BizHawkClientContext") -> str | None:
        """Apply the slot block currently in MainRAM.

        Returns the action, or None when the read failed.
        """
        live = await self._read_live_slot(ctx)
        if live is None:
            return None
        prologue, block_bytes, sig_bytes = live
        return await self._apply_live_slot(prologue, block_bytes, sig_bytes, ctx)

    async def _apply_live_slot(
        self,
        prologue: bytes,
        block_bytes: bytes,
        sig_bytes: bytes,
        ctx: "BizHawkClientContext",
    ) -> str:
        """Apply one live prologue and slot-block read."""
        prologue_matches = prologue == _TRY_INCREASE_PROLOGUE
        if slot_bytes_unchanged(
            prologue_matches,
            self._slot is not None,
            self._slot_raw,
            block_bytes,
        ):
            self._note_game_loaded(ctx)
            return KEEP
        usable = self._usable_slot(block_bytes) if prologue_matches else None
        active = self._slot
        action = live_slot_action(
            prologue_matches=prologue_matches,
            live_usable=usable is not None,
            live_player=None if usable is None else usable.player,
            live_seed=None if usable is None else usable.seed,
            active_player=None if active is None else active.player,
            active_seed=None if active is None else active.seed,
            connected=ctx.auth is not None,
        )
        if action == WAIT_TITLE:
            message = self._title_notice.note(title_screen_detected(sig_bytes))
            if message is not None:
                logger.info("%s", message)
            return action
        if action in (MISMATCH, INCOMPATIBLE):
            if action == MISMATCH:
                message = (
                    "The loaded ROM is slot %s seed %s, and this connection is slot %s seed %s. Disconnecting."
                    % (usable.player, usable.seed, active.player, active.seed)
                )
            else:
                message = (
                    "The loaded disc is not the patched Alundra slot this connection is using. Disconnecting."
                )
            await self._drop_connection(ctx, message)
            return action
        if action == REPLACE:
            self._slot = usable
            self._slot_raw = block_bytes if usable is not None else None
            if usable is not None:
                self._note_game_loaded(ctx)
            else:
                # Vanilla or another release, loaded while disconnected.
                self._title_notice.cancel()
            return action
        if action == ADOPT:
            self._slot = usable
            self._slot_raw = block_bytes
            self._note_game_loaded(ctx)
            return action
        if action == KEEP:
            self._slot_raw = block_bytes
            self._note_game_loaded(ctx)
        return action

    async def set_auth(self, ctx: "BizHawkClientContext") -> None:
        """Log in as the player named in the slot block currently loaded.

        The cached slot is not trusted: a different patched disc may have been
        loaded since the last read. The title screen does not have the block
        yet. Returning without a name would prompt for a slot name, so this
        waits until the block is readable.
        """
        self._slot = None
        self._slot_raw = None
        while True:
            action = await self._refresh_live_slot(ctx)
            if self._slot is not None and action in (ADOPT, KEEP, REPLACE):
                ctx.auth = self._slot.player
                return
            await asyncio.sleep(0.5)

    async def game_watcher(self, ctx: "BizHawkClientContext") -> None:
        """Report checks, scout a shop, register a spoken line or prize sign, grant one item, and send the goal.

        Also warns when the disc callbacks are stuck on the file-read pair.
        """
        pending = self._pending(ctx)
        flag = flag_read() if pending.reads_flags() else None
        need_play = flag is not None or bool(pending.received) or pending.jess_hint_pending
        reads = [] if pending.idle() else _watcher_reads(pending.send_goal, flag, need_play)
        slot_reads = [
            (_TRY_INCREASE, len(_TRY_INCREASE_PROLOGUE), _MAIN_RAM),
            (SLOT_MAIN_RAM, SLOT_SIZE, _MAIN_RAM),
            (TITLE_SIG_MAIN_RAM, len(TITLE_SIG), _MAIN_RAM),
        ]

        if reads:
            try:
                read_bytes = await bizhawk.read(ctx.bizhawk_ctx, slot_reads + reads)
            except _READ_ERRORS:
                return
            action = await self._apply_live_slot(read_bytes[0], read_bytes[1], read_bytes[2], ctx)
            if action in (WAIT_TITLE, MISMATCH, INCOMPATIBLE) or self._slot is None:
                return
            await self._watch_sound_player(ctx)
            cursor = 3
        else:
            action = await self._refresh_live_slot(ctx)
            if action in (None, WAIT_TITLE, MISMATCH, INCOMPATIBLE):
                return
            if self._slot is None:
                return
            await self._watch_sound_player(ctx)
            return

        if pending.send_goal:
            if game_beaten(read_bytes[cursor]):
                await self._complete_goal(ctx)
            cursor += 1

        flag_bytes = None
        if flag is not None:
            flag_bytes = read_bytes[cursor]
            cursor += 1

        play_bytes: list[bytes] = []
        if need_play:
            play_bytes = read_bytes[cursor:cursor + len(READS)]
        await self._report_ready_flags(ctx, pending, flag, flag_bytes, play_bytes)
        await self._watch_jess(ctx, play_bytes, pending.jess_hint_pending)
        if pending.received:
            await self._receive(ctx, play_bytes, pending.received)

    def _pending(self, ctx: "BizHawkClientContext") -> _Pending:
        slot_data = ctx.slot_data if isinstance(ctx.slot_data, dict) else {}
        speaker_rows = slot_data.get("speaker_hints")
        # An off-world line is not one of this slot's missing checks. Keep
        # reading flags until every speaker row with a bit has been handled.
        speaker_hint_pending = speaker_hints_outstanding(speaker_rows, self._speaker_hinted)
        # Jess has no flag. A found local check is remembered here, and an
        # open row keeps the play-state read alive on its own.
        jess_hint = pending_jess_hint(speaker_rows, ctx.missing_locations, self._speaker_hinted)
        if jess_hint.quiet:
            self._speaker_hinted.update(jess_hint.quiet)
        # A sign whose prizes are already found does not keep the flag read
        # alive. The ending word is not a location.
        return _Pending(
            location_watch=bool(ctx.missing_locations & WATCHED_LOCATION_IDS),
            speaker_rows=speaker_rows,
            speaker_hint_pending=speaker_hint_pending,
            jess_hint_pending=bool(jess_hint.sends),
            casino_hint_pending=casino_hints_outstanding(ctx.missing_locations, self._casino_hinted),
            send_goal=not ctx.finished_game,
            received=list(ctx.items_received),
        )

    async def _report_ready_flags(
        self,
        ctx: "BizHawkClientContext",
        pending: _Pending,
        flag: tuple[int, int] | None,
        flag_bytes: bytes | None,
        play_bytes: list[bytes],
    ) -> None:
        if flag is None or flag_bytes is None or not checks_ready(play_bytes):
            return
        offset, _length = flag
        origin = offset - EVENT_FLAGS
        if pending.location_watch:
            sent = await ctx.check_locations(checked_locations(flag_bytes, origin))
            unreported = sent - self._reported
            if unreported:
                self._reported.update(unreported)
                logger.info("Checked %s.", ", ".join(names_for(unreported)))
            await self._hint_shops(ctx, flag_bytes, origin, play_bytes)
        if pending.speaker_hint_pending:
            await self._hint_speakers(ctx, flag_bytes, origin, pending.speaker_rows)
        if pending.casino_hint_pending:
            await self._hint_casino(ctx, flag_bytes, origin)

    async def _complete_goal(self, ctx: "BizHawkClientContext") -> None:
        """Tell the room the ending was requested.

        A watch before login does not count. The word is still 9 on the next
        watch, until END.EXE replaces the image.
        """
        if ctx.finished_game or not _can_send(ctx):
            return
        await ctx.send_msgs([{"cmd": "StatusUpdate", "status": ClientStatus.CLIENT_GOAL}])
        if not _can_send(ctx):
            return
        ctx.finished_game = True
        logger.info("Goal completed.")

    async def _hint_shops(
        self,
        ctx: "BizHawkClientContext",
        flag_bytes: bytes,
        origin: int,
        play_bytes: list[bytes],
    ) -> None:
        """Scout the checks this shop still has.

        ``CreateAsHint.ONLY_NEW`` records the hint and does not spend hint
        points. The server drops a repeat of a hint it already stored. This
        set stops a second watch in the same visit from sending the packet again.
        """
        if not _can_send(ctx):
            return
        slot_data = ctx.slot_data if isinstance(ctx.slot_data, dict) else {}
        locations = shop_hint_locations(
            parse_play_state(play_bytes).loaded_map,
            slot_data.get("shop_hints"),
            flag_bytes,
            origin,
            skip=ctx.checked_locations,
            shopsanity=bool(slot_data.get("shopsanity")),
        )
        if lurvy_repair_hints_enabled(slot_data):
            locations.extend(lurvy_repair_hint_locations(
                flag_bytes,
                origin,
                skip=ctx.checked_locations,
            ))
        pending = [
            location_id
            for location_id in locations
            if location_id not in self._shop_hinted and location_id in ctx.missing_locations
        ]
        if not pending:
            return
        await ctx.send_msgs([{
            "cmd": "LocationScouts",
            "locations": pending,
            "create_as_hint": CreateAsHint.ONLY_NEW,
        }])
        if not _can_send(ctx):
            return
        self._shop_hinted.update(pending)
        logger.info("Hinted %s.", ", ".join(names_for(set(pending))))

    async def _hint_speakers(
        self,
        ctx: "BizHawkClientContext",
        flag_bytes: bytes,
        origin: int,
        rows: object,
    ) -> None:
        """Register the check a speaker just named.

        A local check is ``LocationScouts`` with ``CreateAsHint.ONLY_NEW``.
        An unknown-place check is ``CreateHints`` for the slot that holds it.
        Neither spends hint points. One dropped packet leaves every send in
        this watch unmarked, and the server ignores a hint it already stored.
        """
        hint_plan = pending_speaker_hints(
            rows, flag_bytes, origin, ctx.missing_locations, self._speaker_hinted,
        )
        await self._send_speaker_hints(ctx, hint_plan)

    async def _hint_casino(
        self,
        ctx: "BizHawkClientContext",
        flag_bytes: bytes,
        origin: int,
    ) -> None:
        """Scout the two prizes named on a sign whose text has been dismissed.

        ``CreateAsHint.ONLY_NEW`` records the hint and does not spend hint
        points. A found prize is left out. A quiet sign is remembered even
        when a later packet in this watch does not leave.
        """
        plan = pending_casino_hints(
            flag_bytes, origin, ctx.missing_locations, self._casino_hinted,
        )
        if plan.quiet:
            self._casino_hinted.update(plan.quiet)
        if not plan.locations or not _can_send(ctx):
            return
        await ctx.send_msgs([{
            "cmd": "LocationScouts",
            "locations": list(plan.locations),
            "create_as_hint": CreateAsHint.ONLY_NEW,
        }])
        if not _can_send(ctx):
            return
        self._casino_hinted.update(plan.signs)
        logger.info("Hinted %s.", ", ".join(names_for(set(plan.locations))))

    async def _watch_jess(
        self,
        ctx: "BizHawkClientContext",
        play_bytes: list[bytes],
        jess_hint_pending: bool,
    ) -> None:
        """Latch NPC text in Jess's house, then send his row once control returns.

        The text words are set while the box is up, and a ready watch is the
        one where that box has closed. Seeing the box on map 260 arms the
        send. Leaving the map clears the latch, so the warp after the blue
        chest opens does not register on a later visit. The menu window does
        not arm it. A dropped packet arms the latch again.
        """
        if len(play_bytes) != len(READS):
            return
        if any(len(data) != size for (_, size), data in zip(READS, play_bytes)):
            return
        state = parse_play_state(play_bytes)
        new_latch, talk_ready = jess_talk_step(
            self._jess_talk_seen,
            state.loaded_map,
            bool(state.text_window_a or state.text_window_b),
            checks_ready(play_bytes),
        )
        self._jess_talk_seen = new_latch
        if not jess_hint_pending or not talk_ready:
            return
        # Re-read the row. A check reported earlier in this watch may now be found.
        slot_data = ctx.slot_data if isinstance(ctx.slot_data, dict) else {}
        hint_plan = pending_jess_hint(
            slot_data.get("speaker_hints"),
            ctx.missing_locations,
            self._speaker_hinted,
        )
        if not await self._send_speaker_hints(ctx, hint_plan):
            self._jess_talk_seen = True

    async def _send_speaker_hints(self, ctx: "BizHawkClientContext", hint_plan: SpeakerHintPlan) -> bool:
        """Send one speaker plan. Quiet rows are remembered either way.

        False means a packet was dropped before every sender was remembered,
        so the caller can retry. Shops and the chimney use their own sender.
        """
        if hint_plan.quiet:
            self._speaker_hinted.update(hint_plan.quiet)
        if not hint_plan.sends:
            return True
        if not _can_send(ctx):
            return False
        local_ids = _unique_locations(send for send in hint_plan.sends if send.player is None)
        remote = _remote_by_slot(send for send in hint_plan.sends if send.player is not None)
        if local_ids:
            await ctx.send_msgs([{
                "cmd": "LocationScouts",
                "locations": local_ids,
                "create_as_hint": CreateAsHint.ONLY_NEW,
            }])
            if not _can_send(ctx):
                return False
        for player, locations in remote:
            await ctx.send_msgs([{
                "cmd": "CreateHints",
                "player": player,
                "locations": locations,
            }])
            if not _can_send(ctx):
                return False
        self._speaker_hinted.update(send.speaker for send in hint_plan.sends)
        names = names_for(set(local_ids))
        if names:
            logger.info("Hinted %s.", ", ".join(names))
        for player, _locations in remote:
            logger.info("Hinted a check in slot %s.", player)
        return True

    async def _receive(self, ctx: "BizHawkClientContext", read_bytes: list[bytes], received: list) -> None:
        """Grant the item at the saved count when this watch matches the last one.

        The count lives in the save, so a reconnect does not grant twice and a
        savestate does not skip. One item per watch. A guard failure leaves
        the count where it is and the next watch tries the same item.
        """
        if len(read_bytes) != len(READS):
            return
        if any(len(data) != size for (_, size), data in zip(READS, read_bytes)):
            return
        state = parse_play_state(read_bytes)
        if state != self._stable:
            self._stable = state
            return
        ap_ids = [network_item.item for network_item in received]
        ap_id = pending_ap_id(state, ap_ids)
        # Caught up: the saved count has reached the server's list.
        if ap_id is None and state.received_index is not None:
            return
        decision = plan(state, ap_id)
        if isinstance(decision, Hold):
            self._log_hold(decision, ap_id)
            return
        guards = [
            (address, data, _MAIN_RAM)
            for (address, _size), data in zip(READS, read_bytes, strict=True)
        ]
        writes = [(ram.address, ram.data, _MAIN_RAM) for ram in decision.writes]
        try:
            accepted = await bizhawk.guarded_write(ctx.bizhawk_ctx, writes, guards)
        except _READ_ERRORS:
            return
        if not accepted:
            return
        # Commit before the toast. A failed message must not retry the grant.
        self._stable = decision.next_state
        if decision.detail:
            logger.info("Received %s. %s.", decision.name, decision.detail)
        else:
            logger.info("Received %s.", decision.name)
        try:
            await bizhawk.display_message(ctx.bizhawk_ctx, f"Received {decision.name}")
        except _READ_ERRORS:
            return

    def _log_hold(self, hold: Hold, ap_id: int | None) -> None:
        message = hold_message(hold, ap_id)
        if message is None or message in self._holds:
            return
        self._holds.add(message)
        logger.info("%s", message)

    def on_package(self, ctx: "BizHawkClientContext", cmd: str, args: dict) -> None:
        if cmd != "Connected":
            return
        rom_seed = None if self._slot is None else self._slot.seed
        if rom_seed is None or not room_seed_matches(rom_seed, ctx.slot_data):
            room_seed = ctx.slot_data.get("seed") if isinstance(ctx.slot_data, dict) else None
            logger.info(
                "This ROM was patched from seed %s, and the room sent seed %s. Disconnecting.",
                rom_seed,
                room_seed,
            )
            ctx.auth = None
            self._title_notice.cancel()
            async_start(ctx.disconnect(), name="seed mismatch")
            return
        # A new room has its own missing list and its own received items.
        # The saved count still says what this file has already been granted.
        self._reported.clear()
        self._shop_hinted.clear()
        self._speaker_hinted.clear()
        self._casino_hinted.clear()
        self._jess_talk_seen = False
        self._stable = None
        self._holds.clear()
        self._sound_warned_at = None
        logger.info("Logged in as %s.", ctx.auth)
        # A game that loaded after the title message while the server was
        # disconnected still owes its reconnect line. The seed check above
        # passed, so this login is for the loaded slot unless the names differ.
        player = None if self._slot is None else self._slot.player
        if player is not None and ctx.auth != player:
            player = None
        bizhawk_ctx = getattr(ctx, "bizhawk_ctx", None)
        status = getattr(bizhawk_ctx, "connection_status", None)
        # ConnectionStatus.NOT_CONNECTED is 1. Losing BizHawk drops the message.
        if status is not None and int(status) == 1:
            player = None
        message = self._title_notice.connected(player)
        if message is not None:
            logger.info("%s", message)

    async def _watch_sound_player(self, ctx: "BizHawkClientContext") -> None:
        """Warn while a disc restore would put the file-read callback back.

        The log and the on-screen line repeat once a minute. A normal read,
        which keeps the music pair in the saved slots, stays quiet.
        """
        try:
            live, saved, map_bytes = await bizhawk.read(
                ctx.bizhawk_ctx,
                [
                    (LIVE_CALLBACKS, 8, _MAIN_RAM),
                    (SAVED_CALLBACKS, 8, _MAIN_RAM),
                    (LOADED_MAP, 4, _MAIN_RAM),
                ],
            )
        except _READ_ERRORS:
            return
        if len(live) != 8 or len(saved) != 8 or len(map_bytes) != 4:
            return
        stuck = sound_player_stuck(live, saved)
        healthy = sound_player_healthy(live)
        warned_at = self._sound_warned_at
        warn, self._sound_warned_at = next_sound_warning(
            stuck, healthy, warned_at, time.monotonic()
        )
        if healthy and warned_at is not None:
            logger.info("%s", CLEARED_MESSAGE)
            try:
                await bizhawk.display_message(ctx.bizhawk_ctx, CLEARED_MESSAGE)
            except _READ_ERRORS:
                return
        if not warn:
            return
        map_id = struct.unpack("<I", map_bytes)[0]
        logger.info("%s", sound_log_line(map_id, live, saved))
        try:
            await bizhawk.display_message(ctx.bizhawk_ctx, SCREEN_MESSAGE)
        except _READ_ERRORS:
            return


def _unique_locations(sends) -> list[int]:
    locations: list[int] = []
    seen: set[int] = set()
    for send in sends:
        if send.location in seen:
            continue
        seen.add(send.location)
        locations.append(send.location)
    return locations


def _remote_by_slot(sends) -> list[tuple[int, list[int]]]:
    grouped: dict[int, list[int]] = {}
    for send in sends:
        # pending_speaker_hints only puts a player on an unknown-place row.
        if send.player is None:
            continue
        locations = grouped.setdefault(send.player, [])
        if send.location not in locations:
            locations.append(send.location)
    return [(player, grouped[player]) for player in sorted(grouped)]


def _logged_in_as(ctx: "BizHawkClientContext", player: str) -> bool:
    """True when the server connection is live and logged in as this slot.

    ``ctx.auth`` is set before the Connect packet is sent, so it alone does
    not mean the login succeeded. ``ctx.slot`` is set only by the Connected
    packet and cleared when the connection closes.
    """
    return ctx.auth == player and _can_send(ctx)


def _can_send(ctx: "BizHawkClientContext") -> bool:
    """True when a StatusUpdate would leave this process.

    ``send_msgs`` drops the packet when the socket is not open. The goal must
    not be marked done on that drop.
    """
    server = ctx.server
    if server is None or ctx.slot is None:
        return False
    socket = server.socket
    return socket is not None and socket.open and not socket.closed
