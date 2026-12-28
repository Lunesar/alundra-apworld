# Title-screen detection. Runs without an Archipelago install.

from __future__ import annotations

import importlib.machinery
import sys
import types
import unittest
from pathlib import Path

_world = Path(__file__).resolve().parents[1]
_loader = importlib.machinery.SourceFileLoader("alundra", str(_world / "__init__.py"))
_package = types.ModuleType("alundra")
_package.__path__ = [str(_world)]
_package.__package__ = "alundra"
_package.__loader__ = _loader
_package.__spec__ = importlib.machinery.ModuleSpec("alundra", _loader, is_package=True)
_package.__spec__.submodule_search_locations = [str(_world)]
sys.modules["alundra"] = _package

from alundra.title_detect import (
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
    RECONNECTED_MESSAGE,
    TITLE_MESSAGE,
    WAIT_TITLE,
    TitleNotice,
    live_slot_action,
    psx_exe_loaded,
    should_wait_for_bios_boot,
    slot_bytes_unchanged,
    title_screen_detected,
)

reconnectMsg = "Reconnected as"

class TitleDetectTests(unittest.TestCase):
    def test_title_signature_address(self) -> None:
        self.assertEqual(TITLE_SIG_MAIN_RAM, 0x20000)
        self.assertEqual(TITLE_SIG, b"TIM\x00ANM\x00\x00\x00\x00\x00BASLUS-00553ALUNDRA")
        self.assertEqual(len(TITLE_SIG), 31)

    def test_title_signature_is_recognized(self) -> None:
        self.assertTrue(title_screen_detected(TITLE_SIG))
        self.assertTrue(title_screen_detected(TITLE_SIG + b" "))

    def test_bios_and_memory_card_bytes_are_not_recognized(self) -> None:
        self.assertFalse(title_screen_detected(b"\x00" * len(TITLE_SIG)))
        self.assertFalse(title_screen_detected(b"\xff" * len(TITLE_SIG)))
        # The old check looked at the memory-card directory name alone.
        self.assertFalse(title_screen_detected(b"BASLUS-00553ALUNDRA"))
        self.assertFalse(title_screen_detected(b"\xff\xffBASLUS-00553ALUNDRA"))
        self.assertFalse(title_screen_detected(b"TIM\x00ANM\x00\x00\x00\x00\x00BASLUS-00000OTHER!!"))
        self.assertFalse(title_screen_detected(TITLE_SIG[:-1]))
        self.assertFalse(title_screen_detected(b""))

    def test_message_text(self) -> None:
        self.assertEqual(
            TITLE_MESSAGE,
            "Start a new game or load a save to connect.",
        )

    def test_message_once_until_the_wait_ends(self) -> None:
        notice = TitleNotice()
        self.assertEqual(notice.note(True), TITLE_MESSAGE)
        self.assertIsNone(notice.note(True))
        self.assertIsNone(notice.note(True))
        self.assertIsNone(notice.note(False))
        self.assertEqual(notice.note(True), TITLE_MESSAGE)
        self.assertIsNone(notice.note(True))


class LiveSlotTests(unittest.TestCase):
    def test_same_seed_different_player_is_a_mismatch_while_connected(self) -> None:
        self.assertEqual(
            live_slot_action(
                prologue_matches=True,
                live_usable=True,
                live_player="OtherSlot",
                live_seed=7,
                active_player="LunesarAlundra",
                active_seed=7,
                connected=True,
            ),
            MISMATCH,
        )

    def test_same_player_different_seed_is_a_mismatch_while_connected(self) -> None:
        self.assertEqual(
            live_slot_action(
                prologue_matches=True,
                live_usable=True,
                live_player="LunesarAlundra",
                live_seed=8,
                active_player="LunesarAlundra",
                active_seed=7,
                connected=True,
            ),
            MISMATCH,
        )

    def test_title_return_then_same_rom_is_not_a_mismatch(self) -> None:
        self.assertEqual(
            live_slot_action(
                prologue_matches=False,
                live_usable=False,
                live_player=None,
                live_seed=None,
                active_player="LunesarAlundra",
                active_seed=7,
                connected=True,
            ),
            WAIT_TITLE,
        )
        self.assertEqual(
            live_slot_action(
                prologue_matches=True,
                live_usable=True,
                live_player="LunesarAlundra",
                live_seed=7,
                active_player="LunesarAlundra",
                active_seed=7,
                connected=True,
            ),
            KEEP,
        )

    def test_vanilla_or_wrong_version_disconnects_only_while_connected(self) -> None:
        self.assertEqual(
            live_slot_action(
                prologue_matches=True,
                live_usable=False,
                live_player=None,
                live_seed=None,
                active_player="LunesarAlundra",
                active_seed=7,
                connected=True,
            ),
            INCOMPATIBLE,
        )
        self.assertEqual(
            live_slot_action(
                prologue_matches=True,
                live_usable=False,
                live_player=None,
                live_seed=None,
                active_player="LunesarAlundra",
                active_seed=7,
                connected=False,
            ),
            REPLACE,
        )

    def test_swap_while_disconnected_replaces_the_cached_slot(self) -> None:
        self.assertEqual(
            live_slot_action(
                prologue_matches=True,
                live_usable=True,
                live_player="OtherSlot",
                live_seed=7,
                active_player="LunesarAlundra",
                active_seed=7,
                connected=False,
            ),
            REPLACE,
        )

    def test_first_usable_block_is_adopted(self) -> None:
        self.assertEqual(
            live_slot_action(
                prologue_matches=True,
                live_usable=True,
                live_player="LunesarAlundra",
                live_seed=7,
                active_player=None,
                active_seed=None,
                connected=False,
            ),
            ADOPT,
        )


class SlotBytesFastPathTests(unittest.TestCase):
    def test_same_bytes_with_a_cached_slot_skip_parsing(self) -> None:
        raw = b"ALAP-block"
        self.assertTrue(slot_bytes_unchanged(True, True, raw, raw))

    def test_changed_bytes_do_not_use_the_fast_path(self) -> None:
        self.assertFalse(slot_bytes_unchanged(True, True, b"ALAP-one", b"ALAP-two"))

    def test_title_screen_does_not_use_the_fast_path(self) -> None:
        raw = b"ALAP-block"
        self.assertFalse(slot_bytes_unchanged(False, True, raw, raw))

    def test_cleared_cache_does_not_use_the_fast_path(self) -> None:
        self.assertFalse(slot_bytes_unchanged(True, False, None, b"ALAP-block"))
        self.assertFalse(slot_bytes_unchanged(True, True, None, b"ALAP-block"))


class BiosBootWaitTests(unittest.TestCase):
    def test_exe_header_address_and_wait_bounds(self) -> None:
        self.assertEqual(PSX_EXE_HEADER_MAIN_RAM, 0xD070)
        self.assertEqual(PSX_EXE_MAGIC, b"PS-X EXE")
        self.assertEqual(BIOS_WAIT_TIMEOUT_S, 15.0)
        self.assertEqual(BIOS_WAIT_POLL_S, 0.5)

    def test_psx_exe_header_is_recognized(self) -> None:
        self.assertTrue(psx_exe_loaded(PSX_EXE_MAGIC))
        self.assertTrue(psx_exe_loaded(PSX_EXE_MAGIC + b"\x00"))

    def test_empty_or_partial_header_is_not_loaded(self) -> None:
        self.assertFalse(psx_exe_loaded(b"\x00" * len(PSX_EXE_MAGIC)))
        self.assertFalse(psx_exe_loaded(b"\xff" * len(PSX_EXE_MAGIC)))
        self.assertFalse(psx_exe_loaded(PSX_EXE_MAGIC[:-1]))
        self.assertFalse(psx_exe_loaded(b""))
        # Seen in one savestate before the header was copied.
        self.assertFalse(psx_exe_loaded(b"0\x00\x16\x00\x00\x00\x00\x00"))

    def test_bios_boot_with_empty_header_waits(self) -> None:
        self.assertTrue(
            should_wait_for_bios_boot(
                prologue_matches=False,
                title_detected=False,
                exe_loaded=psx_exe_loaded(b"\x00" * len(PSX_EXE_MAGIC)),
            )
        )

    def test_other_psx_game_does_not_wait(self) -> None:
        self.assertFalse(
            should_wait_for_bios_boot(
                prologue_matches=False,
                title_detected=False,
                exe_loaded=psx_exe_loaded(PSX_EXE_MAGIC),
            )
        )

    def test_alundra_title_screen_does_not_wait(self) -> None:
        self.assertFalse(
            should_wait_for_bios_boot(
                prologue_matches=False,
                title_detected=True,
                exe_loaded=False,
            )
        )
        self.assertFalse(
            should_wait_for_bios_boot(
                prologue_matches=False,
                title_detected=True,
                exe_loaded=True,
            )
        )

    def test_alundra_gameplay_does_not_wait(self) -> None:
        self.assertFalse(
            should_wait_for_bios_boot(
                prologue_matches=True,
                title_detected=False,
                exe_loaded=True,
            )
        )


class ReconnectNoticeTests(unittest.TestCase):
    def test_reconnect_message_text(self) -> None:
        self.assertEqual(RECONNECTED_MESSAGE, f"{reconnectMsg} %s.")

    def test_first_load_after_the_title_prompt_is_not_a_reconnect(self) -> None:
        notice = TitleNotice()
        self.assertEqual(notice.note(True), TITLE_MESSAGE)
        self.assertIsNone(notice.note(False))
        self.assertIsNone(notice.game_loaded("LunesarAlundra", True))
        self.assertIsNone(notice.connected("LunesarAlundra"))

    def test_load_after_a_prompt_that_followed_a_game_reconnects(self) -> None:
        notice = TitleNotice()
        self.assertIsNone(notice.game_loaded("LunesarAlundra", True))
        self.assertEqual(notice.note(True), TITLE_MESSAGE)
        self.assertEqual(
            notice.game_loaded("LunesarAlundra", True),
            f"{reconnectMsg} LunesarAlundra.",
        )

    def test_no_message_without_a_preceding_prompt(self) -> None:
        notice = TitleNotice()
        self.assertIsNone(notice.game_loaded("LunesarAlundra", True))
        self.assertIsNone(notice.game_loaded("LunesarAlundra", True))
        # A load screen with neither signature ends the wait flag only.
        self.assertIsNone(notice.note(False))
        self.assertIsNone(notice.game_loaded("LunesarAlundra", True))

    def test_one_message_per_title_prompt_episode(self) -> None:
        notice = TitleNotice()
        notice.game_loaded("LunesarAlundra", True)
        self.assertEqual(notice.note(True), TITLE_MESSAGE)
        self.assertIsNone(notice.note(True))
        self.assertEqual(
            notice.game_loaded("LunesarAlundra", True),
            f"{reconnectMsg} LunesarAlundra.",
        )
        self.assertIsNone(notice.game_loaded("LunesarAlundra", True))
        self.assertIsNone(notice.game_loaded("LunesarAlundra", True))
        # A later restart is a new episode and gets its own line.
        self.assertEqual(notice.note(True), TITLE_MESSAGE)
        self.assertEqual(
            notice.game_loaded("LunesarAlundra", True),
            f"{reconnectMsg} LunesarAlundra.",
        )
        self.assertIsNone(notice.game_loaded("LunesarAlundra", True))

    def test_load_while_disconnected_waits_for_the_login(self) -> None:
        notice = TitleNotice()
        notice.game_loaded("LunesarAlundra", True)
        self.assertEqual(notice.note(True), TITLE_MESSAGE)
        self.assertIsNone(notice.game_loaded("LunesarAlundra", False))
        # Later watches of the same loaded game, still disconnected, stay quiet.
        self.assertIsNone(notice.game_loaded("LunesarAlundra", False))
        self.assertEqual(
            notice.connected("LunesarAlundra"),
            f"{reconnectMsg} LunesarAlundra.",
        )
        # Once only.
        self.assertIsNone(notice.connected("LunesarAlundra"))
        self.assertIsNone(notice.game_loaded("LunesarAlundra", True))

    def test_pending_message_follows_the_slot_loaded_now(self) -> None:
        notice = TitleNotice()
        notice.game_loaded("LunesarAlundra", True)
        notice.note(True)
        self.assertIsNone(notice.game_loaded("LunesarAlundra", False))
        self.assertIsNone(notice.game_loaded("OtherSlot", False))
        self.assertIsNone(notice.connected("LunesarAlundra"))

    def test_pending_message_names_the_slot_loaded_now(self) -> None:
        notice = TitleNotice()
        notice.game_loaded("LunesarAlundra", True)
        notice.note(True)
        self.assertIsNone(notice.game_loaded("OtherSlot", False))
        self.assertEqual(
            notice.connected("OtherSlot"),
            f"{reconnectMsg} OtherSlot.",
        )

    def test_login_while_connected_again_before_it_prints_once(self) -> None:
        notice = TitleNotice()
        notice.game_loaded("LunesarAlundra", True)
        notice.note(True)
        self.assertIsNone(notice.game_loaded("LunesarAlundra", False))
        self.assertEqual(
            notice.game_loaded("LunesarAlundra", True),
            f"{reconnectMsg} LunesarAlundra.",
        )
        self.assertIsNone(notice.connected("LunesarAlundra"))

    def test_cancel_drops_a_pending_message(self) -> None:
        notice = TitleNotice()
        notice.game_loaded("LunesarAlundra", True)
        notice.note(True)
        self.assertIsNone(notice.game_loaded("LunesarAlundra", False))
        notice.cancel()
        self.assertIsNone(notice.connected("LunesarAlundra"))
        self.assertIsNone(notice.game_loaded("LunesarAlundra", True))

    def test_new_title_prompt_drops_a_pending_message(self) -> None:
        notice = TitleNotice()
        notice.game_loaded("LunesarAlundra", True)
        notice.note(True)
        self.assertIsNone(notice.game_loaded("LunesarAlundra", False))
        self.assertEqual(notice.note(True), TITLE_MESSAGE)
        self.assertIsNone(notice.connected("LunesarAlundra"))

    def test_login_with_no_loaded_slot_drops_a_pending_message(self) -> None:
        notice = TitleNotice()
        notice.game_loaded("LunesarAlundra", True)
        notice.note(True)
        self.assertIsNone(notice.game_loaded("LunesarAlundra", False))
        self.assertIsNone(notice.connected(None))
        self.assertIsNone(notice.connected("LunesarAlundra"))

    def test_first_load_while_disconnected_owes_nothing(self) -> None:
        notice = TitleNotice()
        notice.note(True)
        self.assertIsNone(notice.game_loaded("LunesarAlundra", False))
        self.assertIsNone(notice.connected("LunesarAlundra"))


# Client-level reconnect checks. The Archipelago modules client.py imports are
# replaced with small stand-ins, so this stays standalone.
import asyncio
import logging


def _install_stand_ins() -> None:
    worlds = types.ModuleType("worlds")
    worlds.__path__ = []
    bizhawk = types.ModuleType("worlds._bizhawk")

    class RequestFailedError(Exception):
        pass

    class ConnectorError(Exception):
        pass

    async def read(ctx, requests):
        raise NotImplementedError

    bizhawk.RequestFailedError = RequestFailedError
    bizhawk.ConnectorError = ConnectorError
    bizhawk.read = read
    bizhawk_client = types.ModuleType("worlds._bizhawk.client")

    class BizHawkClient:
        def __init__(self) -> None:
            pass

    bizhawk_client.BizHawkClient = BizHawkClient
    net_utils = types.ModuleType("NetUtils")

    class ClientStatus:
        pass

    net_utils.ClientStatus = ClientStatus
    utils = types.ModuleType("Utils")

    def async_start(coro, *args, **kwargs):
        # The real helper schedules the coroutine on the client loop. There is
        # no loop here, so close it instead of dropping it un-awaited, which
        # would warn "coroutine was never awaited" when it is collected.
        coro.close()

    utils.async_start = async_start
    for name, module in {
        "worlds": worlds,
        "worlds._bizhawk": bizhawk,
        "worlds._bizhawk.client": bizhawk_client,
        "NetUtils": net_utils,
        "Utils": utils,
    }.items():
        sys.modules.setdefault(name, module)


_install_stand_ins()

from alundra import client as alundra_client  # noqa: E402
from alundra.placement import apworld_version, pinned_randomizer_version  # noqa: E402
from alundra.slot import SLOT_MAIN_RAM, SLOT_SIZE  # noqa: E402

TITLE_PROMPT = "Start a new game or load a save to connect."


def _slot_block(player: str = "LunesarAlundra", seed: int = 7) -> bytes:
    block = bytearray(SLOT_SIZE)
    block[:4] = b"ALAP"
    block[4:6] = (1).to_bytes(2, "little")
    block[8:12] = seed.to_bytes(4, "little")
    randomizer = pinned_randomizer_version().encode()
    apworld = apworld_version().encode()
    block[0x0C:0x0C + len(randomizer)] = randomizer
    block[0x1C:0x1C + len(apworld)] = apworld
    block[0x2C:0x2C + len(player)] = player.encode()
    return bytes(block)


class _Memory:
    """MainRAM contents for the title screen, the load, and gameplay."""

    def __init__(self) -> None:
        self.state = "title"
        self.fail = False

    def _slices(self) -> tuple[bytes, bytes, bytes, bytes]:
        if self.state == "title":
            return b"\0" * 4, b"\0" * SLOT_SIZE, TITLE_SIG, b"PS-X EXE"
        if self.state == "loading":
            return b"\0" * 4, b"\0" * SLOT_SIZE, b"\0" * 31, b"PS-X EXE"
        if self.state == "other":
            return alundra_client._TRY_INCREASE_PROLOGUE, _slot_block("OtherSlot"), b"\0" * 31, b"PS-X EXE"
        if self.state == "vanilla":
            return alundra_client._TRY_INCREASE_PROLOGUE, b"\0" * SLOT_SIZE, b"\0" * 31, b"PS-X EXE"
        return alundra_client._TRY_INCREASE_PROLOGUE, _slot_block(), b"\0" * 31, b"PS-X EXE"


class _Socket:
    def __init__(self) -> None:
        self.open = True
        self.closed = False


class _Server:
    def __init__(self) -> None:
        self.socket = _Socket()


class _Ctx:
    def __init__(self) -> None:
        self.bizhawk_ctx = None
        self.auth = None
        # Set by the Connected packet, cleared when the connection closes.
        self.slot = None
        self.server = None
        self.game = None
        self.items_handling = None
        self.rom_hash = "hash"
        self.slot_data: dict = {}
        self.checked_locations: set = set()
        self.missing_locations: set = set()
        self.finished_game = False
        self.items_received: list = []

    async def disconnect(self) -> None:
        self.auth = None
        self.slot = None
        self.server = None


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())


class ClientReconnectTests(unittest.TestCase):
    def setUp(self) -> None:
        self.memory = _Memory()
        memory = self.memory

        async def read(ctx, requests):
            if memory.fail:
                raise alundra_client.bizhawk.RequestFailedError("paused")
            prologue, block, sig, header = memory._slices()
            table = {
                alundra_client._TRY_INCREASE: prologue,
                SLOT_MAIN_RAM: block,
                TITLE_SIG_MAIN_RAM: sig,
                PSX_EXE_HEADER_MAIN_RAM: header,
            }
            return [table.get(address, b"\0" * length) for address, length, _ in requests]

        self._original_read = alundra_client.bizhawk.read
        alundra_client.bizhawk.read = read
        self.capture = _Capture()
        alundra_client.logger.addHandler(self.capture)
        self._level = alundra_client.logger.level
        alundra_client.logger.setLevel(logging.INFO)
        self.client = alundra_client.AlundraClient()
        self.ctx = _Ctx()

    def tearDown(self) -> None:
        alundra_client.bizhawk.read = self._original_read
        alundra_client.logger.removeHandler(self.capture)
        alundra_client.logger.setLevel(self._level)

    def lines(self) -> list[str]:
        lines = list(self.capture.lines)
        self.capture.lines.clear()
        return lines

    def watch(self, state: str | None = None, ticks: int = 1) -> list[str]:
        if state is not None:
            self.memory.state = state

        async def run() -> None:
            for _ in range(ticks):
                await self.client.game_watcher(self.ctx)

        asyncio.run(run())
        return self.lines()

    def first_connect_through_set_auth(self) -> None:
        self.memory.state = "title"
        self.assertTrue(asyncio.run(self.client.validate_rom(self.ctx)))
        self.assertEqual(self.lines(), [])
        self.assertEqual(self.watch(), [TITLE_PROMPT])

        async def run() -> None:
            task = asyncio.create_task(self.client.set_auth(self.ctx))
            await asyncio.sleep(0.05)
            self.memory.state = "loading"
            await asyncio.sleep(0.6)
            self.memory.state = "game"
            await asyncio.wait_for(task, 5)

        asyncio.run(run())
        # Archipelago's own login line covers the first connect.
        self.assertEqual(self.server_login(self.client._slot.player, 7), ["Logged in as LunesarAlundra."])
        self.assertEqual(self.watch(ticks=3), [])

    def server_login(self, player: str, seed: int) -> list[str]:
        """The Connected packet arrives for this slot, as the server sends it."""
        self.ctx.auth = player
        self.ctx.slot = 1
        self.ctx.server = _Server()
        self.ctx.slot_data = {"seed": seed}
        self.client.on_package(self.ctx, "Connected", {})
        return self.lines()

    def server_drop(self) -> None:
        """The server connection closes, which clears auth, slot, and server."""
        self.ctx.auth = None
        self.ctx.slot = None
        self.ctx.server = None

    def set_auth_until_game(self, state: str = "game") -> None:
        async def run() -> None:
            task = asyncio.create_task(self.client.set_auth(self.ctx))
            await asyncio.sleep(0.05)
            self.memory.state = state
            await asyncio.wait_for(task, 5)

        asyncio.run(run())

    def test_reconnect_line_after_the_title_prompt_when_still_connected(self) -> None:
        self.first_connect_through_set_auth()
        self.assertEqual(self.watch("title", ticks=2), [TITLE_PROMPT])
        self.assertEqual(self.watch("loading"), [])
        self.assertEqual(
            self.watch("game", ticks=3),
            [f"{reconnectMsg} LunesarAlundra."],
        )
        self.assertEqual(self.ctx.auth, "LunesarAlundra")

    def test_no_reconnect_line_without_a_preceding_prompt(self) -> None:
        self.first_connect_through_set_auth()
        # Gameplay continues, and a load screen without the title signature
        # does not print the prompt.
        self.assertEqual(self.watch("game", ticks=2), [])
        self.assertEqual(self.watch("loading", ticks=2), [])
        self.assertEqual(self.watch("game", ticks=2), [])

    def test_no_reconnect_line_on_a_read_error_pause(self) -> None:
        self.first_connect_through_set_auth()
        self.memory.fail = True
        self.assertEqual(self.watch(ticks=3), [])
        self.memory.fail = False
        self.assertEqual(self.watch(ticks=2), [])
        # A pause during the title prompt does not end or repeat the episode.
        self.assertEqual(self.watch("title"), [TITLE_PROMPT])
        self.memory.fail = True
        self.assertEqual(self.watch(ticks=2), [])
        self.memory.fail = False
        self.assertEqual(self.watch("title"), [])
        self.assertEqual(
            self.watch("game", ticks=2),
            [f"{reconnectMsg} LunesarAlundra."],
        )

    def test_disconnected_load_waits_and_the_login_says_reconnected_once(self) -> None:
        self.first_connect_through_set_auth()
        for _ in range(2):
            self.assertEqual(self.watch("title", ticks=2), [TITLE_PROMPT])
            # The server connection dropped while on the title screen.
            self.server_drop()
            self.set_auth_until_game()
            # set_auth only chose the slot name. The login has not completed.
            self.assertEqual(self.lines(), [])
            self.assertEqual(self.watch(ticks=3), [])
            self.assertEqual(
                self.server_login("LunesarAlundra", 7),
                [
                    "Logged in as LunesarAlundra.",
                    f"{reconnectMsg} LunesarAlundra.",
                ],
            )
            self.assertEqual(self.watch(ticks=3), [])
            self.assertEqual(self.server_login("LunesarAlundra", 7), ["Logged in as LunesarAlundra."])

    def test_other_slot_loaded_while_disconnected_says_nothing_until_connected(self) -> None:
        self.first_connect_through_set_auth()
        self.assertEqual(self.watch("title", ticks=2), [TITLE_PROMPT])
        self.server_drop()
        # A different slot loads while disconnected. It replaces the cached slot.
        lines = self.watch("other", ticks=3)
        self.assertEqual(lines, [])
        self.assertEqual(self.client._slot.player, "OtherSlot")
        self.assertEqual(
            self.server_login("OtherSlot", 7),
            [
                "Logged in as OtherSlot.",
                f"{reconnectMsg} OtherSlot.",
            ],
        )
        self.assertEqual(self.watch("other", ticks=2), [])

    def test_auth_chosen_but_not_logged_in_is_not_connected(self) -> None:
        self.first_connect_through_set_auth()
        self.assertEqual(self.watch("title", ticks=2), [TITLE_PROMPT])
        # The name is set, but no Connected packet has arrived.
        self.ctx.slot = None
        self.ctx.server = None
        self.assertEqual(self.watch("game", ticks=3), [])
        self.assertEqual(
            self.server_login("LunesarAlundra", 7),
            [
                "Logged in as LunesarAlundra.",
                f"{reconnectMsg} LunesarAlundra.",
            ],
        )

    def test_closed_socket_is_not_connected(self) -> None:
        self.first_connect_through_set_auth()
        self.assertEqual(self.watch("title", ticks=2), [TITLE_PROMPT])
        self.ctx.server.socket.closed = True
        self.ctx.server.socket.open = False
        self.assertEqual(self.watch("game", ticks=3), [])

    def test_mismatch_after_the_prompt_does_not_say_reconnected(self) -> None:
        self.first_connect_through_set_auth()
        self.assertEqual(self.watch("title"), [TITLE_PROMPT])
        lines = self.watch("other")
        self.assertEqual(len(lines), 1)
        self.assertIn("Disconnecting.", lines[0])
        self.assertIsNone(self.ctx.auth)

    def test_mismatch_clears_a_pending_reconnect(self) -> None:
        self.first_connect_through_set_auth()
        self.assertEqual(self.watch("title", ticks=2), [TITLE_PROMPT])
        self.server_drop()
        self.assertEqual(self.watch("game", ticks=2), [])
        # The slot name is chosen for a login that has not completed, and a
        # different slot is loaded. That is a mismatch.
        self.ctx.auth = "LunesarAlundra"
        lines = self.watch("other")
        self.assertEqual(len(lines), 1)
        self.assertIn("Disconnecting.", lines[0])
        # The mismatch dropped the cached slot, so a later login has no slot
        # to reconnect to and must not say reconnected.
        self.server_drop()
        lines = self.server_login("OtherSlot", 7)
        self.assertFalse(any("reconnected" in line for line in lines), lines)

    def test_incompatible_disc_clears_a_pending_reconnect(self) -> None:
        self.first_connect_through_set_auth()
        self.assertEqual(self.watch("title", ticks=2), [TITLE_PROMPT])
        self.server_drop()
        self.assertEqual(self.watch("game", ticks=2), [])
        self.assertEqual(
            self.watch("vanilla", ticks=2),
            ["This disc has no Alundra slot block. The handler leaves it alone."],
        )
        # The same slot loads again while still disconnected. The episode was
        # cancelled, so nothing is owed.
        self.assertEqual(self.watch("game", ticks=2), [])
        self.assertEqual(self.server_login("LunesarAlundra", 7), ["Logged in as LunesarAlundra."])

    def test_new_title_prompt_clears_a_pending_reconnect(self) -> None:
        self.first_connect_through_set_auth()
        self.assertEqual(self.watch("title", ticks=2), [TITLE_PROMPT])
        self.server_drop()
        self.assertEqual(self.watch("game", ticks=2), [])
        # Back to the title screen before connecting.
        self.assertEqual(self.watch("title", ticks=2), [TITLE_PROMPT])
        self.assertEqual(self.server_login("LunesarAlundra", 7), ["Logged in as LunesarAlundra."])

    def test_seed_mismatch_on_login_clears_a_pending_reconnect(self) -> None:
        self.first_connect_through_set_auth()
        self.assertEqual(self.watch("title", ticks=2), [TITLE_PROMPT])
        self.server_drop()
        self.assertEqual(self.watch("game", ticks=2), [])
        lines = self.server_login("LunesarAlundra", 8)
        self.assertEqual(len(lines), 1)
        self.assertIn("Disconnecting.", lines[0])
        self.server_drop()
        self.assertEqual(self.server_login("LunesarAlundra", 7), ["Logged in as LunesarAlundra."])

    def test_pending_reconnect_survives_a_read_error_pause(self) -> None:
        self.first_connect_through_set_auth()
        self.assertEqual(self.watch("title", ticks=2), [TITLE_PROMPT])
        self.server_drop()
        self.assertEqual(self.watch("game", ticks=2), [])
        self.memory.fail = True
        self.assertEqual(self.watch(ticks=2), [])
        self.memory.fail = False
        self.assertEqual(
            self.server_login("LunesarAlundra", 7),
            [
                "Logged in as LunesarAlundra.",
                f"{reconnectMsg} LunesarAlundra.",
            ],
        )


if __name__ == "__main__":
    unittest.main()
