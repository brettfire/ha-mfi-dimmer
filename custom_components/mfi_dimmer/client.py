"""Talk to an mFi-LD in-wall dimmer over one persistent SSH connection."""

from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, replace

import asyncssh

CONNECT_TIMEOUT = 10
COMMAND_TIMEOUT = 3

# Dropbear 0.51 drops the connection when offered a long algorithm list, so
# offer only what it supports instead of extending the library defaults.
_ALGORITHMS = {
    "kex_algs": ["diffie-hellman-group14-sha1", "diffie-hellman-group1-sha1"],
    "server_host_key_algs": ["ssh-rsa"],
    "encryption_algs": ["aes128-ctr", "aes128-cbc", "3des-cbc"],
    "mac_algs": ["hmac-sha1"],
    "compression_algs": ["none"],
}

# On firmware 2.1.8, reading the dimmer mode or level within about 0.15 s of a change
# to the output, whoever made it, can make the switch undo that change. Reading the
# output and power is safe. So poll those two, never read the mode and level straight
# after a command, and otherwise read them only now and then.
DETAIL_INTERVAL = 10


def _read_command(*files: str) -> str:
    return f"cd /proc/power && for f in {' '.join(files)}; do v=; read v < $f; echo $v; done"


_READ = _read_command("output1", "active_pwr1", "dimmer_mode1", "dimmer_value1")
_READ_QUICK = _read_command("output1", "active_pwr1")
_INFO = "cat /etc/board.inc /etc/version; ls /proc/power"


class MfiError(Exception):
    """The switch could not be reached or gave an unusable answer."""


class MfiAuthError(MfiError):
    """The switch refused the login, or is not the switch we paired with."""


class MfiUnsupportedError(MfiError):
    """The device is not an in-wall dimmer."""


@dataclass(frozen=True)
class MfiInfo:
    """Fixed facts about the switch."""

    mac: str
    firmware: str
    host_key: str


@dataclass(frozen=True)
class MfiState:
    """Current state of the light."""

    is_on: bool
    dimmable: bool
    level: int
    power: float


def parse_state(output: str, known: MfiState | None = None) -> MfiState:
    """Parse a full read, or a quick read on top of the last known state."""
    try:
        is_on, power, *detail = (line.strip() for line in output.splitlines())
        if known is None:
            mode, level = detail
            dimmable = mode == "dimmer"
            percent = min(100, max(0, int(level)))
        else:
            () = detail
            dimmable, percent = known.dimmable, known.level
        return MfiState(
            is_on=int(is_on) != 0,
            dimmable=dimmable,
            level=percent,
            # The raw reading has nine decimals and never repeats; rounding
            # keeps a steady light from logging a new value every second.
            power=round(float(power), 1),
        )
    except ValueError as err:
        raise MfiError(f"Unexpected answer from the switch: {output!r}") from err


class MfiClient:
    """Client that keeps one shell open and reconnects when it drops.

    Commands go through a single long-lived shell because Dropbear 0.51 often
    stalls for about 0.6 s when each command gets its own channel.
    """

    def __init__(
        self,
        host: str,
        username: str,
        password: str,
        host_key: str | None = None,
        port: int = 22,
    ) -> None:
        """Without a host_key any device is accepted; use that only to pair."""
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._host_key = host_key
        self._conn: asyncssh.SSHClientConnection | None = None
        self._shell: asyncssh.SSHClientProcess[str] | None = None
        self._sequence = 0
        self._state: MfiState | None = None
        self._detail_due = 0.0
        self._wanted: bool | None = None
        self._last_level = 0
        self._lock = asyncio.Lock()

    async def _connect(self) -> asyncssh.SSHClientConnection:
        known_hosts = None
        if self._host_key:
            known_hosts = ([asyncssh.import_public_key(self._host_key)], [], [])
        try:
            async with asyncio.timeout(CONNECT_TIMEOUT):
                return await asyncssh.connect(
                    self._host,
                    self._port,
                    username=self._username,
                    password=self._password,
                    known_hosts=known_hosts,
                    config=None,
                    client_keys=None,
                    agent_path=None,
                    preferred_auth="password",
                    **_ALGORITHMS,
                )
        except asyncssh.PermissionDenied as err:
            raise MfiAuthError("The switch refused the username or password") from err
        except asyncssh.HostKeyNotVerifiable as err:
            raise MfiAuthError("The switch's identity has changed") from err
        except (OSError, TimeoutError, asyncssh.Error) as err:
            raise MfiError(f"Cannot connect to the switch: {err!r}") from err

    def _drop(self) -> None:
        if self._conn:
            self._conn.abort()
        self._conn = self._shell = None

    async def _execute(self, command: str) -> tuple[str, int]:
        """Run one command line in the shell and return its output and status."""
        if self._conn is None:
            self._conn = await self._connect()
        async with asyncio.timeout(COMMAND_TIMEOUT):
            if self._shell is None:
                self._shell = await self._conn.create_process("/bin/sh")
            self._sequence += 1
            marker = f"mfi-end-{self._sequence} "
            self._shell.stdin.write(f"{{ {command}; }} 2>&1; echo '{marker}'$?\n")
            output = await self._shell.stdout.readuntil(marker)
            status = await self._shell.stdout.readuntil("\n")
        return output.removesuffix(marker), int(status)

    async def _run(self, command: str) -> str:
        """Run a command, reconnecting once if the open connection has died.

        Every command sets absolute values, so repeating one is harmless.
        """
        async with self._lock:
            retry = self._conn is not None
            while True:
                try:
                    output, status = await self._execute(command)
                except (OSError, EOFError, TimeoutError, asyncssh.Error) as err:
                    self._drop()
                    if not retry:
                        raise MfiError(
                            f"Lost the connection to the switch: {err!r}"
                        ) from err
                    retry = False
                except asyncio.CancelledError:
                    # The answer would otherwise be read by the next command.
                    self._drop()
                    raise
                else:
                    if status:
                        raise MfiError(
                            f"The switch rejected a command: {output.strip()}"
                        )
                    return output

    async def info(self) -> MfiInfo:
        """Identify the switch, and check it is an in-wall dimmer."""
        output = await self._run(_INFO)
        mac = re.search(r'\$board_hwaddr="([0-9A-Fa-f]{12})"', output)
        firmware = re.search(r"^MF\.(\S+)$", output, re.MULTILINE)
        if not mac or not re.search(r"^dimmer_value1$", output, re.MULTILINE):
            raise MfiUnsupportedError("Not an mFi in-wall dimmer")
        assert self._conn
        key = self._conn.get_server_host_key()
        assert key
        return MfiInfo(
            mac=mac[1].lower(),
            firmware=firmware[1] if firmware else "unknown",
            host_key=key.export_public_key("openssh").decode().strip(),
        )

    async def read(self, full: bool = False) -> MfiState:
        """Read the state; the mode and level may be a few seconds old unless full."""
        if full or self._state is None or time.monotonic() >= self._detail_due:
            self._state = parse_state(await self._run(_READ))
            self._detail_due = time.monotonic() + DETAIL_INTERVAL
        else:
            self._state = parse_state(await self._run(_READ_QUICK), self._state)
        return self._state

    async def _command(
        self, on: bool, level: int | None = None, dimmable: bool | None = None
    ) -> MfiState:
        """Run a command and return the new state without reading the level back."""
        known = self._state or await self.read()
        self._wanted = on
        steps = []
        if dimmable is not None:
            known = replace(known, dimmable=dimmable)
            mode = "dimmer" if dimmable else "switch"
            steps.append(f"echo {mode} > /proc/power/dimmer_mode1")
        if level is not None:
            known = replace(known, level=level)
            # Level first, so the light never flashes at the old brightness.
            steps.append(f"echo {level} > /proc/power/dimmer_value1")
        steps.append(f"echo {int(on)} > /proc/power/output1")
        # Set before running, so a failed command also delays the next full read.
        self._detail_due = time.monotonic() + DETAIL_INTERVAL
        output = await self._run(" && ".join([*steps, _READ_QUICK]))
        self._state = parse_state(output, known)
        return self._state

    async def turn_on(self, level: int | None = None) -> MfiState:
        """Turn on, optionally at a level from 1 to 100, and return the new state."""
        return await self._command(
            True, None if level is None else min(100, max(1, int(level)))
        )

    async def turn_off(self) -> MfiState:
        """Turn off and return the new state."""
        return await self._command(False)

    async def set_dimmable(self, dimmable: bool) -> MfiState:
        """Switch between dimmer and plain on/off mode, keeping the light as it was."""
        known = self._state or await self.read()
        # Writing the mode, even unchanged, turns the light off.
        if known.dimmable == dimmable:
            return known
        if not dimmable:
            self._last_level = known.level
            return await self._command(known.is_on, dimmable=False)
        # The switch forgets the level while in switch mode.
        return await self._command(known.is_on, self._last_level or 100, dimmable=True)

    async def confirm(self) -> tuple[MfiState, bool]:
        """Repeat the last command if the switch undid it; tell whether it had to.

        The check and the repeat are one shell line, so a newer command always
        runs after it and wins.
        """
        known = self._state or await self.read()
        wanted = int(known.is_on if self._wanted is None else self._wanted)
        output = await self._run(
            f"read v < /proc/power/output1; if [ $v = {wanted} ]; then echo kept; "
            f"else echo {wanted} > /proc/power/output1; echo repeated; fi; {_READ_QUICK}"
        )
        verdict, _, rest = output.partition("\n")
        self._detail_due = time.monotonic() + DETAIL_INTERVAL
        self._state = parse_state(rest, known)
        return self._state, verdict == "repeated"

    async def close(self) -> None:
        """Close the connection."""
        async with self._lock:
            if self._conn:
                self._conn.close()
            self._conn = self._shell = None
