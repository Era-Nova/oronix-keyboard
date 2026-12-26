#!/usr/bin/env python3
"""Generate and validate Oronix KeyBridge release-manifest.json (schema v1).

Pure Python 3 stdlib tool (zero external dependencies, zero Android SDK
requirements). Produces the frozen cross-repo decentralized `release-meta`
manifest contract, guards against publishing versionCode downgrades, and
formats the legacy `updates-v1.json` package snippet.

Exit codes:
  0  Success (or safe to publish when --check-downgrade-against is used)
  1  Invalid input, missing file, or schema validation failure
  10 Anti-downgrade guard triggered (existing versionCode > new versionCode)
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import tempfile
import urllib.parse
import xml.etree.ElementTree as ET

SCHEMA_VERSION = 1
COMPONENT_ID = "keybridge"
EXPECTED_PACKAGE = "today.honkai.oronix.keybridge"
PROTOCOL_VERSION_META = "today.honkai.oronix.keybridge.PROTOCOL_VERSION"
DEFAULT_MIN_HOST_VERSION_CODE = 24
DEFAULT_REPO_URL = "https://github.com/Era-Nova/oronix-keyboard"
DEFAULT_MANIFEST_PATH = "AndroidManifest.xml"
DEFAULT_OUTPUT_PATH = "build/release-manifest.json"

MAX_APK_BYTES = 64 * 1024 * 1024  # 64 MiB
MAX_MANIFEST_BYTES = 32 * 1024  # 32 KiB (UpdateManifestLogic.MAX_SINGLE_MANIFEST_BYTES)
MAX_SUMMARY_CHARS = 512
MAX_EXISTING_JSON_BYTES = 1024 * 1024  # 1 MiB safety cap for reading remote manifest

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_DOWNGRADE = 10

ANDROID_NS = "{http://schemas.android.com/apk/res/android}"
ALLOWED_OFFICIAL_URL_PREFIXES = (
    "https://github.com/era-nova/",
    "https://raw.githubusercontent.com/era-nova/",
    "https://github.com/qrzbing/",
    "https://raw.githubusercontent.com/qrzbing/",
)
ALLOWED_REPO_URL_PREFIXES = (
    "https://github.com/era-nova/",
    "https://github.com/qrzbing/",
)

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
ISO_UTC_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")


def _has_control_or_whitespace(text: str) -> bool:
    return any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in text)


def _has_control_chars(text: str) -> bool:
    return any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in text)


def _is_strict_int(value: object) -> bool:
    return type(value) is int


def validate_repo_url(repo_url: str) -> str:
    if not isinstance(repo_url, str):
        raise ValueError("repo_url must be a string")
    raw = repo_url.strip()
    if not raw:
        raise ValueError("repo_url must not be empty")
    if _has_control_or_whitespace(raw):
        raise ValueError(f"repo_url contains forbidden whitespace or control characters: {repo_url!r}")
    normalized = raw.rstrip("/")
    parsed = urllib.parse.urlsplit(normalized)
    if parsed.scheme.lower() != "https":
        raise ValueError(f"repo_url must use https:// scheme (got {repo_url!r})")
    if "@" in parsed.netloc or parsed.username is not None or parsed.password is not None:
        raise ValueError(f"repo_url must not contain userinfo (got {repo_url!r})")
    if parsed.netloc.lower() != "github.com":
        raise ValueError(f"repo_url host must be github.com (got {repo_url!r})")
    if parsed.query or parsed.fragment:
        raise ValueError(f"repo_url must not contain query or fragment (got {repo_url!r})")
    if "\\" in parsed.path:
        raise ValueError(f"repo_url must not contain backslashes (got {repo_url!r})")
    lower_path = parsed.path.lower()
    if any(tok in lower_path for tok in ("%2e", "%2f", "%5c", "%00")):
        raise ValueError(f"repo_url contains forbidden percent-encoded path sequence (got {repo_url!r})")
    segments = [seg for seg in parsed.path.split("/") if seg]
    if len(segments) != 2 or any(seg in (".", "..") for seg in segments):
        raise ValueError(f"repo_url must have exact https://github.com/<org>/<repo> path (got {repo_url!r})")
    canonical = f"https://github.com/{segments[0]}/{segments[1]}"
    if not (canonical.lower() + "/").startswith(ALLOWED_REPO_URL_PREFIXES):
        raise ValueError(
            f"repo_url must be under an allowed official org (Era-Nova or qrzbing), got {repo_url!r}"
        )
    return canonical


def validate_official_url(url: str, field_name: str, *, allow_raw_host: bool = True) -> str:
    if not isinstance(url, str) or not url:
        raise ValueError(f"{field_name} must be a non-empty string")
    if _has_control_or_whitespace(url):
        raise ValueError(f"{field_name} contains forbidden whitespace or control characters: {url!r}")
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme.lower() != "https":
        raise ValueError(f"{field_name} must use https:// scheme (got {url!r})")
    if "@" in parsed.netloc or parsed.username is not None or parsed.password is not None:
        raise ValueError(f"{field_name} must not contain userinfo (got {url!r})")
    if parsed.port is not None:
        raise ValueError(f"{field_name} must not specify an explicit port (got {url!r})")
    if "\\" in parsed.path or parsed.query or parsed.fragment:
        raise ValueError(f"{field_name} contains forbidden path/query/fragment components (got {url!r})")
    lower_path = parsed.path.lower()
    if any(tok in lower_path for tok in ("%2e", "%2f", "%5c", "%00")):
        raise ValueError(f"{field_name} contains forbidden percent-encoded path sequence (got {url!r})")
    path_segments = parsed.path.split("/")
    if any(seg in (".", "..") for seg in path_segments):
        raise ValueError(f"{field_name} must not contain path traversal segments (got {url!r})")
    prefixes = ALLOWED_OFFICIAL_URL_PREFIXES if allow_raw_host else ALLOWED_REPO_URL_PREFIXES
    if not url.lower().startswith(prefixes):
        raise ValueError(f"{field_name} is not an allowed official URL: {url!r}")
    return url


def validate_tag(tag: str, version_name: str | None = None) -> str:
    if not isinstance(tag, str) or not tag:
        raise ValueError("tag must be a non-empty string")
    if tag != tag.strip() or _has_control_or_whitespace(tag):
        raise ValueError(f"tag contains forbidden whitespace or control characters: {tag!r}")
    if any(bad in tag for bad in ("/", "\\", "..", "?", "#")):
        raise ValueError(f"tag contains forbidden URL characters: {tag!r}")
    if version_name is not None:
        tag_no_v = tag[1:] if tag.startswith("v") else tag
        tag_base = tag_no_v.split("-", 1)[0]
        if tag_no_v != version_name and tag_base != version_name:
            raise ValueError(
                f"tag {tag!r} does not match AndroidManifest.xml versionName {version_name!r}"
            )
    return tag


def validate_summary_text(label: str, text: str) -> str:
    if not isinstance(text, str):
        raise ValueError(f"summary.{label} must be a string")
    cleaned = text.strip()
    if not cleaned:
        raise ValueError(f"summary.{label} must not be empty")
    if _has_control_chars(cleaned):
        raise ValueError(f"summary.{label} must be a single-line string without control characters")
    if len(cleaned) > MAX_SUMMARY_CHARS:
        raise ValueError(f"summary.{label} exceeds {MAX_SUMMARY_CHARS} chars (got {len(cleaned)})")
    return cleaned


def validate_min_host_version_code(value: int) -> int:
    if not _is_strict_int(value) or value < 0:
        raise ValueError(f"minHostVersionCode must be an integer >= 0 (got {value!r})")
    return value


def parse_android_manifest(manifest_path: str) -> dict:
    if not manifest_path or not os.path.isfile(manifest_path):
        raise ValueError(f"AndroidManifest.xml not found: {manifest_path!r}")
    try:
        tree = ET.parse(manifest_path)
    except ET.ParseError as exc:
        raise ValueError(f"Failed to parse AndroidManifest.xml ({manifest_path}): {exc}") from exc

    root = tree.getroot()
    if root.tag.split("}", 1)[-1] != "manifest":
        raise ValueError(f"Root element must be <manifest>, got <{root.tag}>")

    package_name = root.attrib.get("package", "").strip()
    if package_name != EXPECTED_PACKAGE:
        raise ValueError(
            f"AndroidManifest.xml package must be {EXPECTED_PACKAGE!r} (got {package_name!r})"
        )

    vc_raw = root.attrib.get(ANDROID_NS + "versionCode", "")
    if not re.fullmatch(r"[0-9]+", vc_raw):
        raise ValueError(
            f"AndroidManifest.xml android:versionCode must be a positive integer (got {vc_raw!r})"
        )
    version_code = int(vc_raw, 10)
    if version_code <= 0:
        raise ValueError(f"AndroidManifest.xml android:versionCode must be > 0 (got {version_code})")

    version_name = root.attrib.get(ANDROID_NS + "versionName", "")
    if (
        not version_name
        or not version_name.strip()
        or version_name != version_name.strip()
        or _has_control_chars(version_name)
    ):
        raise ValueError(
            f"AndroidManifest.xml android:versionName must be a non-empty single-line string (got {version_name!r})"
        )

    app = root.find("application")
    if app is None:
        raise ValueError("AndroidManifest.xml missing <application> element")

    proto_matches = [
        md.attrib.get(ANDROID_NS + "value")
        for md in app.findall("meta-data")
        if md.attrib.get(ANDROID_NS + "name") == PROTOCOL_VERSION_META
    ]
    if len(proto_matches) != 1:
        raise ValueError(
            f"AndroidManifest.xml must declare exactly one <meta-data> {PROTOCOL_VERSION_META} "
            f"(found {len(proto_matches)})"
        )
    proto_raw = proto_matches[0]
    if proto_raw is None or not re.fullmatch(r"[0-9]+", proto_raw):
        raise ValueError(
            f"AndroidManifest.xml <meta-data> {PROTOCOL_VERSION_META} must be a positive integer "
            f"(got {proto_raw!r})"
        )
    protocol_version = int(proto_raw, 10)
    if protocol_version <= 0:
        raise ValueError(
            f"AndroidManifest.xml <meta-data> {PROTOCOL_VERSION_META} must be > 0 (got {protocol_version})"
        )

    return {
        "packageName": package_name,
        "versionCode": version_code,
        "versionName": version_name,
        "protocolVersion": protocol_version,
    }


def hash_and_measure_apk(apk_path: str) -> tuple[str, int, str]:
    if not apk_path or not os.path.isfile(apk_path):
        raise ValueError(f"APK file not found: {apk_path!r}")
    basename = os.path.basename(apk_path)
    if (
        not basename
        or basename in (".", "..")
        or any(bad in basename for bad in ("/", "\\", "?", "#"))
        or _has_control_or_whitespace(basename)
    ):
        raise ValueError(f"APK filename contains forbidden URL characters: {basename!r}")

    hasher = hashlib.sha256()
    total = 0
    with open(apk_path, "rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_APK_BYTES:
                raise ValueError(f"APK size exceeds maximum allowed {MAX_APK_BYTES} bytes: {apk_path}")
            hasher.update(chunk)

    if total <= 0:
        raise ValueError(f"APK file must not be empty: {apk_path}")

    return hasher.hexdigest().lower(), total, basename


def format_utc_timestamps(now: datetime.datetime | None = None) -> tuple[str, str]:
    if now is None:
        dt = datetime.datetime.now(datetime.timezone.utc)
    elif now.tzinfo is None:
        dt = now.replace(tzinfo=datetime.timezone.utc)
    else:
        dt = now.astimezone(datetime.timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ"), dt.strftime("%Y-%m-%d")


def validate_release_manifest(manifest: dict) -> str:
    if not isinstance(manifest, dict):
        raise ValueError("release manifest must be a JSON object")

    if not _is_strict_int(manifest.get("schemaVersion")) or manifest["schemaVersion"] != SCHEMA_VERSION:
        raise ValueError(f"schemaVersion must be integer {SCHEMA_VERSION} (got {manifest.get('schemaVersion')!r})")

    generated_at = manifest.get("generatedAt")
    if not isinstance(generated_at, str) or not ISO_UTC_RE.fullmatch(generated_at):
        raise ValueError(f"generatedAt must be UTC ISO-8601 YYYY-MM-DDTHH:MM:SSZ (got {generated_at!r})")
    try:
        datetime.datetime.strptime(generated_at, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError as exc:
        raise ValueError(f"generatedAt is not a valid calendar timestamp: {generated_at!r}") from exc

    if manifest.get("id") != COMPONENT_ID:
        raise ValueError(f"id must be {COMPONENT_ID!r} (got {manifest.get('id')!r})")

    if manifest.get("packageName") != EXPECTED_PACKAGE:
        raise ValueError(f"packageName must be {EXPECTED_PACKAGE!r} (got {manifest.get('packageName')!r})")

    vc = manifest.get("versionCode")
    if not _is_strict_int(vc) or vc <= 0:
        raise ValueError(f"versionCode must be a positive integer (got {vc!r})")

    ver_name = manifest.get("versionName")
    if (
        not isinstance(ver_name, str)
        or not ver_name.strip()
        or ver_name != ver_name.strip()
        or _has_control_chars(ver_name)
    ):
        raise ValueError(f"versionName must be a non-empty single-line string (got {ver_name!r})")

    sha256 = manifest.get("sha256")
    if not isinstance(sha256, str) or not SHA256_RE.fullmatch(sha256):
        raise ValueError(f"sha256 must be 64-char lowercase hex (got {sha256!r})")

    size_bytes = manifest.get("sizeBytes")
    if not _is_strict_int(size_bytes) or size_bytes <= 0 or size_bytes > MAX_APK_BYTES:
        raise ValueError(f"sizeBytes must be in 1..{MAX_APK_BYTES} (got {size_bytes!r})")

    validate_official_url(manifest.get("apkUrl", ""), "apkUrl", allow_raw_host=True)
    validate_official_url(manifest.get("releaseUrl", ""), "releaseUrl", allow_raw_host=False)

    validate_min_host_version_code(manifest.get("minHostVersionCode"))

    proto_ver = manifest.get("protocolVersion")
    if not _is_strict_int(proto_ver) or proto_ver <= 0:
        raise ValueError(f"protocolVersion must be a positive integer (got {proto_ver!r})")

    date_str = manifest.get("date")
    if not isinstance(date_str, str) or not DATE_RE.fullmatch(date_str):
        raise ValueError(f"date must be UTC YYYY-MM-DD (got {date_str!r})")
    try:
        datetime.datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError(f"date is not a valid calendar date: {date_str!r}") from exc

    summary = manifest.get("summary")
    if not isinstance(summary, dict):
        raise ValueError("summary must be an object with 'en' and 'zh-CN' strings")
    validate_summary_text("en", summary.get("en"))
    validate_summary_text("zh-CN", summary.get("zh-CN"))

    serialized = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    encoded_len = len(serialized.encode("utf-8"))
    if encoded_len > MAX_MANIFEST_BYTES:
        raise ValueError(
            f"Serialized release-manifest.json exceeds {MAX_MANIFEST_BYTES} bytes (got {encoded_len})"
        )
    return serialized


def build_release_manifest(
    manifest_path: str,
    apk_path: str,
    tag: str,
    repo_url: str = DEFAULT_REPO_URL,
    min_host_version_code: int = DEFAULT_MIN_HOST_VERSION_CODE,
    summary_en: str | None = None,
    summary_zh: str | None = None,
    now: datetime.datetime | None = None,
) -> dict:
    meta = parse_android_manifest(manifest_path)
    clean_repo_url = validate_repo_url(repo_url)
    clean_tag = validate_tag(tag, version_name=meta["versionName"])
    min_host_vc = validate_min_host_version_code(min_host_version_code)
    sha256_hex, size_bytes, apk_basename = hash_and_measure_apk(apk_path)
    generated_at, date_str = format_utc_timestamps(now)

    default_summary = f"Oronix KeyBridge {clean_tag}"
    en_text = validate_summary_text("en", default_summary if summary_en is None else summary_en)
    zh_text = validate_summary_text("zh-CN", default_summary if summary_zh is None else summary_zh)

    manifest = {
        "schemaVersion": SCHEMA_VERSION,
        "generatedAt": generated_at,
        "id": COMPONENT_ID,
        "packageName": meta["packageName"],
        "versionCode": meta["versionCode"],
        "versionName": meta["versionName"],
        "sha256": sha256_hex,
        "sizeBytes": size_bytes,
        "apkUrl": f"{clean_repo_url}/releases/download/{clean_tag}/{apk_basename}",
        "releaseUrl": f"{clean_repo_url}/releases/tag/{clean_tag}",
        "minHostVersionCode": min_host_vc,
        "protocolVersion": meta["protocolVersion"],
        "date": date_str,
        "summary": {
            "en": en_text,
            "zh-CN": zh_text,
        },
    }
    validate_release_manifest(manifest)
    return manifest


def load_release_manifest(path: str) -> dict:
    if not path or not os.path.isfile(path):
        raise ValueError(f"Manifest JSON not found: {path!r}")
    file_size = os.path.getsize(path)
    if file_size > MAX_MANIFEST_BYTES:
        raise ValueError(f"Manifest JSON exceeds {MAX_MANIFEST_BYTES} bytes ({file_size}): {path}")
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Failed to read/parse manifest JSON ({path}): {exc}") from exc
    validate_release_manifest(data)
    return data


def write_text_atomic(path: str, content: str) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".release-manifest-", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def format_updates_v1_snippet(manifest: dict) -> str:
    validate_release_manifest(manifest)
    entry = {
        "id": manifest["id"],
        "packageName": manifest["packageName"],
        "versionCode": manifest["versionCode"],
        "versionName": manifest["versionName"],
        "sha256": manifest["sha256"],
        "sizeBytes": manifest["sizeBytes"],
        "apkUrl": manifest["apkUrl"],
        "releaseUrl": manifest["releaseUrl"],
        "minHostVersionCode": manifest["minHostVersionCode"],
        "protocolVersion": manifest["protocolVersion"],
        "date": manifest["date"],
        "summary": {
            "en": manifest["summary"]["en"],
            "zh-CN": manifest["summary"]["zh-CN"],
        },
    }
    return f'"{manifest["id"]}": ' + json.dumps(entry, indent=2, ensure_ascii=False)


def read_existing_version_code(existing_path: str) -> tuple[int | None, str]:
    """Extract versionCode from an existing release-manifest.json.

    Returns (None, reason) if the file is missing, unreadable, oversized, or
    malformed so publishing proceeds cleanly.
    """
    if not existing_path or not os.path.exists(existing_path):
        return None, f"existing manifest not found ({existing_path}); treating as initial publish"
    if not os.path.isfile(existing_path):
        return None, f"existing manifest path is not a regular file ({existing_path}); ignoring"
    try:
        file_size = os.path.getsize(existing_path)
        if file_size > MAX_EXISTING_JSON_BYTES:
            return None, f"existing manifest exceeds {MAX_EXISTING_JSON_BYTES} bytes ({file_size}); ignoring"
        with open(existing_path, "r", encoding="utf-8-sig") as fh:
            data = json.load(fh)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, f"existing manifest unreadable or malformed ({exc}); ignoring"

    if not isinstance(data, dict):
        return None, "existing manifest JSON root is not an object; ignoring"

    vc = data.get("versionCode")
    if not _is_strict_int(vc) or vc <= 0:
        return None, f"existing manifest has missing/invalid versionCode ({vc!r}); ignoring"

    return vc, "ok"


def check_downgrade_against(existing_path: str, new_version_code: int) -> tuple[int, str]:
    if not _is_strict_int(new_version_code) or new_version_code <= 0:
        raise ValueError(f"new_version_code must be a positive integer (got {new_version_code!r})")

    existing_vc, reason = read_existing_version_code(existing_path)
    if existing_vc is None:
        return EXIT_OK, f"Safe to publish (new versionCode={new_version_code}): {reason}"

    if existing_vc > new_version_code:
        return (
            EXIT_DOWNGRADE,
            f"Downgrade prevented: existing release-meta versionCode={existing_vc} > new versionCode={new_version_code}",
        )

    return (
        EXIT_OK,
        f"Safe to publish: existing release-meta versionCode={existing_vc} <= new versionCode={new_version_code}",
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate Oronix KeyBridge release-manifest.json (schema v1) and check anti-downgrade."
    )
    parser.add_argument(
        "--manifest",
        default=DEFAULT_MANIFEST_PATH,
        help=f"Path to AndroidManifest.xml (default: {DEFAULT_MANIFEST_PATH})",
    )
    parser.add_argument(
        "--apk",
        default=None,
        help="Path to the signed release APK (triggers manifest generation)",
    )
    parser.add_argument(
        "--tag",
        default=None,
        help="Git release tag, e.g. v1.0.0 (required with --apk)",
    )
    parser.add_argument(
        "--repo-url",
        default=DEFAULT_REPO_URL,
        help=f"GitHub repository URL (default: {DEFAULT_REPO_URL})",
    )
    parser.add_argument(
        "--min-host-version-code",
        type=int,
        default=DEFAULT_MIN_HOST_VERSION_CODE,
        help=f"Minimum Oronix host versionCode (default: {DEFAULT_MIN_HOST_VERSION_CODE})",
    )
    parser.add_argument(
        "--summary-en",
        default=None,
        help="English summary override (default: 'Oronix KeyBridge <tag>')",
    )
    parser.add_argument(
        "--summary-zh",
        "--summary-zh-cn",
        dest="summary_zh",
        default=None,
        help="zh-CN summary override (default: 'Oronix KeyBridge <tag>')",
    )
    parser.add_argument(
        "--output",
        default=None,
        help=f"Output path for release-manifest.json (default when generating: {DEFAULT_OUTPUT_PATH})",
    )
    parser.add_argument(
        "--from-manifest",
        default=None,
        help="Use an already-generated release-manifest.json for --check-downgrade-against or --print-updates-snippet",
    )
    parser.add_argument(
        "--check-downgrade-against",
        default=None,
        help="Existing release-manifest.json to compare versionCode against (exits 10 if existing > new, 0 otherwise)",
    )
    parser.add_argument(
        "--print-updates-snippet",
        action="store_true",
        help="Print legacy updates-v1.json '\"keybridge\": {...}' snippet to stdout",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    try:
        manifest_obj: dict | None = None
        new_version_code: int | None = None

        if args.from_manifest is not None:
            if args.apk is not None or args.output is not None or args.tag is not None:
                raise ValueError("--from-manifest cannot be combined with --apk, --tag, or --output")
            if args.check_downgrade_against is None and not args.print_updates_snippet:
                raise ValueError(
                    "--from-manifest requires --check-downgrade-against and/or --print-updates-snippet"
                )
            manifest_obj = load_release_manifest(args.from_manifest)
            new_version_code = manifest_obj["versionCode"]
        elif args.apk is not None:
            if not args.tag:
                raise ValueError("--tag is required when generating a manifest with --apk")
            manifest_obj = build_release_manifest(
                manifest_path=args.manifest,
                apk_path=args.apk,
                tag=args.tag,
                repo_url=args.repo_url,
                min_host_version_code=args.min_host_version_code,
                summary_en=args.summary_en,
                summary_zh=args.summary_zh,
            )
            serialized = validate_release_manifest(manifest_obj)
            out_path = args.output if args.output is not None else DEFAULT_OUTPUT_PATH
            write_text_atomic(out_path, serialized)
            print(
                f"Generated {out_path} (id={manifest_obj['id']}, versionCode={manifest_obj['versionCode']}, "
                f"versionName={manifest_obj['versionName']}, protocolVersion={manifest_obj['protocolVersion']}, "
                f"sizeBytes={manifest_obj['sizeBytes']})",
                file=sys.stderr,
            )
            new_version_code = manifest_obj["versionCode"]
        elif args.check_downgrade_against is not None:
            if args.tag is not None or args.output is not None or args.print_updates_snippet:
                raise ValueError(
                    "Standalone --check-downgrade-against (without --apk or --from-manifest) "
                    "cannot be combined with --tag, --output, or --print-updates-snippet"
                )
            meta = parse_android_manifest(args.manifest)
            new_version_code = meta["versionCode"]
        else:
            raise ValueError(
                "Specify --apk and --tag to generate a manifest, or --from-manifest / --check-downgrade-against"
            )

        if args.print_updates_snippet:
            assert manifest_obj is not None
            print(format_updates_v1_snippet(manifest_obj))

        if args.check_downgrade_against is not None:
            assert new_version_code is not None
            rc, msg = check_downgrade_against(args.check_downgrade_against, new_version_code)
            print(msg, file=sys.stderr)
            return rc

        return EXIT_OK
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
