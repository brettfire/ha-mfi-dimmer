"""A stand-in switch: a real SSH server limited to Dropbear 0.51's algorithms,
running the integration's real shell commands against a folder of state files."""

import asyncio
import pathlib
import tempfile

import asyncssh

MAC = "0418d6000001"


def _mode_side_effects(line):
    """Any mode write turns the output off; switch mode also forgets the level."""
    p = "/proc/power/"
    for mode, extra in (("dimmer", ""), ("switch", f"echo 0 > {p}dimmer_value1; ")):
        write = f"echo {mode} > {p}dimmer_mode1"
        line = line.replace(write, f"{{ {write}; {extra}echo 0 > {p}output1; }}")
    return line


class Server(asyncssh.SSHServer):
    def __init__(s, sw):
        s.sw = sw

    def connection_made(s, conn):
        s.sw.conns.append(conn)

    def begin_auth(s, user):
        return True

    def password_auth_supported(s):
        return True

    def validate_password(s, user, pw):
        s.sw.logins += 1
        return user == "ubnt" and pw == s.sw.password


class FakeSwitch:
    def __init__(s, dimmer=True):
        s.dir = pathlib.Path(tempfile.mkdtemp())
        (s.dir / "power").mkdir()
        (s.dir / "etc").mkdir()
        s.password = "p&ss 'w\"0rd"
        s.conns = []
        s.logins = 0
        s.commands = []
        s.hang = s.cut_before_answer = False
        s.undo = 0
        s.port = 0
        s.key = asyncssh.generate_private_key("ssh-rsa", key_size=2048)
        s.set("output1", 1)
        s.set("active_pwr1", "2.937247157")
        if dimmer:
            s.set("dimmer_mode1", " dimmer")
            s.set("dimmer_value1", 40)
        (s.dir / "etc/board.inc").write_text(
            f'<?\n$board_name="Dimmer Switch";\n$board_hwaddr="{MAC.upper()}";\n>\n'
        )
        (s.dir / "etc/version").write_text("MF.v2.1.8\n")

    def set(s, n, v):
        (s.dir / "power" / n).write_text(f"{v}\n")

    def get(s, n):
        return (s.dir / "power" / n).read_text().strip()

    async def start(s):
        s.srv = await asyncssh.create_server(
            lambda: Server(s),
            "127.0.0.1",
            s.port,
            server_host_keys=[s.key],
            process_factory=s.proc,
            kex_algs=["diffie-hellman-group1-sha1"],
            encryption_algs=["aes128-cbc", "3des-cbc"],
            mac_algs=["hmac-sha1"],
        )
        s.port = s.srv.sockets[0].getsockname()[1]
        return s

    async def proc(s, p):
        """Like the switch: a long-lived /bin/sh fed one line at a time."""
        assert p.command == "/bin/sh", p.command
        sh = await asyncio.create_subprocess_exec(
            "/bin/sh", stdin=-1, stdout=-1, stderr=-1
        )

        async def pump():
            while d := await sh.stdout.read(4096):
                if s.cut_before_answer:
                    s.cut_before_answer = False
                    s.cut()
                    return
                p.stdout.write(d.decode())

        t = asyncio.create_task(pump())
        try:
            async for line in p.stdin:
                s.commands.append(line)
                if s.hang:
                    continue
                if s.undo and "> /proc/power/output1" in line:
                    old = s.get("output1")
                    s.undo -= 1
                    asyncio.get_running_loop().call_later(0.1, s.set, "output1", old)
                sh.stdin.write(
                    _mode_side_effects(line)
                    .replace("/proc/power", str(s.dir / "power"))
                    .replace("/etc/", f"{s.dir}/etc/")
                    .encode()
                )
        except asyncssh.Error:
            pass
        finally:
            sh.stdin.close()
            await sh.wait()
            t.cancel()
            p.exit(0)

    def cut(s):
        for c in s.conns:
            c.abort()
        s.conns.clear()

    async def stop(s):
        s.srv.close()
        s.cut()
        await s.srv.wait_closed()
