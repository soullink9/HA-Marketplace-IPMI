"""IPMI 2.0 sessions over the network (RMCP+, what ipmitool calls "lanplus"), on asyncio.

One RmcpSession is one logged-in session with one BMC. It sends one request at a time and waits for its reply, so
the client keeps a lock around it. Everything here follows the IPMI v2.0 rev 1.1 specification, section 13:

1. Get Channel Authentication Capabilities, outside a session (it wakes some BMCs up and shows they speak IPMI 2.0).
2. Open Session Request/Response: agree on the cipher suite. Suite 17 (RAKP-HMAC-SHA256, HMAC-SHA256-128, AES-CBC-128)
   is tried first, then suite 3 (the same with SHA-1), which every IPMI 2.0 BMC has.
3. RAKP messages 1-4: prove both sides know the password and derive the session keys (SIK, K1 for integrity, K2 for
   encryption).
4. Set Session Privilege Level: a session starts at User level; this raises it to the level the login was granted.

After that every request is encrypted with AES-CBC-128 and signed with HMAC (truncated as the suite says), and every
reply is checked the same way before it's used; anything that doesn't check out is ignored, as if it never came.

Only the Python standard library and `cryptography` (which Home Assistant itself depends on) are used.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
import hashlib
import hmac
import os
import secrets
import struct
import time
from typing import Any, Final, override

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

RMCP_HEADER: Final = b"\x06\x00\xff\x07"  # RMCP version 1.0, no sequence number, class IPMI
AUTH_TYPE_NONE: Final = 0x00
AUTH_TYPE_RMCP_PLUS: Final = 0x06

PAYLOAD_IPMI: Final = 0x00
PAYLOAD_OPEN_REQUEST: Final = 0x10
PAYLOAD_OPEN_RESPONSE: Final = 0x11
PAYLOAD_RAKP1: Final = 0x12
PAYLOAD_RAKP2: Final = 0x13
PAYLOAD_RAKP3: Final = 0x14
PAYLOAD_RAKP4: Final = 0x15
PAYLOAD_ENCRYPTED: Final = 0x80
PAYLOAD_AUTHENTICATED: Final = 0x40

BMC_ADDRESS: Final = 0x20  # the BMC's own address on IPMB
CONSOLE_SWID: Final = 0x81  # "remote console" software ID

NETFN_APP: Final = 0x06
CMD_GET_CHANNEL_AUTH_CAPABILITIES: Final = 0x38
CMD_SET_SESSION_PRIVILEGE: Final = 0x3B
CMD_CLOSE_SESSION: Final = 0x3C

PRIVILEGE_ADMINISTRATOR: Final = 0x04
PRIVILEGE_OPERATOR: Final = 0x03
PRIVILEGE_USER: Final = 0x02
NAME_ONLY_LOOKUP: Final = 0x10  # RAKP 1: look the user up by name and privilege, not by privilege alone

# RMCP+ status codes (table 13-15) that mean "not with this privilege level": try the next lower level
STATUS_ROLE_REFUSED: Final = {0x09, 0x0A, 0x0B, 0x0D}
# ... that mean "not this login": an unknown user name, or a user who may not log in over the network
STATUS_UNAUTHORIZED: Final = {0x0C, 0x0D, 0x0E}
# ... that mean "not this cipher suite": try the next one
STATUS_SUITE_REFUSED: Final = {0x04, 0x05, 0x06, 0x07, 0x10, 0x11}

# Completion codes (table 5-2) that mean "this BMC doesn't do that" rather than "something went wrong": invalid
# command, not supported for this LUN, parameter not supported, data not present, and "destination unavailable",
# which some BMCs give for a command they don't have.
UNSUPPORTED_CODES: Final = {0xC1, 0xC2, 0x80, 0xCB, 0xD3}
CODE_INSUFFICIENT_PRIVILEGE: Final = 0xD4

# Each request is sent up to three times, waiting longer each time: about 5 seconds before giving up on a BMC.
RETRY_TIMEOUTS: Final = (1.0, 1.5, 2.5)
MAX_REPLY: Final = 1024  # bytes; an IPMI reply is never near this, anything bigger is not for us


class IpmiError(Exception):
    """The BMC couldn't be reached, or it refused or failed a command."""

    def __init__(self, message: str, code: int = 0) -> None:
        """Keep the IPMI completion code (0 when the BMC didn't answer at all)."""
        super().__init__(message)
        self.code = code


class IpmiAuthError(IpmiError):
    """The BMC refused the user name or password, or the user may not do this."""


class IpmiUnsupportedError(IpmiError):
    """The BMC answered that it doesn't support the command."""


class IpmiTimeoutError(IpmiError):
    """Nothing (that checked out) came back from the BMC."""


def command_error(netfn: int, command: int, code: int) -> IpmiError:
    """The exception for a reply with completion code `code`."""
    message = f"the BMC answered {code:#04x} to command {netfn:#04x}/{command:#04x}"
    if code == CODE_INSUFFICIENT_PRIVILEGE:
        return IpmiAuthError(f"{message} (the user's privilege is too low)", code)
    if code in UNSUPPORTED_CODES:
        return IpmiUnsupportedError(message, code)
    return IpmiError(message, code)


@dataclass(frozen=True, slots=True)
class CipherSuite:
    """The algorithms of one cipher suite (table 22-20)."""

    number: int
    auth_algorithm: int  # RAKP-HMAC-SHA1 = 1, RAKP-HMAC-SHA256 = 3
    integrity_algorithm: int  # HMAC-SHA1-96 = 1, HMAC-SHA256-128 = 4
    digest: str  # hashlib name
    integrity_length: int  # bytes of the HMAC kept in each packet
    rakp4_length: int  # bytes of the HMAC in RAKP message 4


SUITE_17: Final = CipherSuite(17, 0x03, 0x04, "sha256", 16, 16)
SUITE_3: Final = CipherSuite(3, 0x01, 0x01, "sha1", 12, 12)
CIPHER_SUITES: Final = (SUITE_17, SUITE_3)
CONFIDENTIALITY_AES: Final = 0x01


def checksum(data: bytes) -> int:
    """The IPMI checksum: the byte that makes the sum of `data` and itself zero."""
    return -sum(data) & 0xFF


def ipmi_request(netfn: int, command: int, sequence: int, data: bytes, lun: int = 0) -> bytes:
    """An IPMI request message from the remote console to the BMC (section 13.8)."""
    header = bytes([BMC_ADDRESS, (netfn << 2) | (lun & 0x03)])
    body = bytes([CONSOLE_SWID, (sequence & 0x3F) << 2, command]) + data
    return header + bytes([checksum(header)]) + body + bytes([checksum(body)])


@dataclass(frozen=True, slots=True)
class IpmiReply:
    """An IPMI response message, decoded."""

    netfn: int
    command: int
    sequence: int
    code: int
    data: bytes


def parse_ipmi_reply(message: bytes) -> IpmiReply | None:
    """Decode an IPMI response message; None if it isn't one or its checksums are wrong."""
    if len(message) < 8 or checksum(message[:2]) != message[2] or checksum(message[3:-1]) != message[-1]:
        return None
    return IpmiReply(
        netfn=message[1] >> 2,
        command=message[5],
        sequence=message[4] >> 2,
        code=message[6],
        data=bytes(message[7:-1]),
    )


def aes_encrypt(key: bytes, payload: bytes, iv: bytes | None = None) -> bytes:
    """AES-CBC-128 as RMCP+ does it (section 13.29): the IV, then the payload padded with 1, 2, 3... and the pad length."""
    iv = iv or os.urandom(16)
    pad_length = (16 - (len(payload) + 1) % 16) % 16
    padded = payload + bytes(range(1, pad_length + 1)) + bytes([pad_length])
    encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return iv + encryptor.update(padded) + encryptor.finalize()


def aes_decrypt(key: bytes, data: bytes) -> bytes | None:
    """Undo aes_encrypt; None if `data` isn't shaped like its output."""
    if len(data) < 32 or len(data) % 16:
        return None
    decryptor = Cipher(algorithms.AES(key), modes.CBC(data[:16])).decryptor()
    padded = decryptor.update(data[16:]) + decryptor.finalize()
    pad_length = padded[-1]
    if pad_length >= 16:
        return None
    return padded[: -(pad_length + 1)]


@dataclass(slots=True)
class SessionKeys:
    """What RAKP leaves both sides with."""

    suite: CipherSuite
    console_id: int  # our session ID; the BMC sends it in every reply
    bmc_id: int  # the BMC's session ID; we send it in every request
    k1: bytes  # integrity key
    k2: bytes  # encryption key (its first 16 bytes)


def wrap(keys: SessionKeys, sequence: int, payload: bytes) -> bytes:
    """One encrypted, signed IPMI payload in an RMCP+ session packet (table 13-8)."""
    body = aes_encrypt(keys.k2[:16], payload)
    packet = bytes([AUTH_TYPE_RMCP_PLUS, PAYLOAD_IPMI | PAYLOAD_ENCRYPTED | PAYLOAD_AUTHENTICATED])
    packet += struct.pack("<IIH", keys.bmc_id, sequence, len(body)) + body
    pad = (4 - (len(packet) + 2) % 4) % 4  # the signed part (from the auth type to the next header) is a multiple of 4
    packet += b"\xff" * pad + bytes([pad, 0x07])
    signature = hmac.new(keys.k1, packet, keys.suite.digest).digest()[: keys.suite.integrity_length]
    return RMCP_HEADER + packet + signature


def unwrap(keys: SessionKeys, datagram: bytes) -> bytes | None:
    """The IPMI message in an RMCP+ session packet from the BMC; None unless it's for this session and checks out."""
    length = keys.suite.integrity_length
    if len(datagram) < 16 + length or datagram[:4] != RMCP_HEADER or datagram[4] != AUTH_TYPE_RMCP_PLUS:
        return None
    payload_type, session_id, _sequence, size = struct.unpack_from("<BIIH", datagram, 5)
    if session_id != keys.console_id or payload_type & 0x3F != PAYLOAD_IPMI:
        return None
    if not payload_type & PAYLOAD_AUTHENTICATED or not payload_type & PAYLOAD_ENCRYPTED:
        return None  # a session that agreed on integrity and encryption must use both
    signed, signature = datagram[4:-length], datagram[-length:]
    expected = hmac.new(keys.k1, signed, keys.suite.digest).digest()[:length]
    if not hmac.compare_digest(signature, expected):
        return None
    body = datagram[16 : 16 + size]
    if len(body) != size:
        return None
    return aes_decrypt(keys.k2[:16], body)


def presession(payload_type: int, payload: bytes) -> bytes:
    """An RMCP+ packet outside a session (the open session request and the RAKP messages)."""
    return RMCP_HEADER + bytes([AUTH_TYPE_RMCP_PLUS, payload_type]) + struct.pack("<IIH", 0, 0, len(payload)) + payload


def presession_payload(datagram: bytes, payload_type: int) -> bytes | None:
    """The payload of an RMCP+ packet outside a session, if it's of `payload_type`."""
    if len(datagram) < 16 or datagram[:4] != RMCP_HEADER or datagram[4] != AUTH_TYPE_RMCP_PLUS:
        return None
    if datagram[5] & 0x3F != payload_type:
        return None
    size = struct.unpack_from("<H", datagram, 14)[0]
    payload = datagram[16 : 16 + size]
    return payload if len(payload) == size else None


def ipmi15_packet(message: bytes) -> bytes:
    """An IPMI 1.5 packet with no session and no authentication (for Get Channel Authentication Capabilities)."""
    return RMCP_HEADER + bytes([AUTH_TYPE_NONE]) + struct.pack("<II", 0, 0) + bytes([len(message)]) + message


def ipmi15_message(datagram: bytes) -> bytes | None:
    """The IPMI message in an IPMI 1.5 packet with no authentication."""
    if len(datagram) < 14 or datagram[:4] != RMCP_HEADER or datagram[4] != AUTH_TYPE_NONE:
        return None
    size = datagram[13]
    message = datagram[14 : 14 + size]
    return message if len(message) == size else None


def hmac_digest(key: bytes, data: bytes, digest: str) -> bytes:
    """HMAC of `data` under `key`."""
    return hmac.new(key, data, digest).digest()


class _Endpoint(asyncio.DatagramProtocol):
    """Collects the datagrams the BMC sends back, for RmcpSession to read in turn."""

    def __init__(self) -> None:
        """An empty queue."""
        self.queue: asyncio.Queue[bytes] = asyncio.Queue()
        self.error: OSError | None = None

    @override
    def datagram_received(self, data: bytes, addr: object) -> None:
        """Queue a datagram (anything too big to be an IPMI reply is dropped)."""
        if len(data) <= MAX_REPLY:
            self.queue.put_nowait(data)

    @override
    def error_received(self, exc: Exception) -> None:
        """Remember an ICMP error (e.g. port unreachable), so the wait can end early."""
        if isinstance(exc, OSError):
            self.error = exc
            self.queue.put_nowait(b"")


class RmcpSession:
    """One RMCP+ session with one BMC: log in with open(), send commands, log out with close()."""

    def __init__(self, host: str, port: int, username: str, password: str) -> None:
        """Remember where the BMC is and the login; nothing is sent until open()."""
        self.host = host
        self.port = port
        self.username = username.encode("utf-8")
        self.password = password.encode("utf-8")
        self.privilege = 0  # the privilege level the session runs at, once open
        self.suite: CipherSuite | None = None
        self._transport: asyncio.DatagramTransport | None = None
        self._endpoint: _Endpoint | None = None
        self._keys: SessionKeys | None = None
        self._session_sequence = 0
        self._request_sequence = secrets.randbelow(64)
        self._tag = 0
        self.last_used = 0.0  # time.monotonic() of the last reply

    @property
    def is_open(self) -> bool:
        """Whether the session is logged in."""
        return self._keys is not None

    # --- the network ------------------------------------------------------------------------------------------
    async def _connect(self) -> None:
        """Open the UDP socket to the BMC (resolving its name)."""
        if self._transport is not None:
            return
        loop = asyncio.get_running_loop()
        try:
            transport, endpoint = await loop.create_datagram_endpoint(_Endpoint, remote_addr=(self.host, self.port))
        except OSError as error:  # the name doesn't resolve, no route...
            raise IpmiError(f"can't reach {self.host}: {error}") from error
        self._transport, self._endpoint = transport, endpoint

    def _disconnect(self) -> None:
        """Close the socket and forget the session."""
        if self._transport is not None:
            self._transport.close()
        self._transport, self._endpoint, self._keys = None, None, None

    async def _exchange[T](self, packet: Callable[[], bytes], accept: Callable[[bytes], T | None]) -> T:
        """Send the packet `packet()` builds, again if no answer comes, until `accept` returns something for a reply.

        `packet` is called for every try, so a session packet gets a new session sequence number each time (BMCs
        drop a repeated one).
        """
        await self._connect()
        assert self._transport is not None and self._endpoint is not None
        endpoint = self._endpoint
        for timeout in RETRY_TIMEOUTS:
            while not endpoint.queue.empty():  # late answers to an earlier try
                endpoint.queue.get_nowait()
            endpoint.error = None
            self._transport.sendto(packet())
            deadline = time.monotonic() + timeout
            while (remaining := deadline - time.monotonic()) > 0:
                try:
                    datagram = await asyncio.wait_for(endpoint.queue.get(), remaining)
                except TimeoutError:
                    break
                if endpoint.error is not None:
                    raise IpmiError(f"can't reach {self.host}: {endpoint.error}")
                result = accept(datagram)
                if result is not None:
                    self.last_used = time.monotonic()
                    return result
        raise IpmiTimeoutError(f"no answer from the BMC at {self.host}")

    # --- logging in -------------------------------------------------------------------------------------------
    async def open(self) -> None:
        """Log in: agree on a cipher suite, run RAKP, and raise the session to its privilege level."""
        if self.is_open:
            return
        try:
            await self._channel_capabilities()
            await self._login()
        except BaseException:
            self._disconnect()
            raise

    async def _channel_capabilities(self) -> None:
        """Get Channel Authentication Capabilities (section 22.13), outside a session.

        The answer isn't needed (every IPMI 2.0 BMC does RMCP+), but some BMCs only open a session after it, and a
        BMC that doesn't answer it at all isn't there.
        """
        await self.sessionless(NETFN_APP, CMD_GET_CHANNEL_AUTH_CAPABILITIES, bytes([0x8E, PRIVILEGE_ADMINISTRATOR]))

    async def sessionless(self, netfn: int, command: int, data: bytes = b"") -> bytes:
        """Send one of the few commands a BMC answers outside a session (Get Channel Authentication Capabilities,
        Get System GUID; table G-1), in an IPMI 1.5 packet with no authentication."""
        sequence = self._next_request_sequence()
        packet = ipmi15_packet(ipmi_request(netfn, command, sequence, data))

        def accept(datagram: bytes) -> IpmiReply | None:
            message = ipmi15_message(datagram)
            reply = parse_ipmi_reply(message) if message is not None else None
            if reply is None or reply.command != command or reply.sequence != sequence:
                return None
            return reply

        reply = await self._exchange(lambda: packet, accept)
        if reply.code:
            raise command_error(netfn, command, reply.code)
        return reply.data

    async def _login(self) -> None:
        """Open a session with the best cipher suite and highest privilege level the BMC grants this user."""
        last_error: IpmiError | None = None
        for suite in CIPHER_SUITES:
            for privilege in (PRIVILEGE_ADMINISTRATOR, PRIVILEGE_OPERATOR, PRIVILEGE_USER):
                try:
                    await self._handshake(suite, privilege)
                except _SuiteRefused as error:
                    last_error = IpmiError(str(error))
                    break  # next suite
                except _RoleRefused as error:
                    last_error = IpmiAuthError(str(error))
                    continue  # next lower privilege level
                self.suite, self.privilege = suite, privilege
                await self.command(NETFN_APP, CMD_SET_SESSION_PRIVILEGE, bytes([privilege]))
                return
            else:
                break  # every privilege level refused: the suite isn't the problem
        raise last_error or IpmiError("the BMC refused every cipher suite")

    def _next_tag(self) -> int:
        self._tag = (self._tag + 1) & 0xFF
        return self._tag

    async def _handshake(self, suite: CipherSuite, privilege: int) -> None:
        """Open Session Request, then RAKP 1-4, for one cipher suite and privilege level."""
        console_id = secrets.randbits(32) | 1  # never 0, which means "no session"
        tag = self._next_tag()
        request = bytes([tag, 0, 0, 0]) + struct.pack("<I", console_id)
        request += bytes([0x00, 0, 0, 8, suite.auth_algorithm, 0, 0, 0])
        request += bytes([0x01, 0, 0, 8, suite.integrity_algorithm, 0, 0, 0])
        request += bytes([0x02, 0, 0, 8, CONFIDENTIALITY_AES, 0, 0, 0])
        opened = await self._exchange(
            lambda: presession(PAYLOAD_OPEN_REQUEST, request), _payload_with_tag(PAYLOAD_OPEN_RESPONSE, tag)
        )
        if len(opened) < 12 or opened[1] != 0:
            status = opened[1] if len(opened) > 1 else 0xFF
            if status in STATUS_SUITE_REFUSED:
                raise _SuiteRefused(f"the BMC refused cipher suite {suite.number} (status {status:#04x})")
            raise IpmiError(f"the BMC refused to open a session (status {status:#04x})")
        if struct.unpack_from("<I", opened, 4)[0] != console_id:
            raise IpmiError("the BMC answered for another session")
        bmc_id = struct.unpack_from("<I", opened, 8)[0]

        # RAKP 1 and 2: our random number, the BMC's, and the BMC's proof that it knows the password
        role = privilege | NAME_ONLY_LOOKUP
        console_random = os.urandom(16)
        tag = self._next_tag()
        rakp1 = bytes([tag, 0, 0, 0]) + struct.pack("<I", bmc_id) + console_random
        rakp1 += bytes([role, 0, 0, len(self.username)]) + self.username
        rakp2 = await self._exchange(lambda: presession(PAYLOAD_RAKP1, rakp1), _payload_with_tag(PAYLOAD_RAKP2, tag))
        if len(rakp2) < 2 or rakp2[1] != 0:
            status = rakp2[1] if len(rakp2) > 1 else 0xFF
            if status in STATUS_ROLE_REFUSED and privilege != PRIVILEGE_USER:
                raise _RoleRefused(f"the BMC refused privilege level {privilege} (status {status:#04x})")
            if status in STATUS_UNAUTHORIZED or status in STATUS_ROLE_REFUSED:
                raise IpmiAuthError(f"the BMC refused the user name (status {status:#04x})", status)
            raise IpmiError(f"the BMC refused the login (status {status:#04x})")
        digest_length = hashlib.new(suite.digest).digest_size
        if len(rakp2) < 40 + digest_length or struct.unpack_from("<I", rakp2, 4)[0] != console_id:
            raise IpmiError("the BMC's RAKP message 2 is malformed")
        bmc_random, bmc_guid, bmc_proof = rakp2[8:24], rakp2[24:40], rakp2[40 : 40 + digest_length]
        user = bytes([role, len(self.username)]) + self.username
        expected = hmac_digest(
            self.password,
            struct.pack("<II", console_id, bmc_id) + console_random + bmc_random + bmc_guid + user,
            suite.digest,
        )
        if not hmac.compare_digest(bmc_proof, expected):
            raise IpmiAuthError("the password is wrong")

        # The keys (section 13.31). With no BMC key (Kg) set, the password stands in for it, as ipmitool does.
        sik = hmac_digest(self.password, console_random + bmc_random + user, suite.digest)
        k1 = hmac_digest(sik, b"\x01" * 20, suite.digest)
        k2 = hmac_digest(sik, b"\x02" * 20, suite.digest)

        # RAKP 3 and 4: our proof, and the BMC's confirmation that it derived the same key
        tag = self._next_tag()
        proof = hmac_digest(self.password, bmc_random + struct.pack("<I", console_id) + user, suite.digest)
        rakp3 = bytes([tag, 0, 0, 0]) + struct.pack("<I", bmc_id) + proof
        rakp4 = await self._exchange(lambda: presession(PAYLOAD_RAKP3, rakp3), _payload_with_tag(PAYLOAD_RAKP4, tag))
        if len(rakp4) < 2 or rakp4[1] != 0:
            status = rakp4[1] if len(rakp4) > 1 else 0xFF
            if status in (0x0F,):  # invalid integrity check value: our proof, so the password
                raise IpmiAuthError("the BMC refused the password", status)
            raise IpmiError(f"the BMC refused the login (status {status:#04x})")
        check = hmac_digest(sik, console_random + struct.pack("<I", bmc_id) + bmc_guid, suite.digest)
        if len(rakp4) < 8 + suite.rakp4_length or not hmac.compare_digest(
            rakp4[8 : 8 + suite.rakp4_length], check[: suite.rakp4_length]
        ):
            raise IpmiError("the BMC's RAKP message 4 doesn't check out")
        self._keys = SessionKeys(suite, console_id, bmc_id, k1, k2)
        self._session_sequence = 0

    # --- commands ---------------------------------------------------------------------------------------------
    def _next_request_sequence(self) -> int:
        self._request_sequence = (self._request_sequence + 1) & 0x3F
        return self._request_sequence

    async def command(self, netfn: int, command: int, data: bytes = b"", lun: int = 0) -> bytes:
        """Send one command and return its reply data; raise IpmiError (with the completion code) if it fails."""
        keys = self._keys
        if keys is None:
            raise IpmiError("not logged in to the BMC")
        sequence = self._next_request_sequence()
        message = ipmi_request(netfn, command, sequence, bytes(data), lun)

        def accept(datagram: bytes) -> IpmiReply | None:
            inner = unwrap(keys, datagram)
            reply = parse_ipmi_reply(inner) if inner is not None else None
            if reply is None or reply.sequence != sequence or reply.command != command or reply.netfn != netfn | 1:
                return None
            return reply

        reply = await self._exchange(lambda: self._wrap_next(keys, message), accept)
        if reply.code:
            raise command_error(netfn, command, reply.code)
        return reply.data

    def _wrap_next(self, keys: SessionKeys, message: bytes) -> bytes:
        """`message` in a session packet with the next session sequence number (never 0, which means "none")."""
        self._session_sequence = (self._session_sequence + 1) & 0xFFFFFFFF or 1
        return wrap(keys, self._session_sequence, message)

    def abandon(self) -> None:
        """Forget the session without logging out (when the BMC is known not to answer, e.g. after a restart)."""
        self._disconnect()

    async def close(self) -> None:
        """Log out (Close Session, sent once without waiting long) and close the socket."""
        keys = self._keys
        if keys is not None and self._transport is not None:
            sequence = self._next_request_sequence()
            message = ipmi_request(NETFN_APP, CMD_CLOSE_SESSION, sequence, struct.pack("<I", keys.bmc_id))
            self._transport.sendto(self._wrap_next(keys, message))
            # Give the BMC a moment to read it before the socket goes; its answer doesn't matter.
            await asyncio.sleep(0)
        self._disconnect()


def _payload_with_tag(payload_type: int, tag: int) -> Callable[[bytes], bytes | None]:
    """Accept an RMCP+ handshake payload of `payload_type` that answers the message with `tag`."""

    def accept(datagram: bytes) -> bytes | None:
        payload = presession_payload(datagram, payload_type)
        if payload is None or not payload or payload[0] != tag:
            return None
        return payload

    return accept


class _SuiteRefused(Exception):
    """The BMC doesn't do this cipher suite."""


class _RoleRefused(Exception):
    """The BMC won't give this user this privilege level."""


# ---------------------------------------------------------------------------------------------------------------
# Finding BMCs: the ASF presence ping (DSP0136, section 3.2.4), which IPMI BMCs answer on port 623 outside a session
# ---------------------------------------------------------------------------------------------------------------
RMCP_CLASS_ASF: Final = 0x06
ASF_IANA: Final = 4542
ASF_PING: Final = 0x80
ASF_PONG: Final = 0x40
ASF_IPMI_SUPPORTED: Final = 0x80


def presence_ping(tag: int) -> bytes:
    """An ASF Presence Ping message."""
    return bytes([0x06, 0x00, 0xFF, RMCP_CLASS_ASF]) + struct.pack(">IBBBB", ASF_IANA, ASF_PING, tag, 0, 0)


def is_ipmi_pong(datagram: bytes, tag: int) -> bool:
    """Whether `datagram` is a Presence Pong to our ping from something that supports IPMI."""
    if len(datagram) < 28 or datagram[3] != RMCP_CLASS_ASF:
        return False
    iana, message_type, pong_tag, _reserved, length = struct.unpack_from(">IBBBB", datagram, 4)
    return (
        iana == ASF_IANA
        and message_type == ASF_PONG
        and pong_tag == tag
        and length >= 16
        and bool(datagram[20] & ASF_IPMI_SUPPORTED)
    )


class _Collector(asyncio.DatagramProtocol):
    """Collects who answers a broadcast ping."""

    def __init__(self, tag: int) -> None:
        """Answers to the ping with `tag`."""
        self.tag = tag
        self.found: set[str] = set()

    @override
    def datagram_received(self, data: bytes, addr: tuple[str | Any, int]) -> None:
        """Note the address of each BMC that answers."""
        if is_ipmi_pong(data, self.tag):
            self.found.add(str(addr[0]))


async def find_bmcs(addresses: list[str], port: int = 623, wait: float = 2.0) -> set[str]:
    """Ping `addresses` (broadcast addresses, or single hosts) and return the addresses of the BMCs that answer.

    Sent twice, a second apart, since UDP can drop either; answers are collected for `wait` seconds after the last.
    """
    if not addresses:
        return set()
    tag = secrets.randbelow(255)
    loop = asyncio.get_running_loop()
    transport, collector = await loop.create_datagram_endpoint(
        lambda: _Collector(tag), local_addr=("0.0.0.0", 0), allow_broadcast=True
    )
    try:
        for attempt in range(2):
            for address in addresses:
                transport.sendto(presence_ping(tag), (address, port))
            await asyncio.sleep(1.0 if attempt == 0 else wait)
    finally:
        transport.close()
    return collector.found
