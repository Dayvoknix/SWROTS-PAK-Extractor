#!/usr/bin/env python3
"""Drag-and-drop extractor for SW:ROTS PAK archives.

Drop one or more .pak files onto the built executable. Each archive is written
to a new folder under Output beside the executable. Inline and memory-image entries
are unpacked by pakparse.py. Segmented entries are matched to records in their
sibling _segNN.pak bundles and reconstructed under their original archive paths.

Segment records are stored padded out to an alignment boundary, so msh_reader.py
and stx_reader.py are used to measure the real size of each resource and trim
the padding back off.

Each segment bundle also carries a block of baked lighting and a block of world
geometry after its records. The main PAK never refers to them, so they are kept
under _segments beside the named files rather than dropped on the floor.
"""

from __future__ import annotations

import os
import importlib.util
import re
import shutil
import struct
import sys
from collections import Counter
from pathlib import Path, PurePosixPath

from pakparse import entry_data, parse_pak


SEGMENT_SUFFIX = re.compile(r"^(.*)_seg(\d+)$", re.IGNORECASE)
WINDOWS_RESERVED = {
    'CON', 'PRN', 'AUX', 'NUL',
    *(f'COM{i}' for i in range(1, 10)),
    *(f'LPT{i}' for i in range(1, 10)),
}


def archive_for_input(path: Path) -> Path:
    """If a segment was dropped, use its matching main PAK when available."""
    match = SEGMENT_SUFFIX.match(path.stem)
    if match:
        main = path.with_name(match.group(1) + path.suffix)
        if main.is_file():
            return main
    return path


def sibling_segments(main_pak: Path) -> list[Path]:
    pattern = f"{main_pak.stem}_seg*.pak"
    return sorted(
        (p for p in main_pak.parent.glob(pattern) if p.is_file()),
        key=lambda p: p.name.casefold(),
    )


def segment_records(path: Path) -> list[dict]:
    """Read the named, aligned resource records in a companion _segNN.pak.

    A segment bundle starts with a 0x800 byte header. After that comes a list
    of records, each one starting with a 48 byte header that holds the record
    name, the offset of the next record and the size of this one. The actual
    file data follows straight after that header.
    """
    data = path.read_bytes()
    if len(data) < 0x800:
        raise ValueError('segment bundle is shorter than its 0x800-byte header')
    count = struct.unpack_from('<I', data, 0)[0]
    if count > 100000:
        raise ValueError(f"implausible segment record count: {count}")

    # The header also says where the record list should end.
    declared_end = struct.unpack_from('<I', data, 4)[0]
    offset = 0x800
    records = []
    for index in range(count):
        if offset + 0x30 > len(data):
            raise ValueError(f"segment record {index} header extends past end of file")
        name = data[offset:offset + 32].split(b'\0')[0].decode('latin1')
        next_offset = struct.unpack_from('<I', data, offset + 0x24)[0]
        record_size = struct.unpack_from('<I', data, offset + 0x28)[0]
        if next_offset <= offset + 0x30 or next_offset > len(data):
            raise ValueError(f"invalid next-record offset at {offset:#x}")
        if record_size != next_offset - offset:
            raise ValueError(f"inconsistent segment record size at {offset:#x}")
        records.append({
            'name': name,
            'offset': offset,
            'payload': data[offset + 0x30:next_offset],
        })
        offset = next_offset

    if declared_end and offset != declared_end:
        raise ValueError(f"segment record table ended at {offset:#x}, expected {declared_end:#x}")
    return records


def segment_side_blocks(path: Path) -> list[tuple[str, bytes]]:
    """Read the two extra blocks a segment bundle carries after its records.

    A bundle's header does not only describe the record list. It also says where
    that list ends and points at two further blocks: the level's baked lighting,
    then its world geometry. Neither one is a named file, so there is no name to
    put on them; they are returned as a label and their bytes.

    Together these blocks are about a fifth of a segment bundle, and the main
    PAK never mentions them, so without this they would simply not be extracted.
    """
    data = path.read_bytes()
    if len(data) < 0x20:
        return []

    records_end, geom_start, light_size, geom_size = struct.unpack_from('<4I', data, 4)

    blocks = []
    if 0 < light_size and records_end + light_size <= len(data):
        blocks.append(('lighting', data[records_end:records_end + light_size]))
    if 0 < geom_size and geom_start + geom_size <= len(data):
        blocks.append(('geometry', data[geom_start:geom_start + geom_size]))
    return blocks


_RESOURCE_READERS = None


def _resource_reader_modules():
    """Load the MSH and STX readers from source or the packaged executable."""
    global _RESOURCE_READERS
    if _RESOURCE_READERS is not None:
        return _RESOURCE_READERS

    roots = [Path(__file__).resolve().parent]
    bundle_root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
    roots.extend((bundle_root, bundle_root / 'extractor_lib'))

    modules = {}
    for name in ('msh_reader', 'stx_reader'):
        reader_path = next((root / f'{name}.py' for root in roots if (root / f'{name}.py').is_file()), None)
        if reader_path is None:
            raise FileNotFoundError(f'bundled {name}.py is unavailable')
        spec = importlib.util.spec_from_file_location(f'swrots_pak_{name}', reader_path)
        if spec is None or spec.loader is None:
            raise ImportError(f'cannot load {name} parser from {reader_path}')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        modules[name] = module

    _RESOURCE_READERS = modules
    return modules


def trim_segment_payload(payload: bytes, entry: dict) -> tuple[bytes, bool]:
    """Trim record alignment padding when the resource format declares its size."""
    try:
        readers = _resource_reader_modules()
    except Exception:
        return payload, False

    size = None
    if entry['type'] == 'stx':
        size = readers['stx_reader'].texture_size(payload)
    elif entry['type'] == 'msh':
        size = readers['msh_reader'].mesh_size(payload)

    if size is not None and 0 < size <= len(payload):
        return payload[:size], True
    return payload, False


def unique_output_dir(main_pak: Path) -> Path:
    output_root = application_directory() / 'Output'
    output_root.mkdir(parents=True, exist_ok=True)
    base = output_root / (main_pak.stem + '_extracted')
    candidate = base
    suffix = 2
    while candidate.exists():
        candidate = output_root / f'{base.name}_{suffix}'
        suffix += 1
    candidate.mkdir(parents=True)
    return candidate


def application_directory() -> Path:
    """Use the executable's folder when frozen, otherwise the source folder."""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def safe_relative_path(archive_name: str) -> Path | None:
    """Keep archive paths beneath the output folder and make them Windows-safe."""
    normalized = archive_name.replace('\\', '/')
    if not normalized or normalized.startswith('/') or re.match(r'^[A-Za-z]:', normalized):
        return None

    parts = []
    for component in PurePosixPath(normalized).parts:
        if component in ('', '.', '..'):
            if component == '..':
                return None
            continue
        clean = ''.join(
            '_' if ord(char) < 32 or char in '<>:"|?*' else char
            for char in component
        ).rstrip(' .')
        if not clean:
            clean = '_'
        if clean.split('.')[0].upper() in WINDOWS_RESERVED:
            clean = '_' + clean
        parts.append(clean)
    return Path(*parts) if parts else None


def entry_payload(data: bytes, image_block: int, entry: dict) -> bytes | None:
    """Return valid payload bytes, or None for metadata-only segmented stubs."""
    if entry['image_offset'] >= 0 and entry['image_size'] > 0:
        offset = image_block + entry['image_offset']
        size = entry['image_size']
    elif not entry['segmented'] and entry['raw_size'] > 0:
        offset = entry['data_offset']
        size = entry['raw_size']
    else:
        return None

    if offset < 0 or size < 0 or offset + size > len(data):
        raise ValueError(f"payload range is outside the PAK (offset={offset}, size={size})")
    payload = entry_data(data, image_block, entry)
    if len(payload) != size:
        raise ValueError(f"short payload read ({len(payload)} of {size} bytes)")
    return payload


def reserve_path(output_dir: Path, relative: Path, offset: int, claimed: set[str]) -> Path:
    target = output_dir / relative
    key = str(relative).casefold()
    if key not in claimed and not target.exists():
        claimed.add(key)
        return target

    suffix = f'__entry_{offset:08x}'
    candidate = target.with_name(target.stem + suffix + target.suffix)
    serial = 2
    while str(candidate.relative_to(output_dir)).casefold() in claimed or candidate.exists():
        candidate = target.with_name(target.stem + suffix + f'_{serial}' + target.suffix)
        serial += 1
    claimed.add(str(candidate.relative_to(output_dir)).casefold())
    return candidate


def extract_archive(main_pak: Path) -> tuple[bool, str, list[str]]:
    try:
        data, image_block, _image_block_size, entries = parse_pak(str(main_pak))
    except Exception as exc:
        return False, f"Could not parse {main_pak.name}: {exc}"

    output_dir = unique_output_dir(main_pak)
    claimed: set[str] = set()
    counts = Counter()
    type_counts = Counter()
    errors = []
    segmented_by_index = {}
    total_bytes = 0

    for entry in entries:
        counts['entries'] += 1
        type_counts[entry['type']] += 1
        try:
            payload = entry_payload(data, image_block, entry)
            if payload is None:
                if entry['segmented']:
                    counts['segmented_stubs'] += 1
                    segmented_by_index.setdefault(entry['segment_index'], []).append(entry)
                else:
                    counts['no_payload'] += 1
                continue

            relative = safe_relative_path(entry['name'])
            if relative is None:
                counts['unsafe_names'] += 1
                errors.append(f"Rejected unsafe archive path: {entry['name']}")
                continue

            target = reserve_path(output_dir, relative, entry['offset'], claimed)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)
            counts['extracted'] += 1
            total_bytes += len(payload)
        except Exception as exc:
            counts['errors'] += 1
            errors.append(f"{entry['name']}: {exc}")

    segments = sibling_segments(main_pak)
    counts['segment_bundles_found'] = len(segments)
    segment_paths = {}
    for path in segments:
        match = SEGMENT_SUFFIX.match(path.stem)
        if match:
            segment_paths[int(match.group(2))] = path
    side_block_bytes = 0

    raw_segments_to_preserve = []
    for segment_index, stubs in sorted(segmented_by_index.items()):
        segment_path = segment_paths.get(segment_index)
        if segment_path is None:
            counts['unresolved_segmented'] += len(stubs)
            errors.append(f"Missing sibling segment PAK for segment index {segment_index}")
            continue

        try:
            records = segment_records(segment_path)
        except Exception as exc:
            counts['unresolved_segmented'] += len(stubs)
            errors.append(f"Could not read {segment_path.name}: {exc}")
            raw_segments_to_preserve.append(segment_path)
            continue

        if len(records) != len(stubs):
            errors.append(
                f"{segment_path.name}: {len(stubs)} main-PAK references but {len(records)} segment records"
            )
        if len(records) < len(stubs):
            counts['unresolved_segmented'] += len(stubs) - len(records)

        for index, (entry, record) in enumerate(zip(stubs, records)):
            expected_stem = Path(entry['name'].replace('\\', '/')).stem.casefold()
            if expected_stem != record['name'].casefold():
                errors.append(
                    f"{segment_path.name}: record {index} is {record['name']!r}, "
                    f"expected {expected_stem!r}; matched by archive order"
                )
            payload, exact_size = trim_segment_payload(record['payload'], entry)
            if not exact_size:
                counts['segment_payloads_with_padding'] += 1
            relative = safe_relative_path(entry['name'])
            if relative is None:
                counts['unsafe_names'] += 1
                errors.append(f"Rejected unsafe segmented path: {entry['name']}")
                continue
            target = reserve_path(output_dir, relative, entry['offset'], claimed)
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
                counts['segment_files_extracted'] += 1
                total_bytes += len(payload)
            except OSError as exc:
                counts['unresolved_segmented'] += 1
                errors.append(f"{entry['name']}: {exc}")
                raw_segments_to_preserve.append(segment_path)

        if not stubs or len(records) != len(stubs):
            raw_segments_to_preserve.append(segment_path)

    copied_segments = []
    for segment_path in segments:
        for label, payload in segment_side_blocks(segment_path):
            target = output_dir / '_segments' / f'{segment_path.stem}_{label}.bin'
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
                counts['segment_side_blocks'] += 1
                side_block_bytes += len(payload)
            except OSError as exc:
                errors.append(f"Could not write {segment_path.name} {label}: {exc}")

    if raw_segments_to_preserve:
        segment_dir = output_dir / '_segments'
        segment_dir.mkdir(exist_ok=True)
        for segment in dict.fromkeys(raw_segments_to_preserve):
            try:
                shutil.copy2(segment, segment_dir / segment.name)
                copied_segments.append(segment.name)
            except OSError as exc:
                errors.append(f"Could not preserve {segment.name}: {exc}")

    # A directly dropped segment PAK has no named entry index; keep its bytes
    # intact rather than presenting it as an empty successful extraction.
    segment_match = SEGMENT_SUFFIX.match(main_pak.stem)
    if segment_match and not entries and not segments:
        segment_dir = output_dir / '_segments'
        segment_dir.mkdir(exist_ok=True)
        shutil.copy2(main_pak, segment_dir / main_pak.name)
        copied_segments.append(main_pak.name)

    summary = (
        f"{main_pak.name}: extracted {counts['extracted']} files to {output_dir}; "
        f"{counts['segment_files_extracted']} segmented files reconstructed, "
        f"{counts['unresolved_segmented']} unresolved"
    )
    details = [
        f"Entries scanned: {counts['entries']}",
        f"Payload bytes extracted: {total_bytes}",
        f"Metadata-only entries: {counts['no_payload']}",
        f"Segmented placeholders: {counts['segmented_stubs']}",
        f"Segment bundles found: {counts['segment_bundles_found']}",
        f"Segment lighting and geometry blocks: {counts['segment_side_blocks']} ({side_block_bytes:,} bytes)",
        f"Segmented files with trailing padding retained: {counts['segment_payloads_with_padding']}",
        f"Unsafe paths rejected: {counts['unsafe_names']}",
        "Entry types: " + ', '.join(f'{key}={value}' for key, value in sorted(type_counts.items())),
    ]
    if copied_segments:
        details.append('Raw segment bundles kept in _segments: ' + ', '.join(copied_segments))
    details.extend('  ' + error for error in errors)

    return True, summary, details


def main(argv: list[str] | None = None) -> int:
    paths = [Path(arg).expanduser().resolve() for arg in (sys.argv[1:] if argv is None else argv)]
    if not paths:
        print('Drop one or more .pak files onto this executable to extract them.')
        try:
            input('Press Enter to close...')
        except EOFError:
            pass
        return 0

    archives = {}
    for path in paths:
        if path.suffix.lower() != '.pak' or not path.is_file():
            print(f"Skipped (not a .pak file): {path}")
            continue
        archive = archive_for_input(path)
        archives.setdefault(os.path.normcase(str(archive)), archive)

    if not archives:
        print('No valid .pak files were provided.')
        return 1

    failures = 0
    for archive in archives.values():
        success, message, details = extract_archive(archive)
        print(message)
        for line in details:
            print('  ' + line)
        if not success:
            failures += 1

    if failures:
        print(f"\nFinished with {failures} archive(s) that could not be extracted.")
    else:
        print(f"\nFinished extracting {len(archives)} archive(s).")
    try:
        input('Press Enter to close...')
    except EOFError:
        pass
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
