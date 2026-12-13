"""The RMCP+ session (custom_components/ipmi/rmcp.py) over a real UDP socket on 127.0.0.1.

Two BMCs to talk to:
- pyghmi's test BMC (pyghmi.cmd.fakebmc, from OpenStack's IPMI library), in a process of its own: an independent
  implementation of the BMC side, so logging in, encryption and signing are checked against someone else's reading of
  the specification, with both cipher suites.
- StrictBmc below, in this process: the BMC side written out step by step, for what pyghmi's BMC can't be made to do
  (refuse a cipher suite or a privilege level, answer with a bad signature, say nothing at all).
"""

import asyncio
from collections.abc import AsyncIterator, Iterator
import hashlib
import hmac
import os
import socket
import struct
import subprocess
import sys
import time

import pytest

from custom_components.ipmi import rmcp

BMC_SCRIPT = """
import sys
from pyghmi.cmd import fakebmc

class TestBmc(fakebmc.FakeBmc):
    def __init__(self, port):
        fakebmc.bmc.Bmc.__init__(self, {"admin": "secret"}, port, address="127.0.0.1")
        self.powerstate = "off"
        self.bootdevice = "default"

TestBmc(int(sys.argv[1])).listen()
"""


def free_port() -> int:
    """A UDP port nothing on 127.0.0.1 is using."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture(autouse=True)
def sockets(socket_enabled: None) -> None:
    """Real sockets for these tests; Home Assistant's test plugin still only lets them reach 127.0.0.1."""


@pytest.fixture
def pyghmi_bmc() -> Iterator[int]:
    """pyghmi's test BMC on 127.0.0.1, in its own process; yields its port."""
    port = free_port()
    process = subprocess.Popen(  # noqa: S603  (our own interpreter and script)
        [sys.executable, "-c", BMC_SCRIPT, str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    time.sleep(1.5)  # importing pyghmi and binding takes a moment
    yield port
    process.kill()
    process.wait()


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """Short timeouts, for the tests where nothing answers."""
    monkeypatch.setattr(rmcp, "RETRY_TIMEOUTS", (0.2, 0.2))


@pytest.mark.parametrize("suite", [rmcp.SUITE_17, rmcp.SUITE_3], ids=["suite17", "suite3"])
async def test_pyghmi_bmc(pyghmi_bmc: int, suite: rmcp.CipherSuite, monkeypatch: pytest.MonkeyPatch) -> None:
    """Log in to pyghmi's BMC with each cipher suite, send commands, log out and in again."""
    monkeypatch.setattr(rmcp, "CIPHER_SUITES", (suite,))
    session = rmcp.RmcpSession("127.0.0.1", pyghmi_bmc, "admin", "secret")
    await session.open()
    assert session.is_open and session.suite == suite and session.privilege == rmcp.PRIVILEGE_ADMINISTRATOR
    device = await session.command(0x06, 0x01)
    assert len(device) >= 11, f"Get Device ID answered ({device.hex()})"
    await session.command(0x00, 0x02, b"\x01")  # power on
    assert (await session.command(0x00, 0x01))[0] & 0x01, "the BMC's power state follows"
    await session.command(0x00, 0x02, b"\x00")
    assert not (await session.command(0x00, 0x01))[0] & 0x01
    with pytest.raises(rmcp.IpmiUnsupportedError) as caught:
        await session.command(0x3A, 0xDA)
    assert caught.value.code == 0xC1, "an unknown command: 'invalid command', and the session goes on"
    assert (await session.command(0x06, 0x01)) == device
    await session.close()
    assert not session.is_open
    await session.open()
    assert (await session.command(0x06, 0x01)) == device, "logs in again after logging out"
    await session.close()


async def test_pyghmi_bmc_login_refused(pyghmi_bmc: int) -> None:
    """A wrong password is an authentication error, not "can't connect". (pyghmi's BMC doesn't answer an unknown
    user at all, unlike real ones; StrictBmc checks that case.)"""
    with pytest.raises(rmcp.IpmiAuthError):
        await rmcp.RmcpSession("127.0.0.1", pyghmi_bmc, "admin", "wrong").open()


async def test_nothing_there(quick: None) -> None:
    """Nothing listening (port unreachable), or something that never answers."""
    with pytest.raises(rmcp.IpmiError) as caught:
        await rmcp.RmcpSession("127.0.0.1", free_port(), "admin", "secret").open()
    assert not isinstance(caught.value, rmcp.IpmiAuthError)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as silent:
        silent.bind(("127.0.0.1", 0))
        with pytest.raises(rmcp.IpmiTimeoutError):
            await rmcp.RmcpSession("127.0.0.1", silent.getsockname()[1], "admin", "secret").open()
    with pytest.raises(rmcp.IpmiError, match="not logged in"):
        await rmcp.RmcpSession("127.0.0.1", 623, "admin", "secret").command(0x06, 0x01)


# --- a strict BMC in this process ----------------------------------------------------------------------------
class StrictBmc(asyncio.DatagramProtocol):
    """The BMC side of RMCP+, for cipher suites 3 and 17, with knobs for refusing things."""

    def __init__(self) -> None:
        self.username, self.password = b"admin", b"secret"
        self.suites = {3, 17}  # suites it accepts
        self.max_privilege = rmcp.PRIVILEGE_ADMINISTRATOR
        self.refuse_user_code = 0x0D
        self.bad_rakp4 = False
        self.silent_commands: set[int] = set()
        self.noise = False  # send junk before every real answer
        self.requests: list[tuple[int, int, bytes]] = []
        self.transport: asyncio.DatagramTransport | None = None
        self.state: dict = {}

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]

    def send(self, data: bytes, addr: tuple) -> None:
        if self.noise and data[5] & 0x3F == rmcp.PAYLOAD_IPMI:  # handshake messages aren't signed: no noise there
            self.transport.sendto(b"\x06\x00\xff\x07\x06\x00" + os.urandom(20), addr)
            self.transport.sendto(data[:-1] + bytes([data[-1] ^ 1]), addr)  # a bad signature or checksum
        self.transport.sendto(data, addr)

    def datagram_received(self, data: bytes, addr: tuple) -> None:
        if data[4] == rmcp.AUTH_TYPE_NONE:  # Get Channel Authentication Capabilities
            message = rmcp.ipmi15_message(data)
            reply = self.reply(message, bytes([0x01, 0x80, 0x04, 0x02, 0, 0, 0, 0]))
            self.send(rmcp.RMCP_HEADER + bytes([0]) + bytes(8) + bytes([len(reply)]) + reply, addr)
            return
        payload_type = data[5] & 0x3F
        if payload_type == rmcp.PAYLOAD_OPEN_REQUEST:
            self.open_session(rmcp.presession_payload(data, payload_type), addr)
        elif payload_type == rmcp.PAYLOAD_RAKP1:
            self.rakp1(rmcp.presession_payload(data, payload_type), addr)
        elif payload_type == rmcp.PAYLOAD_RAKP3:
            self.rakp3(rmcp.presession_payload(data, payload_type), addr)
        elif payload_type == rmcp.PAYLOAD_IPMI:
            self.session_message(data, addr)

    @staticmethod
    def reply(request: bytes, data: bytes, code: int = 0) -> bytes:
        netfn, sequence, command = request[1] >> 2, request[4], request[5]
        head = bytes([0x81, (netfn | 1) << 2])
        body = bytes([0x20, sequence, command, code]) + data
        return head + bytes([rmcp.checksum(head)]) + body + bytes([rmcp.checksum(body)])

    def open_session(self, payload: bytes, addr: tuple) -> None:
        tag, console_id, auth = payload[0], struct.unpack_from("<I", payload, 4)[0], payload[12]
        suite = {0x03: rmcp.SUITE_17, 0x01: rmcp.SUITE_3}[auth]
        if suite.number not in self.suites:
            body = bytes([tag, 0x11, 0, 0]) + struct.pack("<I", console_id)
        else:
            self.state = {"suite": suite, "console_id": console_id, "bmc_id": 0x1234ABCD}
            body = bytes([tag, 0, 4, 0]) + struct.pack("<II", console_id, 0x1234ABCD) + payload[8:32]
        self.send(rmcp.presession(rmcp.PAYLOAD_OPEN_RESPONSE, body), addr)

    def rakp1(self, payload: bytes, addr: tuple) -> None:
        suite, state = self.state["suite"], self.state
        tag, console_random, role = payload[0], payload[8:24], payload[24]
        user = payload[28 : 28 + payload[27]]
        if user != self.username:
            self.send(rmcp.presession(rmcp.PAYLOAD_RAKP2, bytes([tag, self.refuse_user_code, 0, 0])), addr)
            return
        if role & 0x0F > self.max_privilege:
            self.send(rmcp.presession(rmcp.PAYLOAD_RAKP2, bytes([tag, 0x09, 0, 0])), addr)
            return
        bmc_random, guid = os.urandom(16), bytes(range(16))
        who = bytes([role, len(user)]) + user
        proof = hmac.new(
            self.password,
            struct.pack("<II", state["console_id"], state["bmc_id"]) + console_random + bmc_random + guid + who,
            suite.digest,
        ).digest()
        sik = hmac.new(self.password, console_random + bmc_random + who, suite.digest).digest()
        state |= {"console_random": console_random, "bmc_random": bmc_random, "guid": guid, "who": who, "sik": sik}
        state["k1"] = hmac.new(sik, b"\x01" * 20, suite.digest).digest()
        state["k2"] = hmac.new(sik, b"\x02" * 20, suite.digest).digest()
        body = bytes([tag, 0, 0, 0]) + struct.pack("<I", state["console_id"]) + bmc_random + guid + proof
        self.send(rmcp.presession(rmcp.PAYLOAD_RAKP2, body), addr)

    def rakp3(self, payload: bytes, addr: tuple) -> None:
        suite, state = self.state["suite"], self.state
        expected = hmac.new(
            self.password,
            state["bmc_random"] + struct.pack("<I", state["console_id"]) + state["who"],
            suite.digest,
        ).digest()
        if payload[8:] != expected:
            self.send(rmcp.presession(rmcp.PAYLOAD_RAKP4, bytes([payload[0], 0x0F, 0, 0])), addr)
            return
        check = hmac.new(
            state["sik"], state["console_random"] + struct.pack("<I", state["bmc_id"]) + state["guid"], suite.digest
        ).digest()[: suite.rakp4_length]
        if self.bad_rakp4:
            check = bytes(len(check))
        body = bytes([payload[0], 0, 0, 0]) + struct.pack("<I", state["console_id"]) + check
        self.send(rmcp.presession(rmcp.PAYLOAD_RAKP4, body), addr)

    def session_message(self, data: bytes, addr: tuple) -> None:
        suite, state = self.state["suite"], self.state
        length = suite.integrity_length
        signature = hmac.new(state["k1"], data[4:-length], suite.digest).digest()[:length]
        assert data[-length:] == signature, "the console signs every packet"
        assert struct.unpack_from("<I", data, 6)[0] == state["bmc_id"], "…with the BMC's session ID"
        size = struct.unpack_from("<H", data, 14)[0]
        message = rmcp.aes_decrypt(state["k2"][:16], data[16 : 16 + size])
        netfn, command = message[1] >> 2, message[5]
        self.requests.append((netfn, command, message[6:-1]))
        if command in self.silent_commands:
            return
        if (netfn, command) == (0x06, 0x3B):
            answer = self.reply(message, bytes([message[6]]))
        elif (netfn, command) == (0x06, 0x01):
            answer = self.reply(message, bytes(range(15)))
        else:
            answer = self.reply(message, b"", 0xD4 if netfn == 0x00 else 0xC1)
        keys = rmcp.SessionKeys(suite, state["bmc_id"], state["console_id"], state["k1"], state["k2"])
        self.send(rmcp.wrap(keys, 1, answer), addr)  # to the console: its own session ID


@pytest.fixture
async def strict() -> AsyncIterator[tuple[StrictBmc, int]]:
    """A StrictBmc on 127.0.0.1; yields it and its port."""
    loop = asyncio.get_running_loop()
    transport, bmc = await loop.create_datagram_endpoint(StrictBmc, local_addr=("127.0.0.1", 0))
    yield bmc, transport.get_extra_info("sockname")[1]
    transport.close()


async def test_falls_back(strict: tuple[StrictBmc, int]) -> None:
    """Suite 17 refused: suite 3. Administrator refused: Operator. And junk from the network is ignored."""
    bmc, port = strict
    bmc.suites = {3}
    bmc.max_privilege = rmcp.PRIVILEGE_OPERATOR
    bmc.noise = True
    session = rmcp.RmcpSession("127.0.0.1", port, "admin", "secret")
    await session.open()
    assert session.suite == rmcp.SUITE_3 and session.privilege == rmcp.PRIVILEGE_OPERATOR, "the best the BMC allows"
    assert bmc.requests[0] == (0x06, 0x3B, bytes([rmcp.PRIVILEGE_OPERATOR])), "raises the session to that level"
    assert len(await session.command(0x06, 0x01)) == 15, "commands work"
    with pytest.raises(rmcp.IpmiAuthError):  # 0xD4: insufficient privilege
        await session.command(0x00, 0x02, b"\x00")
    with pytest.raises(rmcp.IpmiUnsupportedError):
        await session.command(0x0A, 0x99)
    await session.close()


async def test_refusals(strict: tuple[StrictBmc, int], quick: None) -> None:
    """Every privilege level refused, no common cipher suite, a BMC that can't prove itself, a command never
    answered."""
    bmc, port = strict
    bmc.max_privilege = 1  # callback only
    with pytest.raises(rmcp.IpmiAuthError):
        await rmcp.RmcpSession("127.0.0.1", port, "admin", "secret").open()
    bmc.max_privilege = rmcp.PRIVILEGE_ADMINISTRATOR
    with pytest.raises(rmcp.IpmiAuthError):
        await rmcp.RmcpSession("127.0.0.1", port, "nobody", "secret").open()
    bmc.refuse_user_code = 0x12  # illegal parameter: not about the login
    with pytest.raises(rmcp.IpmiError) as caught:
        await rmcp.RmcpSession("127.0.0.1", port, "nobody", "secret").open()
    assert not isinstance(caught.value, rmcp.IpmiAuthError)
    bmc.suites = set()
    with pytest.raises(rmcp.IpmiError, match="cipher suite 3"):
        await rmcp.RmcpSession("127.0.0.1", port, "admin", "secret").open()
    bmc.suites = {17}
    bmc.password = b"other"  # the BMC's proof won't match ours: a wrong password
    with pytest.raises(rmcp.IpmiAuthError):
        await rmcp.RmcpSession("127.0.0.1", port, "admin", "secret").open()
    bmc.password = b"secret"
    bmc.bad_rakp4 = True
    with pytest.raises(rmcp.IpmiError, match="RAKP message 4"):
        await rmcp.RmcpSession("127.0.0.1", port, "admin", "secret").open()
    bmc.bad_rakp4 = False
    session = rmcp.RmcpSession("127.0.0.1", port, "admin", "secret")
    await session.open()
    bmc.silent_commands = {0x01}
    count = len(bmc.requests)
    with pytest.raises(rmcp.IpmiTimeoutError):
        await session.command(0x06, 0x01)
    sequences = set(bmc.requests[count:])
    assert len(bmc.requests) - count == 2 and len(sequences) == 1, "sent again once (same request) before giving up"
    session.abandon()
    assert not session.is_open


def test_packets() -> None:
    """The building blocks: checksums, AES padding, and what unwrap() refuses."""
    message = rmcp.ipmi_request(0x06, 0x01, 5, b"")
    assert rmcp.checksum(message[:2]) == message[2] and rmcp.checksum(message[3:-1]) == message[-1]
    assert rmcp.parse_ipmi_reply(message[:-1] + b"\x00") is None, "a bad checksum"
    assert rmcp.parse_ipmi_reply(b"\x81\x1c") is None, "too short"
    key = bytes(range(16))
    for size in (0, 1, 15, 16, 17, 40):
        payload = os.urandom(size)
        assert rmcp.aes_decrypt(key, rmcp.aes_encrypt(key, payload)) == payload, f"{size} bytes round trip"
    assert rmcp.aes_decrypt(key, bytes(20)) is None, "not a multiple of the block size"
    keys = rmcp.SessionKeys(rmcp.SUITE_17, 7, 9, b"k1" * 10, hashlib.sha256(b"k2").digest())
    mirror = rmcp.SessionKeys(rmcp.SUITE_17, 9, 7, keys.k1, keys.k2)  # the same keys, seen from the other side
    packet = rmcp.wrap(mirror, 3, b"hello")
    assert rmcp.unwrap(keys, packet) == b"hello"
    assert rmcp.unwrap(keys, packet[:-1] + bytes([packet[-1] ^ 1])) is None, "a bad signature"
    assert rmcp.unwrap(keys, rmcp.wrap(keys, 3, b"hello")) is None, "another session's packet"
    unsigned = bytearray(packet)
    unsigned[5] &= ~rmcp.PAYLOAD_AUTHENTICATED
    assert rmcp.unwrap(keys, bytes(unsigned)) is None, "not signed"
    assert rmcp.unwrap(keys, b"\x06\x00\xff\x07") is None, "too short"
    assert rmcp.presession_payload(b"\x06\x00\xff\x07\x06\x11" + bytes(8) + b"\x05\x00ab", 0x11) is None, "cut short"
    assert rmcp.ipmi15_message(b"\x06\x00\xff\x07\x00" + bytes(8) + b"\x09ab") is None, "cut short"
    assert str(rmcp.command_error(0x06, 0x01, 0xC0)) == "the BMC answered 0xc0 to command 0x06/0x01"


# --- finding BMCs ----------------------------------------------------------------------------------------------
class _Responder(asyncio.DatagramProtocol):
    """Answers presence pings: as an IPMI BMC, or (ipmi=False) as an ASF device without IPMI."""

    def __init__(self, ipmi: bool) -> None:
        self.ipmi = ipmi
        self.transport: asyncio.DatagramTransport | None = None

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        assert isinstance(transport, asyncio.DatagramTransport)
        self.transport = transport

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        assert self.transport is not None
        tag = data[9]
        self.transport.sendto(b"not a pong", addr)
        pong = bytes([0x06, 0x00, 0xFF, 0x06]) + struct.pack(">IBBBB", 4542, 0x40, tag, 0, 16)
        pong += struct.pack(">II", 4542, 0) + bytes([0x81 if self.ipmi else 0x01, 0]) + bytes(6)
        self.transport.sendto(pong, addr)


async def test_find_bmcs() -> None:
    """The presence ping finds what answers with IPMI, and skips what answers without it."""
    loop = asyncio.get_running_loop()
    bmc, _ = await loop.create_datagram_endpoint(lambda: _Responder(True), local_addr=("127.0.0.1", 0))
    other, _ = await loop.create_datagram_endpoint(lambda: _Responder(False), local_addr=("127.0.0.1", 0))
    try:
        assert await rmcp.find_bmcs(["127.0.0.1"], bmc.get_extra_info("sockname")[1], wait=0.1) == {"127.0.0.1"}
        assert await rmcp.find_bmcs(["127.0.0.1"], other.get_extra_info("sockname")[1], wait=0.1) == set()
        assert await rmcp.find_bmcs([]) == set()
    finally:
        bmc.close()
        other.close()


def test_presence_ping() -> None:
    """The ping's bytes, and what isn't a pong to it."""
    ping = rmcp.presence_ping(7)
    assert ping == bytes.fromhex("0600ff06000011be80070000")
    assert not rmcp.is_ipmi_pong(b"\x06\x00\xff\x07" + bytes(24), 7), "not ASF"
