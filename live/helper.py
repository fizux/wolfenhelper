#!/usr/bin/env python3
"""The live map helper: reads a running Castle Wolfenstein out of DOSBox and sends it to the server.

    python live\\helper.py --server http://192.168.1.10:8765 --token SECRET

Run it on the Windows PC where DOSBox is running; start it before or after the game.  It only
ever READS DOSBox's memory (the process is opened with read and query rights, nothing else) and
it needs no administrator rights and no packages beyond Python itself.

    --from-save CASTLE   send a saved game instead of reading DOSBox (to try the map out)
    --dump FILE          also write the first memory snapshot to FILE (for troubleshooting)
"""
import argparse
import http.client
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from live import layout               # noqa: E402

CHUNK = 1 << 20          # read DOSBox's memory a megabyte at a time while searching
RESCAN_SECONDS = 2.0     # how often to search again while the game cannot be found


class SaveFileReader:
    """Stands in for DOSBox: every poll re-reads a CASTLE save file."""

    where = 'a saved game'

    def __init__(self, path):
        self.path = path

    def read_span(self):
        try:
            with open(self.path, 'rb') as f:
                return layout.span_from_save(f.read())
        except OSError:
            return None


class WindowsReader:
    """Finds the game's data segment inside the DOSBox process and reads it.  Read-only."""

    PROCESS_QUERY_INFORMATION, PROCESS_VM_READ = 0x0400, 0x0010
    TH32CS_SNAPPROCESS = 0x2
    MEM_COMMIT, PAGE_NOACCESS, PAGE_GUARD = 0x1000, 0x01, 0x100

    def __init__(self, process_name='dosbox.exe'):
        if os.name != 'nt':
            raise RuntimeError('the DOSBox reader needs Windows; use --from-save to test')
        import ctypes
        from ctypes import wintypes
        self.ctypes = ctypes
        self.name = process_name.lower()
        self.handle, self.base, self.where, self.last_scan = None, None, '', None
        self.problem = ''        # why the game has not been found, in words
        self.candidate = None    # memory at the first marker found that was not a castle

        class ProcessEntry(ctypes.Structure):
            _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD),
                        ('th32ProcessID', wintypes.DWORD), ('th32DefaultHeapID', ctypes.c_size_t),
                        ('th32ModuleID', wintypes.DWORD), ('cntThreads', wintypes.DWORD),
                        ('th32ParentProcessID', wintypes.DWORD), ('pcPriClassBase', wintypes.LONG),
                        ('dwFlags', wintypes.DWORD), ('szExeFile', wintypes.WCHAR * 260)]

        class MemoryInfo(ctypes.Structure):
            _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p),
                        ('AllocationProtect', ctypes.c_ulong), ('RegionSize', ctypes.c_size_t),
                        ('State', ctypes.c_ulong), ('Protect', ctypes.c_ulong),
                        ('Type', ctypes.c_ulong)]

        self.ProcessEntry, self.MemoryInfo = ProcessEntry, MemoryInfo
        k = self.k = ctypes.WinDLL('kernel32', use_last_error=True)
        k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        k.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
        k.Process32FirstW.restype = wintypes.BOOL
        k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
        k.Process32NextW.restype = wintypes.BOOL
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.OpenProcess.restype = wintypes.HANDLE
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.CloseHandle.restype = wintypes.BOOL
        k.VirtualQueryEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p,
                                     ctypes.POINTER(MemoryInfo), ctypes.c_size_t]
        k.VirtualQueryEx.restype = ctypes.c_size_t
        k.ReadProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                        ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
        k.ReadProcessMemory.restype = wintypes.BOOL

    def pids(self):
        ctypes = self.ctypes
        snap = self.k.CreateToolhelp32Snapshot(self.TH32CS_SNAPPROCESS, 0)
        if not snap or snap == ctypes.c_void_p(-1).value:
            return []
        found, entry = [], self.ProcessEntry()
        entry.dwSize = ctypes.sizeof(entry)
        try:
            more = self.k.Process32FirstW(snap, ctypes.byref(entry))
            while more:
                exe = entry.szExeFile.lower()
                if exe == self.name or exe == self.name + '.exe':
                    found.append(entry.th32ProcessID)
                more = self.k.Process32NextW(snap, ctypes.byref(entry))
        finally:
            self.k.CloseHandle(snap)
        return found

    def read(self, handle, addr, size):
        """`size` bytes at `addr`, or None if they cannot all be read."""
        ctypes = self.ctypes
        buf, got = ctypes.create_string_buffer(size), ctypes.c_size_t(0)
        ok = self.k.ReadProcessMemory(handle, ctypes.c_void_p(addr), buf, size, ctypes.byref(got))
        return buf.raw if ok and got.value == size else None

    def regions(self, handle):
        """(address, size) of every readable, committed region of the process."""
        ctypes, info, addr = self.ctypes, self.MemoryInfo(), 0
        while self.k.VirtualQueryEx(handle, ctypes.c_void_p(addr), ctypes.byref(info),
                                    ctypes.sizeof(info)):
            base, size = info.BaseAddress or 0, info.RegionSize
            if (info.State == self.MEM_COMMIT and info.Protect
                    and not info.Protect & (self.PAGE_NOACCESS | self.PAGE_GUARD)):
                yield base, size
            if base + size <= addr:
                break
            addr = base + size

    def find(self, handle):
        """(data-segment address of a running game or None, how many markers were seen)."""
        overlap, markers = len(layout.MARKER) - 1, 0
        for start, size in self.regions(handle):
            offset = 0
            while offset < size:
                want = min(CHUNK + overlap, size - offset)
                chunk = self.read(handle, start + offset, want)
                if chunk:
                    for base in layout.find_bases(chunk, start + offset):
                        markers += 1
                        span = self.read(handle, base, layout.SPAN_LEN)
                        if span and layout.valid_span(span):
                            return base, markers
                        if span and self.candidate is None:
                            self.candidate = span
                offset += CHUNK
        return None, markers

    def close(self):
        if self.handle:
            self.k.CloseHandle(self.handle)
        self.handle = self.base = None

    def scan(self):
        pids = self.pids()
        self.problem = 'no %s process is running' % self.name
        for pid in pids:
            handle = self.k.OpenProcess(self.PROCESS_QUERY_INFORMATION | self.PROCESS_VM_READ,
                                        False, pid)
            if not handle:
                self.problem = ('Windows refused access to %s (process %d, error %d)'
                                % (self.name, pid, self.ctypes.get_last_error()))
                continue
            base, markers = self.find(handle)
            if base is not None:
                self.handle, self.base, self.problem = handle, base, ''
                self.where = 'DOSBox process %d, data segment at 0x%X' % (pid, base)
                return
            self.k.CloseHandle(handle)
            self.problem = (
                '%s is running (process %d) but Castle Wolfenstein is not loaded in it'
                % (self.name, pid) if not markers else
                'found the game program in %s (process %d, %d place(s)) but no castle where one '
                'was expected' % (self.name, pid, markers))

    def read_span(self):
        if self.handle is None:
            now = time.monotonic()
            if self.last_scan is not None and now - self.last_scan < RESCAN_SECONDS:
                return None
            self.last_scan = now
            self.scan()
            if self.handle is None:
                return None
        span = self.read(self.handle, self.base, layout.SPAN_LEN)
        if span is None or not layout.valid_span(span):
            self.close()              # DOSBox or the game went away: search again next time
            return None
        return span


def make_poster(server, token=None):
    """A function that sends one span to the server; it raises OSError if that fails."""
    if '://' not in server:
        server = 'http://' + server
    url = server.rstrip('/') + '/api/snapshot'
    headers = {'Content-Type': 'application/octet-stream'}
    if token:
        headers['X-Wolf-Token'] = token
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # LAN: never via a proxy

    def post(span):
        request = urllib.request.Request(url, data=span, headers=headers, method='POST')
        with opener.open(request, timeout=3) as response:
            response.read()
    return post


def run(reader, post, interval=0.25, heartbeat=5.0, dump=None, sleep=time.sleep,
        clock=time.monotonic, log=print, max_polls=None):
    """Poll `reader` and `post` each span that changed (and one every `heartbeat` seconds)."""
    status, problem, server_ok, sent, sent_at, retry_at, polls = None, '', True, None, None, None, 0

    def write_dump(data, what):
        try:
            with open(dump, 'wb') as f:
                f.write(data)
            log('wrote %s to %s' % (what, dump))
        except OSError as e:
            log('could not write %s (%s)' % (dump, e))

    while max_polls is None or polls < max_polls:
        polls += 1
        try:
            span = reader.read_span()
        except OSError:
            span = None
        if span is None or not layout.valid_span(span):
            if status != 'waiting':
                log('waiting for the game (start Castle Wolfenstein in DOSBox)...' if status is None
                    else 'lost the game; looking for it again...')
                status = 'waiting'
            why = getattr(reader, 'problem', '')
            if why and why != problem:
                log('  ' + why)
                problem = why
            candidate = getattr(reader, 'candidate', None)
            if dump and candidate:
                write_dump(candidate, 'the memory that was not a castle')
                dump = None
        else:
            if status != 'found':
                where = getattr(reader, 'where', '')
                log('found the game%s: player in room %d'
                    % (' (%s)' % where if where else '', span[layout.HEADER_DS + 0x40]))
                status, problem = 'found', ''
                if dump:
                    write_dump(span, 'the first snapshot')
                    dump = None
            now = clock()
            due = span != sent or now - sent_at >= heartbeat
            if due and (retry_at is None or now >= retry_at):
                try:
                    post(span)
                except urllib.error.HTTPError as e:
                    if server_ok:
                        log('the server refused the snapshot (%s)%s; trying again every %g s...'
                            % (e, ': check --token' if e.code == 403 else '', heartbeat))
                    server_ok, retry_at = False, now + heartbeat
                except (OSError, http.client.HTTPException, ValueError) as e:
                    if server_ok:
                        log('cannot reach the server (%s); still trying...' % e)
                    server_ok = False
                else:
                    if not server_ok:
                        log('connected again')
                    server_ok, sent, sent_at, retry_at = True, span, now, None
        sleep(interval)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--server', required=True, help='address of live/server.py, e.g. http://192.168.1.10:8765')
    ap.add_argument('--token', default=os.environ.get('WOLF_TOKEN'),
                    help="the server's WOLF_TOKEN, if it has one")
    ap.add_argument('--interval', type=float, default=0.25, help='seconds between reads (default 0.25)')
    ap.add_argument('--process', default='dosbox.exe', help='name of the DOSBox program (default dosbox.exe)')
    ap.add_argument('--dump', help='write the first memory snapshot to this file')
    ap.add_argument('--from-save', help='send this CASTLE save instead of reading DOSBox')
    a = ap.parse_args()
    try:
        reader = SaveFileReader(a.from_save) if a.from_save else WindowsReader(a.process)
    except RuntimeError as e:
        sys.exit(str(e))
    print('sending to %s every %g s; Ctrl-C to stop' % (a.server, a.interval), flush=True)
    try:
        run(reader, make_poster(a.server, a.token), interval=a.interval, dump=a.dump,
            log=lambda line: print(line, flush=True))
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
