"""The BMC client with the real pyghmi, against pyghmi's own test BMC (pyghmi.cmd.fakebmc) on this machine.

The other client tests use a stand-in for pyghmi, so they can't catch pyghmi's own behaviour. This one logs in the
way Home Assistant does: the config flow logs in, reads the board and logs out, then the entry logs in again
straight away. With pyghmi 1.6.19 that second login used to fail with "'<' not supported between instances of
'float' and 'NoneType'" (pyghmi handed back the session the first client had logged out of).

Needs pyghmi (requirements-ci.txt installs the version the manifest pins). Talks only to 127.0.0.1.

Run:  python3 tests/test_pyghmi.py   (prints PASS/FAIL per check, exits non-zero if any failed)
"""

import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import types

sys.dont_write_bytecode = True  # keep __pycache__ out of the repository (and out of the release zip)
ROOT = Path(__file__).resolve().parents[1]

from pyghmi.cmd import fakebmc  # noqa: E402
from pyghmi.ipmi.private import session as pyghmi_session  # noqa: E402

for name, path in (
    ("custom_components", ROOT / "custom_components"),
    ("custom_components.ipmi", ROOT / "custom_components" / "ipmi"),
):
    package = types.ModuleType(name)
    package.__path__ = [str(path)]
    sys.modules[name] = package
from custom_components.ipmi import client as ipmi_client  # noqa: E402

FAILURES = []


def check(ok, message):
    """Print one result and remember failures."""
    print(("PASS " if ok else "FAIL ") + message)
    if not ok:
        FAILURES.append(message)


# pyghmi's test BMC only offers SHA-1 integrity, which pyghmi only falls back to after a real BMC's SHA-256 offer;
# make the client ask for SHA-1 straight away. Test-only: the integration itself is unchanged.
_open_request = pyghmi_session.Session._open_rmcpplus_request  # noqa: SLF001


def _sha1_request(self):
    self.attemptedhash = 1
    return _open_request(self)


pyghmi_session.Session._open_rmcpplus_request = _sha1_request  # noqa: SLF001


def serve_bmc(port):
    """pyghmi's fake BMC on 127.0.0.1 (its own constructor listens on every address). Runs in its own process:
    pyghmi's session machinery is shared within a process, so a BMC in the same process as the client stalls it.
    """

    class TestBmc(fakebmc.FakeBmc):
        def __init__(self):
            fakebmc.bmc.Bmc.__init__(self, {"admin": "secret"}, port, address="127.0.0.1")
            self.powerstate = "off"
            self.bootdevice = "default"

    TestBmc().listen()


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def run():
    port = free_port()
    bmc = subprocess.Popen([sys.executable, __file__, "--bmc", str(port)], stdout=subprocess.DEVNULL)  # noqa: S603
    try:
        time.sleep(1)
        _run(port)
    finally:
        bmc.kill()


def _run(port):
    def connect():
        return ipmi_client.IpmiClient("127.0.0.1", port, "admin", "secret")

    flow = connect()
    info = flow.read_info()
    check(info.bmc_firmware is not None, f"the config flow's login reads the BMC ({info.bmc_firmware})")
    flow.close()

    entry = connect()
    try:
        data = entry.read(slow=True)
        check(data.chassis is not None, "logging in again right after a logout works (Home Assistant's setup)")
    except ipmi_client.IpmiError as error:
        check(False, f"logging in again right after a logout works (Home Assistant's setup): {error}")
        return

    entry.power("on")
    check(entry.read(slow=False).chassis.power_on, "power on, over the new session")
    entry.close()

    again = connect()  # a reload: unload logs out, setup logs in again
    check(again.read(slow=False).chassis.power_on, "and again after another logout (a reload)")
    again.close()

    check(
        not any(key[0] == "127.0.0.1" for key in pyghmi_session.Session.initting_sessions),
        "no logged-out session is left for pyghmi to hand out",
    )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--bmc"]:
        serve_bmc(int(sys.argv[2]))
    run()
    print(f"\n{len(FAILURES)} failed" if FAILURES else "\nAll checks passed.")
    sys.stdout.flush()
    os._exit(1 if FAILURES else 0)  # pyghmi's I/O thread would otherwise keep the process alive
