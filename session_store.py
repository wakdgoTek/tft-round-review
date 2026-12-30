"""One volatile recording per desktop session. Never spill new frames to disk."""
import io
import threading
import time
import zlib
from pathlib import Path
from types import SimpleNamespace


class SessionFull(OSError):
    pass


class _PackedReport:
    """An internal representation only. Never decode compressed user input."""
    def __init__(self, raw):
        self.size = len(raw)
        self.data = zlib.compress(raw, 1)

    def __len__(self):
        return len(self.data)


class SessionRoot:
    def __init__(self, directory, limit=160*1024*1024, *, legacy=True):
        self.legacy = Path(directory)
        self.include_legacy = legacy
        self.parent = self.legacy.parent
        self.limit = limit
        self.lock = threading.RLock()
        self.active = None
        self.files = {}
        self.size = 0

    def clear(self):
        with self.lock:
            self.active = None
            self.files.clear()
            self.size = 0

    def begin(self, name):
        with self.lock:
            if self.active != name:
                self.files.clear()
                self.size = 0
                self.active = name
            return Folder(self, name)

    def __truediv__(self, name):
        with self.lock:
            if name == 'unit-resume.json':
                return Entry(Folder(self, None), name)
            if self.include_legacy and self.active != name and (self.legacy / name).is_dir():
                return self.legacy / name
            return Folder(self, name)

    def iterdir(self):
        with self.lock:
            if self.active:
                yield_folder = Folder(self,self.active)
            else:
                yield_folder = None
        if yield_folder:
            yield yield_folder
        if not self.include_legacy:
            return
        try:
            yield from self.legacy.iterdir()
        except FileNotFoundError:
            pass


class Folder:
    def __init__(self, root, name):
        self.root, self.name = root, name

    def __truediv__(self, name):
        return Entry(self, name)


class Entry:
    def __init__(self, parent, name):
        self.parent, self.name = parent, name
        self.root = parent.root
        self.key = (parent.name, name)
        self.stream = None

    def __hash__(self):
        return hash((self.root, self.key))

    def __eq__(self, other):
        return isinstance(other, Entry) and self.root is other.root and self.key == other.key

    def store(self, data, exclusive=False):
        root = self.root
        with root.lock:
            if self.parent.name is not None and self.parent.name != root.active:
                raise FileNotFoundError()
            if exclusive and self.key in root.files:
                raise FileExistsError()
            old = root.files.get(self.key, (b'',0))[0]
            new = root.size + len(data) - len(old)
            ceiling = root.limit + (0 if self.name.endswith('.jpg') else 4*1024*1024)
            # Reserve is shared by the manifest, reports and board cache.
            # Only compress structured data under pressure, never frames.
            if (new > ceiling and self.name.endswith('.json') and len(data) <= 8*1024*1024
                    and root.size - len(old) < ceiling):
                data = _PackedReport(data)
                new = root.size + len(data) - len(old)
            if new > ceiling:
                raise SessionFull()
            root.files[self.key] = (data, time.time_ns())
            root.size = new

    def _get(self):
        with self.root.lock:
            if self.key not in self.root.files:
                raise FileNotFoundError()
            return self.root.files[self.key]

    def read_bytes(self):
        data = self._get()[0]
        return zlib.decompress(data.data) if isinstance(data, _PackedReport) else data

    def read_text(self, encoding='utf-8'):
        return self.read_bytes().decode(encoding)

    def exists(self):
        with self.root.lock:
            return self.key in self.root.files

    def stat(self):
        data, stamp = self._get()
        size = data.size if isinstance(data, _PackedReport) else len(data)
        return SimpleNamespace(st_ino=hash(self),st_size=size,st_mtime=stamp/1e9,st_mtime_ns=stamp)

    def touch(self, exist_ok=True):
        self.store(b'',exclusive=not exist_ok)

    def unlink(self, missing_ok=False):
        with self.root.lock:
            if missing_ok and not self.exists():
                return
            self.root.size -= len(self._get()[0])
            del self.root.files[self.key]

    def open(self, mode='rb'):
        if mode!='rb':
            raise ValueError('Read-only frame')
        return io.BytesIO(self.read_bytes())

    # PIL accepts a seekable stream. Create it only when pixels are requested.
    def _reader(self):
        if self.stream is None:
            self.stream = self.open()
        return self.stream

    def read(self,*args):
        return self._reader().read(*args)

    def seek(self,*args):
        return self._reader().seek(*args)

    def tell(self):
        return self._reader().tell()
