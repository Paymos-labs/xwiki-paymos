#!/usr/bin/env python3
"""Deterministic XWiki XAR packager and verifier for io.paymos:xwiki-macro-paymos.

Builds a reproducible `.xar` (ZIP archive) from `src/main/resources/` with:
- Strict `package.xml` and `xwikidoc` XML validation
- Bidirectional consistency check between `package.xml` `<files>` and `src/main/resources/**/*.xml`
- Fixed ZIP timestamps, POSIX paths, canonical entry ordering, and zero stray files
"""

from __future__ import annotations

import argparse
import hashlib
import pathlib
import sys
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass

FIXED_ZIP_DATE_TIME = (2026, 12, 13, 0, 0, 0)
ZIP_FILE_MODE = 0o100644 << 16


@dataclass(frozen=True)
class PackageInfo:
    name: str
    description: str
    licence: str
    author: str
    version: str
    backup_pack: str
    extension_id: str
    files: tuple[tuple[str, str], ...]


def reference_to_relpath(doc_ref: str, language: str = "") -> str:
    """Convert an XWiki dot-separated document reference to a POSIX XAR path."""
    parts = [part.strip() for part in doc_ref.split(".") if part.strip()]
    if len(parts) < 2:
        raise ValueError(f"Invalid XWiki document reference in package.xml: {doc_ref!r}")
    stem = "/".join(parts)
    if language:
        return f"{stem}.{language}.xml"
    return f"{stem}.xml"


def parse_package_xml(package_xml_path: pathlib.Path) -> PackageInfo:
    """Parse and validate `src/main/resources/package.xml`."""
    if not package_xml_path.is_file():
        raise FileNotFoundError(f"Missing package.xml at {package_xml_path}")

    tree = ET.parse(package_xml_path)
    root = tree.getroot()
    if root.tag != "package":
        raise ValueError(f"Expected <package> root in {package_xml_path}, found <{root.tag}>")

    infos = root.find("infos")
    if infos is None:
        raise ValueError("Missing <infos> element in package.xml")

    def require_text(tag: str) -> str:
        el = infos.find(tag)
        if el is None or el.text is None or not el.text.strip():
            raise ValueError(f"Missing or empty <infos><{tag}> in package.xml")
        return el.text.strip()

    files_el = root.find("files")
    if files_el is None:
        raise ValueError("Missing <files> element in package.xml")

    entries: list[tuple[str, str]] = []
    seen_entries: set[tuple[str, str]] = set()
    for file_el in files_el.findall("file"):
        doc_ref = (file_el.text or "").strip()
        language = (file_el.attrib.get("language") or "").strip()
        if not doc_ref:
            raise ValueError("Empty <file> entry in package.xml")
        key = (doc_ref, language)
        if key in seen_entries:
            raise ValueError(f"Duplicate <file> entry in package.xml: {key}")
        seen_entries.add(key)
        entries.append(key)

    if not entries:
        raise ValueError("package.xml declares zero <file> entries")

    return PackageInfo(
        name=require_text("name"),
        description=require_text("description"),
        licence=require_text("licence"),
        author=require_text("author"),
        version=require_text("version"),
        backup_pack=require_text("backupPack"),
        extension_id=require_text("extensionId"),
        files=tuple(entries),
    )


def validate_xwikidoc(xml_path: pathlib.Path, expected_ref: str, expected_lang: str) -> None:
    """Validate XML well-formedness and XWiki document reference metadata."""
    tree = ET.parse(xml_path)
    root = tree.getroot()
    if root.tag != "xwikidoc":
        raise ValueError(f"Expected <xwikidoc> root in {xml_path}, found <{root.tag}>")

    version = root.attrib.get("version", "")
    if version != "1.5":
        raise ValueError(f"Expected xwikidoc version='1.5' in {xml_path}, got {version!r}")

    reference = (root.attrib.get("reference") or "").strip()
    if reference != expected_ref:
        raise ValueError(
            f"Reference mismatch in {xml_path}: attribute={reference!r}, package.xml={expected_ref!r}"
        )

    web = (root.findtext("web") or "").strip()
    name = (root.findtext("name") or "").strip()
    combined = f"{web}.{name}"
    if combined != expected_ref:
        raise ValueError(
            f"<web>.<name> mismatch in {xml_path}: {combined!r} != {expected_ref!r}"
        )

    doc_lang = (root.findtext("language") or "").strip()
    if doc_lang != expected_lang:
        raise ValueError(
            f"<language> mismatch in {xml_path}: {doc_lang!r} != {expected_lang!r}"
        )


def collect_xar_entries(xar_dir: pathlib.Path) -> tuple[PackageInfo, list[tuple[str, pathlib.Path]]]:
    """Validate the XAR source directory and return canonical archive entries."""
    package_xml = xar_dir / "package.xml"
    info = parse_package_xml(package_xml)

    declared_paths: dict[str, tuple[str, str]] = {}
    for doc_ref, language in info.files:
        relpath = reference_to_relpath(doc_ref, language)
        declared_paths[relpath] = (doc_ref, language)

    actual_xml_paths = {
        path.relative_to(xar_dir).as_posix()
        for path in xar_dir.rglob("*.xml")
        if path.relative_to(xar_dir).as_posix() != "package.xml"
    }

    missing = sorted(set(declared_paths) - actual_xml_paths)
    if missing:
        raise FileNotFoundError(f"Files listed in package.xml missing from {xar_dir}: {missing}")

    extra = sorted(actual_xml_paths - set(declared_paths))
    if extra:
        raise ValueError(f"Unlisted XML files present under {xar_dir}: {extra}")

    ordered_entries: list[tuple[str, pathlib.Path]] = [("package.xml", package_xml)]
    for relpath in sorted(declared_paths):
        doc_ref, language = declared_paths[relpath]
        xml_path = xar_dir / pathlib.PurePosixPath(relpath)
        validate_xwikidoc(xml_path, doc_ref, language)
        ordered_entries.append((relpath, xml_path))

    return info, ordered_entries


def normalize_lf(raw_bytes: bytes) -> bytes:
    """Normalize CRLF/CR line endings to LF for cross-OS deterministic archives."""
    return raw_bytes.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def build_xar(xar_dir: pathlib.Path, output_path: pathlib.Path) -> tuple[pathlib.Path, str, int]:
    """Build a deterministic `.xar` archive and return `(output_path, sha256_hex, size_bytes)`."""
    _info, entries = collect_xar_entries(xar_dir)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(output_path, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for arcname, file_path in entries:
            zip_info = zipfile.ZipInfo(filename=arcname, date_time=FIXED_ZIP_DATE_TIME)
            zip_info.compress_type = zipfile.ZIP_DEFLATED
            zip_info.create_system = 3  # Unix
            zip_info.external_attr = ZIP_FILE_MODE
            data = normalize_lf(file_path.read_bytes())
            zf.writestr(zip_info, data)

    verify_xar(output_path, xar_dir)
    archive_bytes = output_path.read_bytes()
    sha256_hex = hashlib.sha256(archive_bytes).hexdigest()
    return output_path, sha256_hex, len(archive_bytes)


def verify_xar(xar_archive: pathlib.Path, xar_dir: pathlib.Path) -> None:
    """Verify ZIP integrity, entry parity, and XML well-formedness inside a `.xar` archive."""
    if not xar_archive.is_file():
        raise FileNotFoundError(f"Archive not found: {xar_archive}")

    _info, expected_entries = collect_xar_entries(xar_dir)
    expected_names = [arcname for arcname, _ in expected_entries]

    with zipfile.ZipFile(xar_archive, mode="r") as zf:
        bad_file = zf.testzip()
        if bad_file is not None:
            raise ValueError(f"Corrupt ZIP entry in {xar_archive}: {bad_file}")

        actual_names = zf.namelist()
        if actual_names != expected_names:
            raise ValueError(
                f"Archive entry list mismatch: actual={actual_names}, expected={expected_names}"
            )

        for name in actual_names:
            if "\\" in name or name.startswith("/"):
                raise ValueError(f"Non-canonical archive entry path: {name!r}")
            ET.fromstring(zf.read(name))


def main(argv: list[str] | None = None) -> int:
    plugin_root = pathlib.Path(__file__).resolve().parent.parent
    default_xar_dir = plugin_root / "src" / "main" / "resources"

    parser = argparse.ArgumentParser(
        description="Build or verify the deterministic Paymos XWiki Macro XAR archive."
    )
    parser.add_argument(
        "--xar-dir",
        type=pathlib.Path,
        default=default_xar_dir,
        help="Path to XAR XML source directory (default: src/main/resources/)",
    )
    parser.add_argument(
        "--output",
        type=pathlib.Path,
        default=None,
        help="Output .xar path (default: dist/xwiki-macro-paymos-<version>.xar)",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify an existing .xar archive instead of rebuilding it",
    )
    args = parser.parse_args(argv)

    info = parse_package_xml(args.xar_dir / "package.xml")
    artifact_id = info.extension_id.split(":", 1)[-1]
    output_path = args.output or (plugin_root / "dist" / f"{artifact_id}-{info.version}.xar")

    if args.verify_only:
        verify_xar(output_path, args.xar_dir)
        data = output_path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        print(f"Verified {output_path} ({len(data)} bytes, sha256={digest})")
        return 0

    built_path, digest, size_bytes = build_xar(args.xar_dir, output_path)
    print(f"Built {built_path} ({size_bytes} bytes, sha256={digest})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
