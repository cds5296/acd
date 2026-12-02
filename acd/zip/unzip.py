import gzip
import os
import struct
from dataclasses import dataclass, InitVar
from io import BufferedReader, BytesIO
from pathlib import Path, PureWindowsPath


@dataclass
class AcdHeader:
    f: BufferedReader

    def __post_init__(self):
        self.file_size = self.f.seek(0, 2)
        if self.file_size < 10:
            raise ValueError('Truncated ACD footer')
        self.f.seek(-8, 2)
        self.no_files, self._unknown_two = struct.unpack("II", self.f.read(8))
        self.record_offset = self.file_size - self.no_files * 528 - 8
        if self.record_offset < 2:
            raise ValueError('Invalid ACD file table extent')
        self.f.seek(0, 0)


@dataclass
class FileRecord:
    f: BufferedReader

    def __post_init__(self):
        self._read_filename()
        extent = self.f.read(8)
        if len(extent) != 8:
            raise ValueError('Truncated ACD file extent')
        self.file_length, self.file_offset = struct.unpack("<II", extent)

    def _read_filename(self):
        field = self.f.read(520)
        if len(field) != 520:
            raise ValueError('Truncated ACD filename')
        end = next((i for i in range(0, 520, 2) if field[i:i+2] == b'\0\0'), None)
        if end is None or end == 0:
            raise ValueError('Unterminated or empty ACD filename')
        self.filename = field[:end].decode('utf-16-le')
        name = self.filename.replace('\\', '/')
        parts = name.split('/')
        if (PureWindowsPath(name).drive or name.startswith('/')
                or any(p in ('', '.', '..') or ':' in p for p in parts)
                or any(ord(c) < 32 for c in name)):
            raise ValueError('Unsafe ACD filename')


@dataclass
class Unzip:
    filename: InitVar[os.PathLike]
    max_file_bytes: int = 256 * 1024 * 1024
    max_total_bytes: int = 1024 * 1024 * 1024

    def __post_init__(self, filename):
        self._filename = Path(filename)
        self._read()

    def write_files(self, directory: os.PathLike, *, overwrite: bool = True):
        root = Path(directory).resolve()
        targets = []
        for record in self.records:
            target = root.joinpath(*record.filename.replace('\\', '/').split('/')).resolve()
            if root not in target.parents:
                raise ValueError('ACD extraction target escapes output directory')
            targets.append(target)
        root.mkdir(parents=True, exist_ok=True)
        total = 0
        with open(self._filename, "rb") as f:
            for record, target in zip(self.records, targets):
                f.seek(record.file_offset)
                raw = f.read(record.file_length)
                limit = min(self.max_file_bytes, self.max_total_bytes - total)
                if limit < 0:
                    raise ValueError('ACD extraction size limit exceeded')
                if raw[:2] == b'\x1f\x8b':
                    with gzip.GzipFile(fileobj=BytesIO(raw)) as compressed:
                        raw = compressed.read(limit + 1)
                if len(raw) > limit:
                    raise ValueError('ACD extraction size limit exceeded')
                total += len(raw)
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open('wb' if overwrite else 'xb') as out_file:
                    out_file.write(raw)

    def _read_magic_number(self, f: BufferedReader):
        # Magic number is just the start of the first file in the archive
        # Even so it is a handy indicator
        magic_bytes = f.read(2)
        if magic_bytes != b"\x0d\x0a":
            raise RuntimeError("File isn't a Rockwell ACD file")
        f.seek(0, 0)

    def _read_file_header(self, f: BufferedReader):
        self.header: AcdHeader = AcdHeader(f)

    def _read_records(self, f: BufferedReader):
        f.seek(self.header.record_offset)
        self.records = []
        for _ in range(0, self.header.no_files):
            self.records.append(FileRecord(f))
        seen = set()
        for record in self.records:
            name = record.filename.replace('\\', '/')
            key = name.casefold()
            if key in seen:
                raise ValueError('Duplicate ACD extraction target')
            seen.add(key)
            if record.file_offset + record.file_length > self.header.record_offset:
                raise ValueError('ACD embedded file exceeds data region')

    def _read(self):
        with open(self._filename, "rb") as f:
            # Check the file's magic number to confirm an ACD file
            self._read_magic_number(f)
            self._read_file_header(f)
            self._read_records(f)
