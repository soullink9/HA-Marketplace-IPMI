"""The BMC client with the real pyghmi, against pyghmi's own test BMC (pyghmi.cmd.fakebmc) on this machine.

The other tests point pyghmi at the fakes in fake_bmc.py, so they can't catch pyghmi's own behaviour. This one logs
in the way Home Assistant does: the config flow logs in, reads the board and logs out, then the entry logs in again
straight away. With pyghmi 1.6.19 that second login used to fail with "'<' not supported between instances of
'float' and 'NoneType'" (pyghmi handed back the session the first client had logged out of).

Why it runs in other processes: pyghmi keeps its sessions and an I/O thread per process, and a BMC in the same
process as the client stalls it, so the test BMC gets a process of its own and so does the client (which also keeps
pyghmi's thread and sockets out of the pytest process, where Home Assistant's test plugin forbids both). Talks only
to 127.0.0.1.
"""

import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import types

ROOT = Path(__file__).resolve().parents[1]


def test_login_again_after_logout() -> None:
    """Run the client checks (the `--client` mode below) in a fresh process; they print what failed."""
    result = subprocess.run(
        [sys.executable, __file__, "--client"], capture_output=True, text=True, timeout=120, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr


def serve_bmc(port: int) -> None:
    """pyghmi's fake BMC on 127.0.0.1 (its own constructor listens on every address), until the process is killed."""
    from pyghmi.cmd import fakebmc  # noqa: PLC0415  (only in the BMC's own process)

    class TestBmc(fakebmc.FakeBmc):
        def __init__(self):
            fakebmc.bmc.Bmc.__init__(self, {"admin": "secret"}, port, address="127.0.0.1")
            self.powerstate = "off"
            self.bootdevice = "default"

    TestBmc().listen()


def free_port() -> int:
    """A UDP port nothing on 127.0.0.1 is using."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def check_client() -> list[str]:
    """Start the test BMC, log in the way Home Assistant does, and return what failed."""
    from pyghmi.ipmi.private import session as pyghmi_session  # noqa: PLC0415

    # Import the client without the package's __init__.py, which would set up the whole integration.
    for name, path in (
        ("custom_components", ROOT / "custom_components"),
        ("custom_components.ipmi", ROOT / "custom_components" / "ipmi"),
    ):
        package = types.ModuleType(name)
        package.__path__ = [str(path)]
        sys.modules[name] = package
    from custom_components.ipmi import client as ipmi_client  # noqa: PLC0415

    # pyghmi's test BMC only offers SHA-1 integrity, which pyghmi only falls back to after a real BMC's SHA-256
    # offer; make the client ask for SHA-1 straight away. Test-only: the integration itself is unchanged.
    open_request = pyghmi_session.Session._open_rmcpplus_request  # noqa: SLF001

    def sha1_request(self):
        self.attemptedhash = 1
        return open_request(self)

    pyghmi_session.Session._open_rmcpplus_request = sha1_request  # noqa: SLF001

    failures: list[str] = []
    port = free_port()
    bmc = subprocess.Popen([sys.executable, __file__, "--bmc", str(port)], stdout=subprocess.DEVNULL)
    try:
        time.sleep(1)

        def connect():
            return ipmi_client.IpmiClient("127.0.0.1", port, "admin", "secret")

        flow = connect()
        if flow.read_info().bmc_firmware is None:
            failures.append("the config flow's login didn't read the BMC")
        flow.close()

        entry = connect()
        try:
            entry.read(slow=True)
        except ipmi_client.IpmiError as error:
            return [f"logging in again right after a logout failed (Home Assistant's setup): {error}"]
        entry.power("on")
        if not entry.read(slow=False).chassis.power_on:
            failures.append("power on, over the new session, didn't take")
        entry.close()

        again = connect()  # a reload: unload logs out, setup logs in again
        if not again.read(slow=False).chassis.power_on:
            failures.append("logging in again after another logout (a reload) failed")
        again.close()

        if any(key[0] == "127.0.0.1" for key in pyghmi_session.Session.initting_sessions):
            failures.append("a logged-out session is left for pyghmi to hand out")
    finally:
        bmc.kill()
    return failures


if __name__ == "__main__":
    if sys.argv[1:2] == ["--bmc"]:
        serve_bmc(int(sys.argv[2]))
    failed = check_client()
    print("\n".join(failed) or "All checks passed.")
    sys.stdout.flush()
    os._exit(1 if failed else 0)  # pyghmi's I/O thread would otherwise keep the process alive
