"""Recognize Alundra before the gameplay executable is loaded.

The title screen runs a different executable from the one the randomizer
patches. That title executable loads at 0x80020000, so the slot block at
MainRAM 0x1F780 and the TryIncrease prologue at 0x4FBE4 are not present yet.
The title executable itself starts at MainRAM 0x20000 with the static
31-byte signature TIM\0ANM\0\0\0\0\0BASLUS-00553ALUNDRA. That signature is
present from the PlayStation logo through the title screen and the load
that follows Start, until the patched gameplay executable overwrites it.
It does not depend on a memory card. MainRAM 0xDA92 is a memory-card
directory entry, and it is zero when the card has no Alundra save.
"""

from __future__ import annotations

TITLE_SIG_MAIN_RAM = 0x20000
TITLE_SIG = b"TIM\x00ANM\x00\x00\x00\x00\x00BASLUS-00553ALUNDRA"
TITLE_MESSAGE = "Start a new game or load a save to connect."
# Logged once when a game loads again after that message, if this client had
# already loaded a game and the server connection is live and logged in as
# that slot. If the game loads while the server is disconnected, the line
# waits and is logged once the login for that slot completes. The slot name
# fills in %s.
RECONNECTED_MESSAGE = "Reconnected as %s."

# The PlayStation BIOS copies the boot executable's "PS-X EXE" header to
# MainRAM 0xD070 before it jumps to that executable. Until then, MainRAM
# does not identify the disc, so a PSX handler cannot tell Alundra from
# any other PlayStation game, or from no disc at all.
PSX_EXE_HEADER_MAIN_RAM = 0xD070
PSX_EXE_MAGIC = b"PS-X EXE"
BIOS_WAIT_TIMEOUT_S = 15.0
BIOS_WAIT_POLL_S = 0.5


def title_screen_detected(sig_bytes: bytes) -> bool:
    """True when MainRAM holds the title executable signature at 0x20000."""
    return sig_bytes[:len(TITLE_SIG)] == TITLE_SIG


def psx_exe_loaded(header_bytes: bytes) -> bool:
    """True when the BIOS has loaded a PlayStation executable header."""
    return header_bytes[:len(PSX_EXE_MAGIC)] == PSX_EXE_MAGIC


def should_wait_for_bios_boot(
    prologue_matches: bool,
    title_detected: bool,
    exe_loaded: bool,
) -> bool:
    """True while the disc still cannot be identified.

    A gameplay prologue or the title signature means Alundra is already
    identifiable. Waiting continues when 0xD070 has no PS-X EXE header yet.
    Any PS-X EXE header ends the wait immediately.
    """
    return not prologue_matches and not title_detected and not exe_loaded


class TitleNotice:
    """Emit the title-screen message once each time that wait begins.

    Also emit the reconnect message once when a game loads again after that
    message, if a game had already been loaded before the title screen.
    The first load after the client starts is left to Archipelago's own
    login message.

    The reconnect message is only for a server connection that is live and
    logged in as the loaded slot. A game that loads while the server is
    disconnected leaves the message pending, and connected() returns it once
    the login completes. A new title prompt, a mismatch, an incompatible
    disc, or losing the pending slot discards a pending message.
    """

    def __init__(self) -> None:
        self._waiting = False
        # The title message was logged, and no game has loaded since.
        self._prompted = False
        # A usable slot block has been loaded at least once.
        self._loaded_before = False
        # Slot name of a reconnect message owed once the server login completes.
        self._pending: str | None = None

    def note(self, waiting: bool) -> str | None:
        if waiting and not self._waiting:
            self._waiting = True
            self._prompted = True
            # A new title prompt starts a new episode. A message still owed
            # from the previous load is stale.
            self._pending = None
            return TITLE_MESSAGE
        if not waiting:
            # The load after Start drops the title signature before the
            # gameplay executable appears, so this does not end the episode.
            self._waiting = False
        return None

    def game_loaded(self, player: str, connected: bool) -> str | None:
        """Record a usable slot block.

        Return the reconnect message when it is due and the server is logged
        in as this slot. Otherwise keep it pending until connected().
        """
        due = self._prompted and self._loaded_before
        self._prompted = False
        self._waiting = False
        self._loaded_before = True
        if due:
            self._pending = player
        elif self._pending is not None:
            # Still owed from an earlier load in this episode. Follow the
            # slot that is loaded now.
            self._pending = player
        if self._pending is None or not connected:
            return None
        self._pending = None
        return RECONNECTED_MESSAGE % player

    def connected(self, player: str | None) -> str | None:
        """The server login completed. Return the pending message, if any.

        The message is dropped when no slot is loaded or the login is for a
        different slot name.
        """
        pending = self._pending
        self._pending = None
        if pending is None or player is None or player != pending:
            return None
        return RECONNECTED_MESSAGE % pending

    def cancel(self) -> None:
        """Drop a pending reconnect message and end the current episode."""
        self._pending = None
        self._prompted = False

# Actions for one live read of the gameplay executable and slot block.
WAIT_TITLE = "wait_title"
ADOPT = "adopt"
KEEP = "keep"
REPLACE = "replace"
MISMATCH = "mismatch"
INCOMPATIBLE = "incompatible"


def live_slot_action(
    *,
    prologue_matches: bool,
    live_usable: bool,
    live_player: str | None,
    live_seed: int | None,
    active_player: str | None,
    active_seed: int | None,
    connected: bool,
) -> str:
    """Decide what a live slot read means for the cached slot.

    A missing prologue is the title screen or the load that follows it. That
    is not a slot swap, even when a session is connected. A loaded gameplay
    executable with no usable block is vanilla or another release. A usable
    block whose player or seed differs from the cached slot is a swap. Player
    is compared as well as seed. Each slot now has its own seed, but comparing
    the player still catches a swap to another player's disc with the same seed,
    including discs from older multiworlds where slots shared a seed.
    """
    if not prologue_matches:
        return WAIT_TITLE
    if not live_usable:
        return INCOMPATIBLE if connected else REPLACE
    if active_player is None:
        return ADOPT
    if live_player != active_player or live_seed != active_seed:
        return MISMATCH if connected else REPLACE
    return KEEP


def slot_bytes_unchanged(
    prologue_matches: bool,
    slot_cached: bool,
    cached_raw: bytes | None,
    block_bytes: bytes,
) -> bool:
    """True when the live block is the same bytes already accepted."""
    return (
        prologue_matches
        and slot_cached
        and cached_raw is not None
        and block_bytes == cached_raw
    )
