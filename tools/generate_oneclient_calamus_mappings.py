#!/usr/bin/env python3
"""Generate and verify the small, authoritative OneClient/Calamus mapping set.

The deployed intermediary jar is the source of truth.  This tool intentionally
does not consult Forge/MCP/Yarn names: it reads class, field and method tables
directly from class files and emits a reproducible manifest.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
import time
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class Spec:
    kind: str
    owner: str
    name: str
    descriptor: str
    capability: str
    required: bool


CRITICAL = [
    Spec("field", "net/minecraft/client/Minecraft", "f_28396371", "Lnet/minecraft/unmapped/C_57778754;", "player", True),
    Spec("field", "net/minecraft/client/Minecraft", "f_70816363", "Lnet/minecraft/unmapped/C_85740840;", "current_screen", True),
    Spec("field", "net/minecraft/client/Minecraft", "f_58088711", "Lnet/minecraft/unmapped/C_76792751;", "game_settings", True),
    Spec("field", "net/minecraft/client/Minecraft", "f_50256989", "Lnet/minecraft/unmapped/C_49760106;", "mouse_helper", True),
    Spec("method", "net/minecraft/client/Minecraft", "m_67975642", "()V", "tick", True),
    Spec("method", "net/minecraft/unmapped/C_03140863", "m_08357947", "(FJ)V", "render", True),
    Spec("method", "net/minecraft/unmapped/C_49760106", "m_33715851", "()V", "mouse", True),
    Spec("method", "net/minecraft/unmapped/C_85740840", "m_30778170", "(Lnet/minecraft/unmapped/C_85125467;)V", "gui_input", True),
    Spec("method", "net/minecraft/unmapped/C_67645866", "m_41805697", "()V", "controls_init", True),
    Spec("method", "net/minecraft/unmapped/C_23708450", "m_57566831", "(IZ)V", "key_set_state", True),
    Spec("method", "net/minecraft/unmapped/C_23708450", "m_70603120", "()Z", "key_is_down", True),
    Spec("method", "net/minecraft/unmapped/C_23708450", "m_31350030", "()I", "key_code", True),
    Spec("method", "net/minecraft/unmapped/C_23708450", "m_37810647", "()Z", "key_pressed", True),
    Spec("method", "net/minecraft/unmapped/C_23708450", "m_48437315", "(I)V", "key_tick", True),
]


class Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def read(self, n: int) -> bytes:
        out = self.data[self.pos:self.pos + n]
        if len(out) != n:
            raise ValueError("truncated class file")
        self.pos += n
        return out

    def u1(self) -> int:
        return self.read(1)[0]

    def u2(self) -> int:
        return struct.unpack(">H", self.read(2))[0]

    def u4(self) -> int:
        return struct.unpack(">I", self.read(4))[0]

    def skip_attributes(self) -> None:
        for _ in range(self.u2()):
            self.u2()
            length = self.u4()
            self.read(length)


def class_members(data: bytes) -> tuple[str, set[tuple[str, str]], set[tuple[str, str]]]:
    r = Reader(data)
    if r.u4() != 0xCAFEBABE:
        raise ValueError("not a class file")
    r.u2(); r.u2()
    cp: list[object | None] = [None]
    cp_count = r.u2()
    i = 1
    while i < cp_count:
        tag = r.u1()
        if tag == 1:
            cp.append(r.read(r.u2()).decode("utf-8", "replace"))
        elif tag in (3, 4):
            r.read(4); cp.append(None)
        elif tag in (5, 6):
            r.read(8); cp.extend((None, None)); i += 1
        elif tag in (7, 8, 16, 19, 20):
            cp.append(r.u2())
        elif tag in (9, 10, 11, 12, 17, 18):
            r.read(4); cp.append(None)
        elif tag == 15:
            r.read(3); cp.append(None)
        else:
            raise ValueError(f"unknown constant-pool tag {tag}")
        i += 1

    def utf(index: int) -> str:
        value = cp[index]
        if not isinstance(value, str):
            raise ValueError("invalid UTF-8 constant-pool reference")
        return value

    r.u2(); this_class = r.u2(); r.u2()
    class_name = utf(cp[this_class]) if isinstance(cp[this_class], int) else ""
    for _ in range(r.u2()):
        r.u2()
    fields: set[tuple[str, str]] = set()
    for _ in range(r.u2()):
        r.u2(); name = utf(r.u2()); desc = utf(r.u2()); fields.add((name, desc)); r.skip_attributes()
    methods: set[tuple[str, str]] = set()
    for _ in range(r.u2()):
        r.u2(); name = utf(r.u2()); desc = utf(r.u2()); methods.add((name, desc)); r.skip_attributes()
    return class_name, fields, methods


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def generate(jar: Path) -> tuple[dict, int]:
    classes: dict[str, tuple[set[tuple[str, str]], set[tuple[str, str]]]] = {}
    with zipfile.ZipFile(jar) as archive:
        for name in archive.namelist():
            if not name.startswith("net/minecraft/") or not name.endswith(".class"):
                continue
            cname, fields, methods = class_members(archive.read(name))
            classes[cname] = (fields, methods)

    rows = []
    missing_required = 0
    for spec in CRITICAL:
        fields, methods = classes.get(spec.owner, (set(), set()))
        present = (spec.name, spec.descriptor) in (fields if spec.kind == "field" else methods)
        if spec.required and not present:
            missing_required += 1
        rows.append({**asdict(spec), "verification": "present" if present else "missing"})

    manifest = {
        "runtime": "OneClient 1.8.9",
        "namespace": "Calamus intermediary",
        "jar": str(jar),
        "jar_sha256": sha256(jar),
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "class_count": len(classes),
        "required_mappings": sum(1 for row in rows if row["required"]),
        "missing_required_mappings": missing_required,
        "mappings": rows,
    }
    return manifest, missing_required


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--jar", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not args.jar.is_file():
        print(f"ERROR: runtime jar not found: {args.jar}", file=sys.stderr)
        return 2
    manifest, missing = generate(args.jar)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    tsv = args.out.with_suffix(".tsv")
    with tsv.open("w", encoding="utf-8", newline="") as stream:
        stream.write("kind\towner\tname\tdescriptor\tcapability\trequired\tverification\n")
        for row in manifest["mappings"]:
            stream.write("\t".join(str(row[key]) for key in ("kind", "owner", "name", "descriptor", "capability", "required", "verification")) + "\n")
    print(f"runtime: {manifest['runtime']}")
    print(f"namespace: {manifest['namespace']}")
    print(f"required mappings: {manifest['required_mappings']}")
    print(f"missing required mappings: {missing}")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
