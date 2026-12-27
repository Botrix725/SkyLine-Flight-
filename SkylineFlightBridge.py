"""Local-only ESP32 serial bridge. Uses Windows APIs, no pip packages needed."""
import argparse
import ctypes as C
from ctypes import wintypes as W
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import math
import re
import winreg
from urllib.parse import urlsplit, parse_qs
import threading
import time
import webbrowser

ROOT = Path(__file__).resolve().parent
K = C.WinDLL("kernel32", use_last_error=True)
K.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p, W.DWORD, W.DWORD, W.HANDLE]
K.CreateFileW.restype = W.HANDLE
K.CloseHandle.argtypes = [W.HANDLE]
K.CloseHandle.restype = W.BOOL
K.ReadFile.argtypes = [W.HANDLE, C.c_void_p, W.DWORD, C.POINTER(W.DWORD), C.c_void_p]
K.ReadFile.restype = W.BOOL

class DCB(C.Structure):
    _fields_ = [("length", W.DWORD), ("baud", W.DWORD), ("flags", W.DWORD),
                ("reserved", W.WORD), ("xonlim", W.WORD), ("xofflim", W.WORD),
                ("bytesize", W.BYTE), ("parity", W.BYTE), ("stopbits", W.BYTE),
                ("xon", C.c_char), ("xoff", C.c_char), ("error", C.c_char),
                ("eof", C.c_char), ("evt", C.c_char), ("reserved1", W.WORD)]

class Timeouts(C.Structure):
    _fields_ = [(n, W.DWORD) for n in ("interval", "read_multiplier", "read_constant",
                                      "write_multiplier", "write_constant")]

K.GetCommState.argtypes = [W.HANDLE, C.POINTER(DCB)]
K.GetCommState.restype = W.BOOL
K.SetCommState.argtypes = [W.HANDLE, C.POINTER(DCB)]
K.SetCommState.restype = W.BOOL
K.SetCommTimeouts.argtypes = [W.HANDLE, C.POINTER(Timeouts)]
K.SetCommTimeouts.restype = W.BOOL

def check(ok):
    if not ok:
        raise C.WinError(C.get_last_error())
    return ok

class SerialPort:
    def __init__(self, name):
        self.handle = K.CreateFileW("\\\\.\\" + name, 0xC0000000, 0, None, 3, 0, None)
        if self.handle in (None, C.c_void_p(-1).value):
            raise C.WinError(C.get_last_error())
        try:
            dcb = DCB()
            dcb.length = C.sizeof(dcb)
            check(K.GetCommState(self.handle, C.byref(dcb)))
            dcb.baud = 115200
            dcb.bytesize, dcb.parity, dcb.stopbits = 8, 0, 0
            # Binary, no flow control. DTR and RTS remain released.
            dcb.flags = 1
            check(K.SetCommState(self.handle, C.byref(dcb)))
            timeout = Timeouts(0xFFFFFFFF, 0, 70, 0, 100)
            check(K.SetCommTimeouts(self.handle, C.byref(timeout)))
        except BaseException:
            self.close()
            raise

    def read(self):
        buf = C.create_string_buffer(4096)
        count = W.DWORD()
        check(K.ReadFile(self.handle, buf, len(buf), C.byref(count), None))
        return buf.raw[:count.value]

    def close(self):
        if self.handle is not None:
            K.CloseHandle(self.handle)
            self.handle = None

lock = threading.Lock()
enabled = threading.Event()
enabled.set()
shutdown = threading.Event()
state = {"connected": False, "roll": None, "pitch": None, "seq": 0,
         "sample_at": 0.0, "message": "Detecting USB controller",
         "port": None, "selection": "AUTO", "revision": 0}

PORT_PATTERN = re.compile(r"COM[1-9][0-9]{0,4}")
USB_HINTS = ("silab", "cp210", "ch340", "ch341", "ch910", "usb", "ftdi", "vcp", "wch")

def enumerate_ports():
    """Read Windows' current serial-port map; no external packages."""
    ports = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM") as key:
            for i in range(winreg.QueryInfoKey(key)[1]):
                device, port, _ = winreg.EnumValue(key, i)
                port = str(port).upper()
                if PORT_PATTERN.fullmatch(port):
                    ports.append({"name": port, "device": device,
                                  "usb": any(h in device.lower() for h in USB_HINTS)})
    except OSError:
        pass
    unique = {p["name"]: p for p in ports}
    return sorted(unique.values(), key=lambda p: int(p["name"][3:]))

def auto_candidates(ports):
    usb = [p["name"] for p in ports if p["usb"]]
    # Avoid opening multiple unrelated legacy/Bluetooth serial devices.
    return usb or ([ports[0]["name"]] if len(ports) == 1 else [])

def update(**fields):
    with lock:
        state.update(fields)

def set_selection(selection):
    with lock:
        state.update(selection=selection, revision=state["revision"]+1,
                     connected=False, sample_at=0, roll=None, pitch=None,
                     port=None, message="Detecting controller" if selection=="AUTO" else f"Opening {selection}")

def current_config():
    with lock:
        return state["selection"], state["revision"]

def active(revision):
    return enabled.is_set() and not shutdown.is_set() and current_config()[1] == revision

def parse_sample(text):
    try:
        roll, pitch = map(float, text.split(","))
        if math.isfinite(roll) and math.isfinite(pitch) and abs(roll)<=180 and abs(pitch)<=180:
            return roll, pitch
    except (ValueError, TypeError):
        pass
    return None

def sensor_status(text):
    return (text.startswith(("STATUS:", "ERROR:", "CALIBRATING:", "READY:")) and
            any(word in text.lower() for word in ("mpu6050", "motion controller", "i2c", "roll,pitch", "keep controller still")))

def read_port(name, revision, automatic):
    device = None
    accepted = not automatic
    valid_count = 0
    try:
        update(connected=False, sample_at=0, port=name, message=f"Checking {name}")
        device = SerialPort(name)
        start = last_bytes = time.monotonic()
        buffer = b""
        if accepted:
            update(connected=True, message=f"{name} opened; waiting for sensor")
        while active(revision):
            now = time.monotonic()
            if not accepted and now-start > 3.0:
                raise TimeoutError("No Skyline Flight sensor stream detected")
            if now-last_bytes > 5.0:
                raise TimeoutError("Serial stream silent; reopening")
            chunk = device.read()
            if not chunk:
                continue
            last_bytes = time.monotonic()
            buffer += chunk
            lines = buffer.split(b"\n")
            buffer = lines.pop()
            if len(buffer)>4096:
                buffer=b""
            for line in lines:
                if not active(revision):
                    return accepted
                text=line.decode("ascii","ignore").strip()
                if sensor_status(text):
                    accepted=True
                    update(connected=True, message=text)
                    continue
                values=parse_sample(text)
                if values is None:
                    continue
                valid_count+=1
                if not accepted and valid_count<3:
                    continue
                accepted=True
                with lock:
                    if state["revision"] == revision and enabled.is_set():
                        state.update(connected=True, roll=values[0], pitch=values[1],
                                     seq=state["seq"]+1, sample_at=time.monotonic(),
                                     message=f"Live MPU6050 data on {name}")
    except (OSError, TimeoutError) as exc:
        if active(revision):
            update(connected=False, sample_at=0,
                   message=f"{name}: {exc}. Check USB or close Serial Monitor.")
    finally:
        if device:
            device.close()
        if current_config()[1]==revision:
            update(connected=False, sample_at=0)
    return accepted

def serial_worker():
    while not shutdown.is_set():
        if not enabled.wait(.25):
            continue
        selection, revision=current_config()
        ports=enumerate_ports()
        candidates=auto_candidates(ports) if selection=="AUTO" else [selection]
        if not candidates:
            update(connected=False, port=None, sample_at=0,
                   message="No COM ports found; plug in ESP32" if not ports else "Select your ESP32 COM port manually")
            shutdown.wait(.8)
            continue
        for name in candidates:
            if not active(revision):
                break
            if read_port(name,revision,selection=="AUTO"):
                break
        shutdown.wait(.8)

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *args):
        pass
    def send(self, data, mime="application/json", status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        if self.path in ("/", "/SkylineFlight.html"):
            self.send((ROOT / "SkylineFlight.html").read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/sensor":
            with lock:
                packet = dict(state)
            at = packet.pop("sample_at")
            packet["age_ms"] = int((time.monotonic()-at)*1000) if at else None
            packet["bridge"] = True
            self.send(json.dumps(packet).encode())
        elif self.path == "/ports":
            selection, _ = current_config()
            self.send(json.dumps({"ports": enumerate_ports(), "selection": selection}).encode())
        else:
            self.send(b"Not found", "text/plain", 404)
    def do_POST(self):
        origin = self.headers.get("Origin")
        allowed = f"http://127.0.0.1:{self.server.server_port}"
        if origin and origin != allowed:
            self.send(b"Forbidden", "text/plain", 403)
            return
        parsed = urlsplit(self.path)
        if parsed.path == "/port":
            selection = parse_qs(parsed.query).get("name", [""])[0].upper()
            if selection != "AUTO" and not PORT_PATTERN.fullmatch(selection):
                self.send(b'{"error":"Invalid COM port"}', status=400)
                return
            set_selection(selection)
            self.send(b'{"ok":true}')
        elif self.path == "/connect":
            enabled.set()
            self.send(b'{"ok":true}')
        elif self.path == "/disconnect":
            enabled.clear()
            set_selection(current_config()[0])
            update(message="USB bridge disconnected")
            self.send(b'{"ok":true}')
        else:
            self.send(b"Not found", "text/plain", 404)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="AUTO", help="AUTO or an explicit COM port, e.g. COM7")
    parser.add_argument("--http", type=int, default=8765)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.http), Handler)
    selection = args.port.upper()
    if selection != "AUTO" and not PORT_PATTERN.fullmatch(selection):
        parser.error("--port must be AUTO or COM followed by a positive number")
    set_selection(selection)
    worker = threading.Thread(target=serial_worker, daemon=True)
    worker.start()
    url = f"http://127.0.0.1:{args.http}/"
    print(f"Skyline Flight: {url} | {selection} at 115200 baud", flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        shutdown.set()
        enabled.clear()
        worker.join(2)
        server.server_close()

if __name__ == "__main__":
    main()
