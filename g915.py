"""Control Logitech G915 lighting and G-keys through the generic Windows HID driver.

No G HUB, no pip packages: uses ctypes to call hid.dll / setupapi.dll and
speaks Logitech's HID++ 2.0 protocol (features 0x8071 "RGB Effects", 0x8081
"Per-key lighting" and 0x8100 "Onboard Profiles").

Usage:  python g915.py [RRGGBB] [--save] [--profile N]
                                     base colour (default 0000FF = blue),
                                     with the per-key colours in KEY_COLORS on top.
                                     --save also stores the base colour in the
                                     keyboard's flash (profile 1 = M1 by default);
                                     per-key colours are lost at power-off

        python g915.py gkeys         show what G1-G5 send in each profile (M1-M3)
        python g915.py gkeys F13 F14 F15 F16 F17 [--profile N]
                                     store new keys for G1-G5 in the keyboard's flash
                                     (profile 1 = M1 by default). Needed only once.
        Factory defaults: M1 = F1 F2 F3 F4 F5, M2 = 1 2 3 4 5, M3 = 6 7 8 9 0
"""
import argparse
import ctypes
import sys
from ctypes import wintypes as wt

LOGITECH_VID = 0x046D
RECEIVER_PIDS = {0xC541}  # G915 LIGHTSPEED receiver
WIRED_PIDS = {0xC33E}  # G915 over USB cable

REPORT_LONG = 0x11
LONG_LEN = 20
SW_ID = 0x0A
TIMEOUT_MS = 1000

FEATURE_ROOT = 0x0000
FEATURE_NAME = 0x0005
FEATURE_RGB_EFFECTS = 0x8071
EFFECT_ID_FIXED = 0x0001
FEATURE_PER_KEY = 0x8081
FEATURE_ONBOARD_PROFILES = 0x8100

# HID keyboard usage codes that can be assigned to G-keys
KEY_CODES = {
    **{f"F{n}": 0x3A + n - 1 for n in range(1, 13)},
    **{f"F{n}": 0x68 + n - 13 for n in range(13, 25)},
    **{str(n): 0x1E + n - 1 for n in range(1, 10)}, "0": 0x27,
}

# Per-key zone IDs (feature 0x8081). Regular keys are their HID usage code - 3.
KEYS = {
    "ENTER": 0x25,
    "NUMPAD_ENTER": 0x55,
    "BRIGHTNESS": 0x99,
    "PLAY": 0x9B, "PREV": 0x9C, "NEXT": 0x9D, "STOP": 0x9E,
    "G1": 0xB4, "G2": 0xB5, "G3": 0xB6, "G4": 0xB7, "G5": 0xB8,
    "LOGO": 0xD2,
}

KEY_COLORS = {
    "G1": "FF0000", "G2": "FF0000", "G3": "FF0000", "G4": "FF0000", "G5": "FF0000",
    "ENTER": "00FF00", "NUMPAD_ENTER": "00FF00",
}

HIDPP_ERRORS = {
    0x01: "UNKNOWN", 0x02: "INVALID_ARGUMENT", 0x03: "OUT_OF_RANGE",
    0x04: "HW_ERROR", 0x05: "LOGITECH_INTERNAL", 0x06: "INVALID_FEATURE_INDEX",
    0x07: "INVALID_FUNCTION_ID", 0x08: "BUSY", 0x09: "UNSUPPORTED",
}

# --- Win32 plumbing ---------------------------------------------------------

setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
hid = ctypes.WinDLL("hid", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ_WRITE = 0x3
OPEN_EXISTING = 3
FILE_FLAG_OVERLAPPED = 0x40000000
INVALID_HANDLE_VALUE = wt.HANDLE(-1).value
DIGCF_PRESENT = 0x2
DIGCF_DEVICEINTERFACE = 0x10
ERROR_IO_PENDING = 997
WAIT_OBJECT_0 = 0


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wt.DWORD), ("Data2", wt.WORD), ("Data3", wt.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("InterfaceClassGuid", GUID),
                ("Flags", wt.DWORD), ("Reserved", ctypes.c_void_p)]


class HIDD_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Size", wt.ULONG), ("VendorID", wt.USHORT),
                ("ProductID", wt.USHORT), ("VersionNumber", wt.USHORT)]


class HIDP_CAPS(ctypes.Structure):
    _fields_ = [("Usage", wt.USHORT), ("UsagePage", wt.USHORT),
                ("InputReportByteLength", wt.USHORT),
                ("OutputReportByteLength", wt.USHORT),
                ("FeatureReportByteLength", wt.USHORT),
                ("Reserved", wt.USHORT * 17),
                ("Fields", wt.USHORT * 10)]


class OVERLAPPED(ctypes.Structure):
    _fields_ = [("Internal", ctypes.c_void_p), ("InternalHigh", ctypes.c_void_p),
                ("Offset", wt.DWORD), ("OffsetHigh", wt.DWORD),
                ("hEvent", wt.HANDLE)]


setupapi.SetupDiGetClassDevsW.restype = wt.HANDLE
setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(GUID), wt.LPCWSTR, wt.HWND, wt.DWORD]
setupapi.SetupDiEnumDeviceInterfaces.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(GUID),
                                                 wt.DWORD, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA)]
setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [wt.HANDLE, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
                                                      ctypes.c_void_p, wt.DWORD,
                                                      ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
setupapi.SetupDiDestroyDeviceInfoList.argtypes = [wt.HANDLE]
kernel32.CreateFileW.restype = wt.HANDLE
kernel32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p,
                                 wt.DWORD, wt.DWORD, wt.HANDLE]
kernel32.CreateEventW.restype = wt.HANDLE
kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.BOOL, wt.LPCWSTR]
kernel32.ReadFile.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD,
                              ctypes.POINTER(wt.DWORD), ctypes.POINTER(OVERLAPPED)]
kernel32.WriteFile.argtypes = kernel32.ReadFile.argtypes
kernel32.GetOverlappedResult.argtypes = [wt.HANDLE, ctypes.POINTER(OVERLAPPED),
                                         ctypes.POINTER(wt.DWORD), wt.BOOL]
kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
kernel32.CancelIo.argtypes = [wt.HANDLE]
kernel32.CloseHandle.argtypes = [wt.HANDLE]
hid.HidD_GetHidGuid.argtypes = [ctypes.POINTER(GUID)]
hid.HidD_GetAttributes.argtypes = [wt.HANDLE, ctypes.POINTER(HIDD_ATTRIBUTES)]
hid.HidD_GetPreparsedData.argtypes = [wt.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]


def hid_device_paths():
    guid = GUID()
    hid.HidD_GetHidGuid(ctypes.byref(guid))
    devinfo = setupapi.SetupDiGetClassDevsW(ctypes.byref(guid), None, None,
                                            DIGCF_PRESENT | DIGCF_DEVICEINTERFACE)
    if devinfo == INVALID_HANDLE_VALUE:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        i = 0
        while True:
            iface = SP_DEVICE_INTERFACE_DATA(cbSize=ctypes.sizeof(SP_DEVICE_INTERFACE_DATA))
            if not setupapi.SetupDiEnumDeviceInterfaces(devinfo, None, ctypes.byref(guid), i,
                                                        ctypes.byref(iface)):
                return
            i += 1
            size = wt.DWORD()
            setupapi.SetupDiGetDeviceInterfaceDetailW(devinfo, ctypes.byref(iface), None, 0,
                                                      ctypes.byref(size), None)
            buf = ctypes.create_string_buffer(size.value)
            # cbSize of SP_DEVICE_INTERFACE_DETAIL_DATA_W: 8 on 64-bit, 6 on 32-bit
            ctypes.c_uint32.from_buffer(buf).value = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            if setupapi.SetupDiGetDeviceInterfaceDetailW(devinfo, ctypes.byref(iface), buf, size,
                                                         None, None):
                yield ctypes.wstring_at(ctypes.addressof(buf) + 4)
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(devinfo)


def describe(path):
    """Return (vid, pid, usage_page, usage, output_len) without opening for I/O."""
    h = kernel32.CreateFileW(path, 0, FILE_SHARE_READ_WRITE, None, OPEN_EXISTING, 0, None)
    if h == INVALID_HANDLE_VALUE:
        return None
    try:
        attrs = HIDD_ATTRIBUTES(Size=ctypes.sizeof(HIDD_ATTRIBUTES))
        if not hid.HidD_GetAttributes(h, ctypes.byref(attrs)):
            return None
        pp = ctypes.c_void_p()
        if not hid.HidD_GetPreparsedData(h, ctypes.byref(pp)):
            return None
        caps = HIDP_CAPS()
        hid.HidP_GetCaps(pp, ctypes.byref(caps))
        hid.HidD_FreePreparsedData(pp)
        return attrs.VendorID, attrs.ProductID, caps.UsagePage, caps.Usage, caps.OutputReportByteLength
    finally:
        kernel32.CloseHandle(h)


class HidDevice:
    def __init__(self, path):
        self.path = path
        self.h = kernel32.CreateFileW(path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ_WRITE,
                                      None, OPEN_EXISTING, FILE_FLAG_OVERLAPPED, None)
        if self.h == INVALID_HANDLE_VALUE:
            raise ctypes.WinError(ctypes.get_last_error())
        self.event = kernel32.CreateEventW(None, True, False, None)

    def close(self):
        kernel32.CloseHandle(self.event)
        kernel32.CloseHandle(self.h)

    def _io(self, fn, buf, timeout_ms):
        ov = OVERLAPPED(hEvent=self.event)
        n = wt.DWORD()
        if not fn(self.h, buf, len(buf), None, ctypes.byref(ov)):
            err = ctypes.get_last_error()
            if err != ERROR_IO_PENDING:
                raise ctypes.WinError(err)
            if kernel32.WaitForSingleObject(self.event, timeout_ms) != WAIT_OBJECT_0:
                kernel32.CancelIo(self.h)
                kernel32.GetOverlappedResult(self.h, ctypes.byref(ov), ctypes.byref(n), True)
                return None
        if not kernel32.GetOverlappedResult(self.h, ctypes.byref(ov), ctypes.byref(n), True):
            raise ctypes.WinError(ctypes.get_last_error())
        return buf.raw[:n.value]

    def write(self, data):
        buf = ctypes.create_string_buffer(bytes(data), LONG_LEN)
        if self._io(kernel32.WriteFile, buf, TIMEOUT_MS) is None:
            raise TimeoutError("HID write timed out")

    def read(self, timeout_ms):
        return self._io(kernel32.ReadFile, ctypes.create_string_buffer(LONG_LEN), timeout_ms)


# --- HID++ 2.0 --------------------------------------------------------------

class HidppError(Exception):
    pass


class Hidpp:
    def __init__(self, dev, index):
        self.dev = dev
        self.index = index
        self._features = {}

    def request(self, feat_idx, func, params=b"", timeout_ms=TIMEOUT_MS):
        msg = bytes([REPORT_LONG, self.index, feat_idx, (func << 4) | SW_ID]) + bytes(params)
        self.dev.write(msg.ljust(LONG_LEN, b"\0"))
        while True:
            r = self.dev.read(timeout_ms)
            if r is None:
                raise TimeoutError(f"no answer from device index {self.index:#04x}")
            if len(r) < 4 or r[0] != REPORT_LONG or r[1] != self.index:
                continue
            if r[2] == 0xFF and r[3] == feat_idx and r[4] == msg[3]:
                raise HidppError(HIDPP_ERRORS.get(r[5], f"error {r[5]:#04x}"))
            if r[2] == feat_idx and r[3] == msg[3]:
                return r[4:]

    def feature_index(self, feature_id):
        if feature_id not in self._features:
            r = self.request(0x00, 0, feature_id.to_bytes(2, "big"))
            self._features[feature_id] = r[0] or None
        return self._features[feature_id]

    def ping(self):
        r = self.request(0x00, 1, b"\0\0\x5A", timeout_ms=TIMEOUT_MS)
        return r[2] == 0x5A, f"{r[0]}.{r[1]}"

    def name(self):
        idx = self.feature_index(FEATURE_NAME)
        if not idx:
            return "?"
        length = self.request(idx, 0)[0]
        out = b""
        while len(out) < length:
            out += self.request(idx, 1, bytes([len(out)]))
        return out[:length].decode(errors="replace")


def find_hidpp_interfaces():
    for path in hid_device_paths():
        info = describe(path)
        if not info:
            continue
        vid, pid, page, usage, out_len = info
        # HID++ long reports live on the vendor collection 0xFF00 / usage 0x0002
        if vid == LOGITECH_VID and page == 0xFF00 and usage == 0x0002 and out_len == LONG_LEN:
            if pid in RECEIVER_PIDS:
                yield path, pid, range(1, 7)
            elif pid in WIRED_PIDS:
                yield path, pid, [0xFF]


def find_keyboard():
    for path, pid, indices in find_hidpp_interfaces():
        print(f"HID++ interface {pid=:#06x}: {path}")
        dev = HidDevice(path)
        for index in indices:
            h = Hidpp(dev, index)
            try:
                ok, proto = h.ping()
            except (TimeoutError, HidppError):
                continue
            if not ok:
                continue
            name = h.name()
            rgb = h.feature_index(FEATURE_RGB_EFFECTS)
            print(f"  slot {index}: '{name}' HID++ {proto}, RGB effects feature idx={rgb}")
            if rgb:
                return h
        dev.close()
    return None


def list_effects(h, rgb_idx):
    """Yield (cluster, effect_index, effect_id) until the device says out of range."""
    for cluster in range(8):
        try:
            h.request(rgb_idx, 0, bytes([cluster, 0xFF]))
        except HidppError:
            return
        for eff in range(32):
            try:
                r = h.request(rgb_idx, 0, bytes([cluster, eff]))
            except HidppError:
                break
            yield cluster, eff, int.from_bytes(r[2:4], "big")


def set_effect_control(h, software):
    """Choose who runs the lighting effects: this PC, or the keyboard's stored profile.

    Fixed colours can only be set live under software control; loading a profile
    hands control back to the keyboard. Other control flags are left alone.
    """
    idx = h.feature_index(FEATURE_RGB_EFFECTS)
    flags, events = h.request(idx, 5, b"\0")[1:3]
    wanted = flags | 1 if software else flags & ~1
    if wanted != flags:
        h.request(idx, 5, bytes([1, wanted, events]))


def set_all(h, r, g, b):
    rgb_idx = h.feature_index(FEATURE_RGB_EFFECTS)
    fixed = {}
    for cluster, eff, eff_id in list_effects(h, rgb_idx):
        print(f"  cluster {cluster} effect #{eff}: id {eff_id:#06x}")
        if eff_id == EFFECT_ID_FIXED:
            fixed.setdefault(cluster, eff)
    if not fixed:
        raise SystemExit("No 'fixed color' effect found on any cluster")
    for cluster, eff in fixed.items():
        params = bytearray(13)
        params[0], params[1] = cluster, eff
        params[2:5] = bytes([r, g, b])
        params[12] = 0x01  # persist (the G915 reports no support; see save_base_color)
        h.request(rgb_idx, 1, params)
        print(f"  cluster {cluster}: set to #{r:02X}{g:02X}{b:02X}")


def supported_zones(h, idx):
    """Zone IDs the keyboard reports as lit, from getInfo(0, page) bitmaps of 14 bytes."""
    zones = []
    for page in range(16):
        try:
            bitmap = h.request(idx, 0, bytes([0, page]))[2:16]
        except HidppError:
            break
        for byte_no, byte in enumerate(bitmap):
            for bit in range(8):
                zone = page * 112 + byte_no * 8 + bit
                if byte >> bit & 1 and zone:
                    zones.append(zone)
    return zones


def set_keys(h, base, key_colors, save=False):
    """Paint every key `base`, then the given {zone_id: (r, g, b)} on top, as one frame.

    `save` asks the keyboard to keep the frame in non-volatile memory too. The G915
    accepts this but does not restore the frame after a power cycle.
    """
    idx = h.feature_index(FEATURE_PER_KEY)
    if not idx:
        raise SystemExit("Keyboard has no per-key lighting feature (0x8081)")
    groups = {base: [z for z in supported_zones(h, idx) if z not in key_colors]}
    for zone, color in key_colors.items():
        groups.setdefault(color, []).append(zone)
    for (r, g, b), zones in groups.items():
        # setRgbZonesSingleValue: one colour for up to 13 zones per message
        for i in range(0, len(zones), 13):
            h.request(idx, 6, bytes([r, g, b]) + bytes(zones[i:i + 13]))
    h.request(idx, 7, bytes([1 if save else 0]))  # frameEnd: show the frame
    print(f"  per-key: {len(groups[base])} keys base colour, {len(key_colors)} keys custom")


# --- Onboard profiles (G-keys) ----------------------------------------------

GKEY_COUNT = 5
GKEY_OFFSET = 0x20  # G1 binding within a profile sector; 4 bytes per G-key
LIGHT_OFFSET = 0xD0  # four effects: logo, keys, logo when idle, keys when idle
LIGHT_LEN = 11
BIND_KEYBOARD = b"\x80\x02"  # followed by modifier bitmask and key usage code


def crc_ccitt(data):
    crc = 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = (crc << 1 ^ 0x1021 if crc & 0x8000 else crc << 1) & 0xFFFF
    return crc


def onboard_info(h):
    """Return (feature_index, profile_count, sector_size)."""
    idx = h.feature_index(FEATURE_ONBOARD_PROFILES)
    if not idx:
        raise SystemExit("Keyboard has no onboard profiles feature (0x8100)")
    r = h.request(idx, 0)
    return idx, r[3], int.from_bytes(r[7:9], "big")


def read_sector(h, idx, sector, size):
    out = b""
    while len(out) < size:
        offset = min(len(out), size - 16)  # reads are always 16 bytes
        r = h.request(idx, 5, sector.to_bytes(2, "big") + offset.to_bytes(2, "big"))
        out += r[len(out) - offset:16]
    return out


def write_sector(h, idx, sector, data):
    h.request(idx, 6, sector.to_bytes(2, "big") + b"\0\0" + len(data).to_bytes(2, "big"))
    for i in range(0, len(data), 16):
        h.request(idx, 7, data[i:i + 16])
    h.request(idx, 8)


def gkey_bindings(data):
    names = {code: name for name, code in KEY_CODES.items()}
    for i in range(GKEY_COUNT):
        b = data[GKEY_OFFSET + 4 * i:GKEY_OFFSET + 4 * i + 4]
        yield names.get(b[3], b.hex()) if b[:3] == BIND_KEYBOARD + b"\0" else b.hex()


def show_gkeys(h):
    idx, profiles, size = onboard_info(h)
    if h.request(idx, 2)[0] != 1:
        print("  note: keyboard is in host mode (G HUB?), onboard profiles are inactive")
    active = int.from_bytes(h.request(idx, 4)[:2], "big")
    for sector in range(1, profiles + 1):
        keys = " ".join(f"G{i}={k}" for i, k in
                        enumerate(gkey_bindings(read_sector(h, idx, sector, size)), 1))
        print(f"  profile {sector} (M{sector}): {keys}{'  <- active' if sector == active else ''}")


def update_profile(h, profile, changes):
    """Patch {offset: bytes} into a profile's flash sector, verify it and load it."""
    idx, profiles, size = onboard_info(h)
    if not 1 <= profile <= profiles:
        raise SystemExit(f"Profile must be 1-{profiles}")
    old = read_sector(h, idx, profile, size)
    # A valid checksum means we read the sector correctly and know its format.
    if crc_ccitt(old[:-2]) != int.from_bytes(old[-2:], "big"):
        raise SystemExit(f"Profile {profile} has a bad checksum, not touching it")
    new = bytearray(old)
    for offset, data in changes.items():
        new[offset:offset + len(data)] = data
    new[-2:] = crc_ccitt(new[:-2]).to_bytes(2, "big")
    if new == old:
        print(f"  profile {profile}: already stored, nothing to write")
        return
    write_sector(h, idx, profile, bytes(new))
    if read_sector(h, idx, profile, size) != new:
        raise SystemExit("Verification failed: flash content differs, please run again")
    active = h.request(idx, 4)[:2]
    if int.from_bytes(active, "big") == profile:
        h.request(idx, 3, active)  # reselect so that the new content is loaded
    print(f"  profile {profile}: written to flash and verified")


def set_gkeys(h, profile, names):
    update_profile(h, profile, {
        GKEY_OFFSET + 4 * i: BIND_KEYBOARD + bytes([0, KEY_CODES[name]])
        for i, name in enumerate(names)})


def save_base_color(h, profile, rgb):
    """Store a fixed colour as the profile's lighting, at half brightness when idle."""
    def fixed(color):
        return bytes([EFFECT_ID_FIXED, *color]).ljust(LIGHT_LEN, b"\0")
    normal, dimmed = fixed(rgb), fixed(c // 2 for c in rgb)
    update_profile(h, profile, {LIGHT_OFFSET: normal * 2 + dimmed * 2})


def parse_gkeys_args(args):
    """Return (profile, key names); no names means just show the bindings."""
    parser = argparse.ArgumentParser(prog="g915.py gkeys")
    parser.add_argument("keys", nargs="*", type=str.upper, metavar="KEY",
                        help="five keys for G1-G5: F1-F24 or 0-9")
    parser.add_argument("--profile", type=int, default=1, help="1-3 = M1-M3 (default 1)")
    ns = parser.parse_args(args)
    if ns.keys and len(ns.keys) != GKEY_COUNT:
        parser.error(f"expected {GKEY_COUNT} keys, got {len(ns.keys)}")
    unknown = [k for k in ns.keys if k not in KEY_CODES]
    if unknown:
        parser.error(f"unknown key(s): {' '.join(unknown)}")
    return ns.profile, ns.keys


def connect():
    for _ in range(3):  # the first ping only wakes a sleeping keyboard
        h = find_keyboard()
        if h:
            return h
    raise SystemExit("G915 not found. Press a key to wake it up and try again.")


def main():
    if sys.argv[1:2] == ["gkeys"]:
        profile, names = parse_gkeys_args(sys.argv[2:])
        h = connect()
        if names:
            set_gkeys(h, profile, names)
        show_gkeys(h)
        h.dev.close()
        return
    parser = argparse.ArgumentParser(prog="g915.py", epilog="G-keys: g915.py gkeys --help")
    parser.add_argument("color", nargs="?", default="0000FF", help="base colour as RRGGBB")
    parser.add_argument("--save", action="store_true", help="also store the base colour in the keyboard's flash")
    parser.add_argument("--profile", type=int, default=1, help="1-3 = M1-M3, for --save (default 1)")
    args = parser.parse_args()
    try:
        base = tuple(bytes.fromhex(args.color.lstrip("#")))
    except ValueError:
        base = ()
    if len(base) != 3:
        parser.error(f"not an RRGGBB colour: {args.color}")
    key_colors = {KEYS[name]: tuple(bytes.fromhex(c)) for name, c in KEY_COLORS.items()}
    h = connect()
    if args.save:
        save_base_color(h, args.profile, base)
        idx = onboard_info(h)[0]
        if int.from_bytes(h.request(idx, 4)[:2], "big") == args.profile:
            set_effect_control(h, software=False)
            set_keys(h, base, key_colors, save=True)
        else:
            print(f"  base colour stored; it shows when you press M{args.profile}")
    else:
        set_effect_control(h, software=True)
        set_all(h, *base)
        set_keys(h, base, key_colors)
    h.dev.close()


if __name__ == "__main__":
    main()
