"""Software PTP (IEEE 1588-2008 / PTPv2) for Concordia -- honest scope.

What this is: a real PTPv2 wire implementation (Announce, two-step
Sync + Follow_Up, Delay_Req/Delay_Resp, E2E, UDP/IPv4 multicast
224.0.1.129 ports 319/320) with *software* timestamps, plus a
disciplined *virtual* clock (offset + frequency servo) that never
touches the host system clock. It interoperates with linuxptp ptp4l
acting as grandmaster (proven on the VPS, see
docs/trinity/concordia-ptp2110-soft.md) and can also act as a software
grandmaster for machines where ptp4l is absent.

What this is NOT: broadcast PTP. No PHC/NIC hardware timestamping, no
ST 2059-2 profile conformance claim, no grandmaster traceability.
Software timestamps on a loaded host are microsecond-to-millisecond
class, not the sub-microsecond class of a PTP NIC. Concordia therefore
stamps sources fed from this clock ``ptp-soft:<domain>``, never
``ptp:<domain>`` (that label stays reserved for measured hardware
PTP, see interfaces.py PTP_REQUIREMENTS).
"""
from __future__ import annotations

import socket
import struct
import threading
import time
from dataclasses import dataclass, field

PTP_MULTICAST = "224.0.1.129"
EVENT_PORT = 319
GENERAL_PORT = 320

MSG_SYNC = 0x0
MSG_DELAY_REQ = 0x1
MSG_FOLLOW_UP = 0x8
MSG_DELAY_RESP = 0x9
MSG_ANNOUNCE = 0xB

# flagField bits (IEEE 1588-2008 Table 20), first octet
FLAG_TWO_STEP = 0x0200


def _ts_to_ns(sec: int, nsec: int) -> int:
    return sec * 1_000_000_000 + nsec


def _ns_to_ts(ns: int) -> bytes:
    sec, nsec = divmod(int(ns), 1_000_000_000)
    return sec.to_bytes(6, "big") + struct.pack(">I", nsec)


@dataclass
class PtpMessage:
    msg_type: int
    domain: int
    flags: int
    correction_ns: float
    source_port_id: bytes          # 10 bytes: clockIdentity(8)+port(2)
    sequence_id: int
    log_interval: int
    origin_ns: int | None = None   # Sync/Follow_Up/Delay_Resp timestamp
    requesting_port_id: bytes | None = None  # Delay_Resp
    gm_identity: bytes | None = None         # Announce
    clock_class: int | None = None
    priority1: int | None = None
    priority2: int | None = None
    steps_removed: int | None = None

    @property
    def two_step(self) -> bool:
        return bool(self.flags & FLAG_TWO_STEP)


def parse_ptp(data: bytes) -> PtpMessage:
    if len(data) < 34:
        raise ValueError(f"PTP message too short: {len(data)} B")
    msg_type = data[0] & 0x0F
    version = data[1] & 0x0F
    if version != 2:
        raise ValueError(f"PTP version {version}, expected 2")
    length = struct.unpack(">H", data[2:4])[0]
    if length < 34:
        raise ValueError(f"PTP length {length} < header 34")
    if length > len(data):
        raise ValueError(f"PTP length {length} > datagram {len(data)}")
    domain = data[4]
    flags = struct.unpack(">H", data[6:8])[0]
    correction = struct.unpack(">q", data[8:16])[0] / 65536.0  # ns
    source_port_id = data[20:30]
    seq = struct.unpack(">H", data[30:32])[0]
    log_interval = struct.unpack(">b", data[33:34])[0]
    msg = PtpMessage(msg_type, domain, flags, correction,
                     source_port_id, seq, log_interval)
    body = data[34:length]
    if msg_type in (MSG_SYNC, MSG_FOLLOW_UP, MSG_DELAY_REQ, MSG_DELAY_RESP):
        if len(body) < 10:
            raise ValueError("PTP timestamp body too short")
        sec = int.from_bytes(body[0:6], "big")
        nsec = struct.unpack(">I", body[6:10])[0]
        if nsec >= 1_000_000_000:
            raise ValueError(f"PTP nsec out of range: {nsec}")
        msg.origin_ns = _ts_to_ns(sec, nsec)
        if msg_type == MSG_DELAY_RESP and len(body) >= 20:
            msg.requesting_port_id = body[10:20]
    elif msg_type == MSG_ANNOUNCE:
        if len(body) < 30:
            raise ValueError("Announce body too short")
        msg.priority1 = body[13]
        msg.clock_class = body[14]
        msg.priority2 = body[18]
        msg.gm_identity = body[19:27]
        msg.steps_removed = struct.unpack(">H", body[27:29])[0]
    return msg


def build_ptp(msg_type: int, domain: int, source_port_id: bytes,
              sequence_id: int, log_interval: int = 0,
              origin_ns: int = 0, flags: int = 0,
              requesting_port_id: bytes | None = None,
              gm_identity: bytes | None = None,
              priority1: int = 128, priority2: int = 128,
              clock_class: int = 248) -> bytes:
    control = {MSG_SYNC: 0, MSG_DELAY_REQ: 1, MSG_FOLLOW_UP: 2,
               MSG_DELAY_RESP: 3, MSG_ANNOUNCE: 5}.get(msg_type, 5)
    if msg_type == MSG_ANNOUNCE:
        body = (_ns_to_ts(origin_ns) + struct.pack(">h", 0) + b"\x00"
                + bytes([priority1, clock_class, 0xFE])
                + struct.pack(">H", 0xFFFF) + bytes([priority2])
                + (gm_identity or source_port_id[:8])
                + struct.pack(">H", 0) + bytes([0xA0]))  # timeSource internal
    elif msg_type == MSG_DELAY_RESP:
        body = _ns_to_ts(origin_ns) + (requesting_port_id or b"\x00" * 10)
    else:
        body = _ns_to_ts(origin_ns)
    header = (bytes([(msg_type & 0x0F), 2])
              + struct.pack(">H", 34 + len(body))
              + bytes([domain, 0])
              + struct.pack(">H", flags)
              + struct.pack(">q", 0)          # correctionField
              + b"\x00" * 4                    # reserved
              + source_port_id
              + struct.pack(">H", sequence_id & 0xFFFF)
              + bytes([control])
              + struct.pack(">b", log_interval))
    assert len(header) == 34
    return header + body


def clock_identity_from_mac(mac: bytes) -> bytes:
    """EUI-64 from EUI-48 (FFFE insertion), as ptp4l derives it."""
    if len(mac) != 6:
        raise ValueError("MAC must be 6 bytes")
    return mac[:3] + b"\xff\xfe" + mac[3:]


def format_clock_id(identity: bytes) -> str:
    return ".".join(f"{b:02x}" for b in identity)


class VirtualClock:
    """A clock disciplined by the PTP servo, never the system clock.

    now_ns() = system_time_ns * (1 + skew_ppm) + offset_ns, anchored so
    adjustments are continuous except for explicit steps. Injected
    initial offset/skew model an independent free-running oscillator
    (the proof harness uses this to show real convergence; on one host
    the underlying oscillator is shared, which the report states).
    """

    def __init__(self, initial_offset_ns: int = 0,
                 initial_skew_ppm: float = 0.0):
        self._lock = threading.Lock()
        self._anchor_sys_ns = time.time_ns()
        self._anchor_virt_ns = self._anchor_sys_ns + initial_offset_ns
        self._skew_ppm = float(initial_skew_ppm)
        self.steps = 0

    def now_ns(self) -> int:
        with self._lock:
            sys_ns = time.time_ns()
            elapsed = sys_ns - self._anchor_sys_ns
            return int(self._anchor_virt_ns
                       + elapsed * (1.0 + self._skew_ppm * 1e-6))

    def _reanchor_locked(self) -> int:
        virt = self.now_ns_locked()
        self._anchor_sys_ns = time.time_ns()
        self._anchor_virt_ns = virt
        return virt

    def now_ns_locked(self) -> int:
        sys_ns = time.time_ns()
        elapsed = sys_ns - self._anchor_sys_ns
        return int(self._anchor_virt_ns
                   + elapsed * (1.0 + self._skew_ppm * 1e-6))

    def step_ns(self, delta_ns: int) -> None:
        with self._lock:
            self._reanchor_locked()
            self._anchor_virt_ns += int(delta_ns)
            self.steps += 1

    def slew(self, phase_delta_ns: float, freq_delta_ppm: float) -> None:
        with self._lock:
            self._reanchor_locked()
            self._anchor_virt_ns += int(phase_delta_ns)
            self._skew_ppm += float(freq_delta_ppm)

    @property
    def skew_ppm(self) -> float:
        with self._lock:
            return self._skew_ppm


@dataclass
class OffsetSample:
    t_wall_ns: int          # system time when the sample completed
    offset_ns: float        # slave - master, measured (pre-correction)
    mean_path_delay_ns: float
    freq_ppm: float         # virtual clock skew after servo update
    stepped: bool


@dataclass
class PtpSlaveStats:
    domain: int
    grandmaster_id: str = ""
    samples: list = field(default_factory=list)  # of OffsetSample
    sync_received: int = 0
    follow_up_received: int = 0
    delay_resp_received: int = 0
    announces_received: int = 0

    def summary(self, settle_s: float = 0.0) -> dict:
        """Offset stats over all samples and over the settled tail."""
        def agg(samples):
            if not samples:
                return {"n": 0}
            offs = [s.offset_ns for s in samples]
            delays = [s.mean_path_delay_ns for s in samples]
            return {
                "n": len(offs),
                "offset_mean_ns": sum(offs) / len(offs),
                "offset_min_ns": min(offs),
                "offset_max_ns": max(offs),
                "offset_abs_max_ns": max(abs(o) for o in offs),
                "offset_std_ns": (sum((o - sum(offs) / len(offs)) ** 2
                                      for o in offs) / len(offs)) ** 0.5,
                "path_delay_mean_ns": sum(delays) / len(delays),
                "path_delay_min_ns": min(delays),
                "path_delay_max_ns": max(delays),
            }
        settled = self.samples
        if settle_s and self.samples:
            t0 = self.samples[0].t_wall_ns + int(settle_s * 1e9)
            settled = [s for s in self.samples if s.t_wall_ns >= t0] \
                or self.samples[-1:]
        first = self.samples[0].offset_ns if self.samples else None
        return {
            "domain": self.domain,
            "grandmaster_id": self.grandmaster_id,
            "clock_label": f"ptp-soft:{self.domain}",
            "sync_received": self.sync_received,
            "follow_up_received": self.follow_up_received,
            "delay_resp_received": self.delay_resp_received,
            "announces_received": self.announces_received,
            "first_offset_ns": first,
            "all": agg(self.samples),
            "settled": agg(settled),
            "settle_s": settle_s,
            "final_freq_ppm": (self.samples[-1].freq_ppm
                               if self.samples else None),
        }


_SO_TIMESTAMPNS = 35  # Linux


def _enable_rx_timestamps(sock: socket.socket) -> bool:
    try:
        sock.setsockopt(socket.SOL_SOCKET, _SO_TIMESTAMPNS, 1)
        return True
    except OSError:
        return False


def _recv_with_ts(sock: socket.socket, bufsize: int = 2048):
    """Return (data, addr, kernel_rx_ns or None). Software timestamp
    taken by the kernel at packet reception when available."""
    try:
        data, anc, _flags, addr = sock.recvmsg(
            bufsize, socket.CMSG_SPACE(16))
    except (AttributeError, OSError):
        data, addr = sock.recvfrom(bufsize)
        return data, addr, None
    rx_ns = None
    for level, typ, cdata in anc:
        if level == socket.SOL_SOCKET and typ == _SO_TIMESTAMPNS \
                and len(cdata) >= 16:
            sec, nsec = struct.unpack("qq", cdata[:16])
            rx_ns = _ts_to_ns(sec, nsec)
    return data, addr, rx_ns


class PtpSlave:
    """PTPv2 E2E slave disciplining a VirtualClock (software stamps).

    Interoperates with ptp4l grandmaster (two-step) and with
    PtpGrandmaster below. Delay_Req is unicast to the grandmaster
    (learned from Sync source address), as ptp4l expects in E2E.
    """

    def __init__(self, iface_ip: str, domain: int = 127,
                 clock: VirtualClock | None = None,
                 identity: bytes | None = None,
                 step_threshold_ns: int = 1_000_000,
                 kp: float = 0.3, ki_ppm_per_s: float = 0.05):
        self.iface_ip = iface_ip
        self.domain = domain
        self.clock = clock or VirtualClock()
        ident = identity or clock_identity_from_mac(
            bytes.fromhex("020000000001"))
        self.port_id = ident + struct.pack(">H", 1)
        self.step_threshold_ns = step_threshold_ns
        self.kp = kp
        self.ki = ki_ppm_per_s
        self.stats = PtpSlaveStats(domain=domain)
        self._stop = threading.Event()
        self._pending_sync: dict[int, tuple[int, str]] = {}  # seq->(t2,gm_ip)
        self._pending_delay: dict[int, tuple[int, int, int]] = {}
        # seq -> (t1, t2, t3) awaiting Delay_Resp t4
        self._delay_seq = 0
        self._last_delay_req_mono = 0.0
        self._last_sample_wall_ns: int | None = None
        self.kernel_rx_ts = False

    def _bind(self, port: int) -> socket.socket:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM,
                          socket.IPPROTO_UDP)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("", port))
        mreq = socket.inet_aton(PTP_MULTICAST) \
            + socket.inet_aton(self.iface_ip)
        s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        s.settimeout(0.5)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF,
                     4 * 1024 * 1024)
        self.kernel_rx_ts = _enable_rx_timestamps(s) or self.kernel_rx_ts
        return s

    def run(self, seconds: float) -> PtpSlaveStats:
        event = self._bind(EVENT_PORT)
        general = self._bind(GENERAL_PORT)
        deadline = time.monotonic() + seconds
        # Sender socket bound to GENERAL_PORT: ptp4l unicasts
        # Delay_Resp to <our ip>:320; read it here too (the multicast
        # general socket may or may not also get a copy; pending-pop
        # deduplicates).
        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sender.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sender.bind((self.iface_ip, GENERAL_PORT))
        sender.settimeout(0.5)
        _enable_rx_timestamps(sender)
        self._sender = sender
        threads = [
            threading.Thread(target=self._rx_loop,
                             args=(event, deadline), daemon=True),
            threading.Thread(target=self._rx_loop,
                             args=(general, deadline), daemon=True),
            threading.Thread(target=self._rx_loop,
                             args=(sender, deadline), daemon=True),
        ]
        for t in threads:
            t.start()
        while time.monotonic() < deadline and not self._stop.is_set():
            time.sleep(0.05)
        self._stop.set()
        for t in threads:
            t.join(timeout=2)
        event.close()
        general.close()
        sender.close()
        return self.stats

    def _rx_loop(self, sock: socket.socket, deadline: float) -> None:
        while time.monotonic() < deadline and not self._stop.is_set():
            try:
                data, addr, rx_ns = _recv_with_ts(sock)
            except socket.timeout:
                continue
            except OSError:
                return
            sys_rx_ns = rx_ns if rx_ns is not None else time.time_ns()
            # Virtual-clock reading at reception: map system rx stamp
            # through the current virtual offset/skew approximation.
            virt_rx_ns = self.clock.now_ns() \
                - (time.time_ns() - sys_rx_ns)
            try:
                msg = parse_ptp(data)
            except ValueError:
                continue
            if msg.domain != self.domain:
                continue
            if msg.source_port_id == self.port_id:
                continue
            self._handle(msg, addr, virt_rx_ns, sock)

    def _handle(self, msg: PtpMessage, addr, virt_rx_ns: int,
                sock: socket.socket) -> None:
        if msg.msg_type == MSG_ANNOUNCE:
            self.stats.announces_received += 1
            if msg.gm_identity:
                self.stats.grandmaster_id = format_clock_id(
                    msg.gm_identity)
        elif msg.msg_type == MSG_SYNC:
            self.stats.sync_received += 1
            if msg.two_step:
                self._pending_sync[msg.sequence_id] = (virt_rx_ns,
                                                       addr[0])
            else:
                self._start_delay(msg.origin_ns, virt_rx_ns, addr[0],
                                  sock)
        elif msg.msg_type == MSG_FOLLOW_UP:
            self.stats.follow_up_received += 1
            pending = self._pending_sync.pop(msg.sequence_id, None)
            if pending is not None:
                t2, gm_ip = pending
                t1 = msg.origin_ns + int(msg.correction_ns)
                self._start_delay(t1, t2, gm_ip, sock)
        elif msg.msg_type == MSG_DELAY_RESP:
            if msg.requesting_port_id != self.port_id:
                return
            self.stats.delay_resp_received += 1
            pending = self._pending_delay.pop(msg.sequence_id, None)
            if pending is None:
                return
            t1, t2, t3 = pending
            t4 = msg.origin_ns + int(msg.correction_ns)
            self._servo(t1, t2, t3, t4)

    def _start_delay(self, t1: int, t2: int, gm_ip: str,
                     sock: socket.socket) -> None:
        # Rate-limit Delay_Req: a Sync flood (spoofed source) must not
        # turn the slave into a reflector toward the claimed GM.
        # Legit sync is 8/s in our profile; 50/s is generous headroom.
        now_mono = time.monotonic()
        if now_mono - self._last_delay_req_mono < 0.02:
            return
        self._last_delay_req_mono = now_mono
        self._delay_seq = (self._delay_seq + 1) & 0xFFFF
        seq = self._delay_seq
        t3 = self.clock.now_ns()
        pkt = build_ptp(MSG_DELAY_REQ, self.domain, self.port_id, seq,
                        log_interval=0, origin_ns=t3)
        # Send from the event socket if we have it; any UDP socket
        # reaches the GM, which replies to our source port... ptp4l
        # replies Delay_Resp to the Delay_Req source address/port.
        # We therefore send from a socket bound to GENERAL_PORT so the
        # response lands where we listen. The rx loop's socket may be
        # either; create the sender once, bound to 320.
        sender = self._sender
        t3 = self.clock.now_ns()
        pkt = build_ptp(MSG_DELAY_REQ, self.domain, self.port_id, seq,
                        log_interval=0, origin_ns=t3)
        self._pending_delay[seq] = (t1, t2, t3)
        sender.sendto(pkt, (gm_ip, EVENT_PORT))

    def _servo(self, t1: int, t2: int, t3: int, t4: int) -> None:
        offset = ((t2 - t1) - (t4 - t3)) / 2.0     # slave - master
        # Sanity bound: PTP has no source authentication, so a spoofed
        # exchange must not step the (virtual) clock by absurd amounts.
        # 2 s is far above any real acquisition offset we accept.
        if abs(offset) > 2_000_000_000:
            return
        delay = ((t2 - t1) + (t4 - t3)) / 2.0
        # Servo input is the median of the last 5 raw offsets
        # (software timestamps on a loaded host spike; the raw sample
        # is still what gets recorded/reported).
        hist = getattr(self, "_offset_hist", None)
        if hist is None:
            hist = self._offset_hist = []
        hist.append(offset)
        del hist[:-5]
        servo_offset = sorted(hist)[len(hist) // 2]
        now_wall = time.time_ns()
        dt = 1.0
        if self._last_sample_wall_ns is not None:
            dt = max(0.01, (now_wall - self._last_sample_wall_ns) / 1e9)
        self._last_sample_wall_ns = now_wall
        stepped = False
        if abs(offset) > self.step_threshold_ns:
            self.clock.step_ns(-int(offset))
            stepped = True
            hist.clear()
        else:
            # PI: phase slew kp*offset now, frequency integral term.
            freq_delta = -self.ki * (servo_offset / 1000.0) * dt
            freq_delta = max(-50.0, min(50.0, freq_delta))
            self.clock.slew(-self.kp * servo_offset, freq_delta)
        self.stats.samples.append(OffsetSample(
            t_wall_ns=now_wall, offset_ns=offset,
            mean_path_delay_ns=delay,
            freq_ppm=self.clock.skew_ppm, stepped=stepped))
        if len(self.stats.samples) > 40000:
            del self.stats.samples[:-20000]


class PtpGrandmaster:
    """Minimal software grandmaster (two-step, E2E) on the system
    clock. For hosts without ptp4l; clockClass 248 (not traceable),
    never a broadcast claim."""

    def __init__(self, iface_ip: str, domain: int = 127,
                 sync_interval_s: float = 0.125,
                 identity: bytes | None = None, priority1: int = 128):
        self.iface_ip = iface_ip
        self.domain = domain
        self.sync_interval_s = sync_interval_s
        ident = identity or clock_identity_from_mac(
            bytes.fromhex("020000000002"))
        self.port_id = ident + struct.pack(">H", 1)
        self.identity = ident
        self.priority1 = priority1
        self._stop = threading.Event()
        self.sync_sent = 0
        self.delay_req_answered = 0

    def run(self, seconds: float) -> dict:
        event = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        event.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        event.bind(("", EVENT_PORT))
        mreq = socket.inet_aton(PTP_MULTICAST) \
            + socket.inet_aton(self.iface_ip)
        event.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        event.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
                         socket.inet_aton(self.iface_ip))
        event.settimeout(0.2)
        _enable_rx_timestamps(event)
        general = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        general.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
                           socket.inet_aton(self.iface_ip))
        deadline = time.monotonic() + seconds
        rx = threading.Thread(target=self._delay_loop,
                              args=(event, deadline), daemon=True)
        rx.start()
        seq = 0
        log_interval = round(__import__("math").log2(
            self.sync_interval_s)) if self.sync_interval_s > 0 else 0
        next_sync = time.monotonic()
        next_announce = 0.0
        while time.monotonic() < deadline and not self._stop.is_set():
            now = time.monotonic()
            if now >= next_announce:
                pkt = build_ptp(MSG_ANNOUNCE, self.domain, self.port_id,
                                seq, log_interval=0,
                                origin_ns=time.time_ns(),
                                gm_identity=self.identity,
                                priority1=self.priority1)
                general.sendto(pkt, (PTP_MULTICAST, GENERAL_PORT))
                next_announce = now + 1.0
            if now >= next_sync:
                seq = (seq + 1) & 0xFFFF
                t1 = time.time_ns()
                sync = build_ptp(MSG_SYNC, self.domain, self.port_id,
                                 seq, log_interval=log_interval,
                                 origin_ns=0, flags=FLAG_TWO_STEP)
                event.sendto(sync, (PTP_MULTICAST, EVENT_PORT))
                follow = build_ptp(MSG_FOLLOW_UP, self.domain,
                                   self.port_id, seq,
                                   log_interval=log_interval,
                                   origin_ns=t1)
                general.sendto(follow, (PTP_MULTICAST, GENERAL_PORT))
                self.sync_sent += 1
                next_sync = now + self.sync_interval_s
            time.sleep(0.002)
        self._stop.set()
        rx.join(timeout=2)
        event.close()
        general.close()
        return {"sync_sent": self.sync_sent,
                "delay_req_answered": self.delay_req_answered,
                "grandmaster_id": format_clock_id(self.identity),
                "domain": self.domain}

    def _delay_loop(self, event: socket.socket, deadline: float) -> None:
        general = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        while time.monotonic() < deadline and not self._stop.is_set():
            try:
                data, addr, rx_ns = _recv_with_ts(event)
            except socket.timeout:
                continue
            except OSError:
                return
            t4 = rx_ns if rx_ns is not None else time.time_ns()
            try:
                msg = parse_ptp(data)
            except ValueError:
                continue
            if msg.msg_type != MSG_DELAY_REQ or msg.domain != self.domain:
                continue
            resp = build_ptp(MSG_DELAY_RESP, self.domain, self.port_id,
                             msg.sequence_id, log_interval=0,
                             origin_ns=t4,
                             requesting_port_id=msg.source_port_id)
            general.sendto(resp, (addr[0], GENERAL_PORT))
            self.delay_req_answered += 1
        general.close()


def parse_ptp4l_log(text: str) -> dict:
    """Stats from ptp4l slave log lines:
    'ptp4l[...]: master offset <ns> s<state> freq <ppb> path delay <ns>'
    plus port state transitions. Pure parsing, no fabrication."""
    import re
    offsets, delays, freqs = [], [], []
    states = []
    pat = re.compile(r"master offset\s+(-?\d+)\s+s(\d)\s+freq\s+"
                     r"([+-]?\d+)\s+path delay\s+(-?\d+)")
    for line in text.splitlines():
        m = pat.search(line)
        if m:
            offsets.append(int(m.group(1)))
            freqs.append(int(m.group(3)))
            delays.append(int(m.group(4)))
        if " to " in line and "port " in line:
            states.append(line.strip())
    def agg(vals):
        if not vals:
            return {"n": 0}
        mean = sum(vals) / len(vals)
        return {"n": len(vals), "mean": mean, "min": min(vals),
                "max": max(vals), "abs_max": max(abs(v) for v in vals),
                "std": (sum((v - mean) ** 2 for v in vals)
                        / len(vals)) ** 0.5}
    # settled = second half of samples (convergence tail)
    half = len(offsets) // 2
    return {
        "offset_ns": agg(offsets),
        "offset_ns_settled_second_half": agg(offsets[half:]),
        "path_delay_ns": agg(delays),
        "freq_ppb": agg(freqs),
        "first_offset_ns": offsets[0] if offsets else None,
        "last_offset_ns": offsets[-1] if offsets else None,
        "port_states": states,
    }
