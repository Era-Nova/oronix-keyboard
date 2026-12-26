#!/usr/bin/env python3
"""Offline unit tests for tools/gen-release-manifest.py (pure Python stdlib)."""

from __future__ import annotations

import datetime
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TOOLS_DIR)
SCRIPT_PATH = os.path.join(TOOLS_DIR, "gen-release-manifest.py")


def _load_module():
    spec = importlib.util.spec_from_file_location("gen_release_manifest", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GEN = _load_module()


def _make_android_manifest(
    package: str = "today.honkai.oronix.keybridge",
    version_code: str = "27",
    version_name: str = "1.0.0",
    protocol_version: str | None = "1",
    include_application: bool = True,
) -> str:
    app_block = ""
    if include_application:
        meta_block = ""
        if protocol_version is not None:
            meta_block = (
                '        <meta-data\n'
                '            android:name="today.honkai.oronix.keybridge.PROTOCOL_VERSION"\n'
                f'            android:value="{protocol_version}" />\n'
            )
        app_block = f"    <application>\n{meta_block}    </application>\n"
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<manifest xmlns:android="http://schemas.android.com/apk/res/android"\n'
        f'    package="{package}"\n'
        f'    android:versionCode="{version_code}"\n'
        f'    android:versionName="{version_name}">\n'
        f"{app_block}"
        "</manifest>\n"
    )


class TestGenReleaseManifest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory(prefix="keybridge-manifest-test-")
        self.addCleanup(self.tmpdir.cleanup)

    def _write_file(self, name: str, content: str | bytes) -> str:
        path = os.path.join(self.tmpdir.name, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if isinstance(content, bytes):
            with open(path, "wb") as fh:
                fh.write(content)
        else:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(content)
        return path

    def _run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, SCRIPT_PATH, *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=REPO_ROOT,
        )

    def test_generate_schema_v1_fields_and_real_repo_manifest(self):
        apk_bytes = b"PK\x03\x04fake-signed-keybridge-apk-payload"
        apk_path = self._write_file("oronix-keybridge-v1.0.0.apk", apk_bytes)
        out_path = os.path.join(self.tmpdir.name, "build", "release-manifest.json")

        proc = self._run_cli(
            "--manifest",
            os.path.join(REPO_ROOT, "AndroidManifest.xml"),
            "--apk",
            apk_path,
            "--tag",
            "v1.0.0",
            "--repo-url",
            "https://github.com/Era-Nova/oronix-keyboard/",
            "--output",
            out_path,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertTrue(os.path.isfile(out_path))

        with open(out_path, "r", encoding="utf-8") as fh:
            raw = fh.read()
        self.assertLessEqual(len(raw.encode("utf-8")), 32 * 1024)
        data = json.loads(raw)

        expected_sha = hashlib.sha256(apk_bytes).hexdigest()
        self.assertEqual(data["schemaVersion"], 1)
        self.assertRegex(data["generatedAt"], r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
        self.assertEqual(data["id"], "keybridge")
        self.assertEqual(data["packageName"], "today.honkai.oronix.keybridge")
        self.assertGreaterEqual(data["versionCode"], 27)
        self.assertEqual(data["versionName"], "1.0.0")
        self.assertEqual(data["sha256"], expected_sha)
        self.assertRegex(data["sha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(data["sizeBytes"], len(apk_bytes))
        self.assertEqual(
            data["apkUrl"],
            "https://github.com/Era-Nova/oronix-keyboard/releases/download/v1.0.0/oronix-keybridge-v1.0.0.apk",
        )
        self.assertEqual(
            data["releaseUrl"],
            "https://github.com/Era-Nova/oronix-keyboard/releases/tag/v1.0.0",
        )
        self.assertEqual(data["minHostVersionCode"], 24)
        self.assertEqual(data["protocolVersion"], 1)
        self.assertRegex(data["date"], r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
        self.assertEqual(data["date"], data["generatedAt"][:10])
        self.assertEqual(
            data["summary"],
            {"en": "Oronix KeyBridge v1.0.0", "zh-CN": "Oronix KeyBridge v1.0.0"},
        )

    def test_custom_min_host_summary_and_rc_tag(self):
        manifest_path = self._write_file(
            "AndroidManifest.xml",
            _make_android_manifest(version_code="28", version_name="1.0.1-rc1", protocol_version="2"),
        )
        apk_bytes = b"keybridge-rc1-bytes"
        apk_path = self._write_file("oronix-keybridge-v1.0.1-rc1.apk", apk_bytes)
        fixed_now = datetime.datetime(2026, 12, 26, 6, 58, 58, tzinfo=datetime.timezone.utc)

        data = GEN.build_release_manifest(
            manifest_path=manifest_path,
            apk_path=apk_path,
            tag="v1.0.1-rc1",
            repo_url="https://github.com/Era-Nova/oronix-keyboard",
            min_host_version_code=30,
            summary_en="KeyBridge RC1",
            summary_zh="KeyBridge 预发布 RC1",
            now=fixed_now,
        )
        self.assertEqual(data["generatedAt"], "2026-12-26T06:58:58Z")
        self.assertEqual(data["date"], "2026-12-26")
        self.assertEqual(data["versionCode"], 28)
        self.assertEqual(data["versionName"], "1.0.1-rc1")
        self.assertEqual(data["minHostVersionCode"], 30)
        self.assertEqual(data["protocolVersion"], 2)
        self.assertEqual(data["summary"], {"en": "KeyBridge RC1", "zh-CN": "KeyBridge 预发布 RC1"})

    def test_print_updates_snippet_generate_and_from_manifest(self):
        manifest_path = self._write_file(
            "AndroidManifest.xml",
            _make_android_manifest(version_code="29", version_name="1.1.0", protocol_version="1"),
        )
        apk_bytes = b"signed-apk-v1.1.0"
        apk_path = self._write_file("oronix-keybridge-v1.1.0.apk", apk_bytes)
        out_path = os.path.join(self.tmpdir.name, "release-manifest.json")

        proc1 = self._run_cli(
            "--manifest",
            manifest_path,
            "--apk",
            apk_path,
            "--tag",
            "v1.1.0",
            "--output",
            out_path,
            "--print-updates-snippet",
        )
        self.assertEqual(proc1.returncode, 0, msg=proc1.stderr)
        parsed1 = json.loads("{" + proc1.stdout + "}")
        self.assertIn("keybridge", parsed1)
        entry = parsed1["keybridge"]
        self.assertEqual(entry["id"], "keybridge")
        self.assertEqual(entry["packageName"], "today.honkai.oronix.keybridge")
        self.assertEqual(entry["versionCode"], 29)
        self.assertEqual(entry["versionName"], "1.1.0")
        self.assertEqual(entry["sha256"], hashlib.sha256(apk_bytes).hexdigest())
        self.assertEqual(entry["sizeBytes"], len(apk_bytes))
        self.assertEqual(entry["minHostVersionCode"], 24)
        self.assertEqual(entry["protocolVersion"], 1)
        self.assertNotIn("schemaVersion", entry)
        self.assertNotIn("generatedAt", entry)

        proc2 = self._run_cli("--from-manifest", out_path, "--print-updates-snippet")
        self.assertEqual(proc2.returncode, 0, msg=proc2.stderr)
        self.assertEqual(proc1.stdout, proc2.stdout)

    def test_anti_downgrade_exit_codes(self):
        manifest_28 = self._write_file(
            "manifest28.xml",
            _make_android_manifest(version_code="28", version_name="1.0.1"),
        )
        apk_path = self._write_file("oronix-keybridge-v1.0.1.apk", b"apk-28")
        new_manifest_json = os.path.join(self.tmpdir.name, "new-28.json")
        proc = self._run_cli(
            "--manifest",
            manifest_28,
            "--apk",
            apk_path,
            "--tag",
            "v1.0.1",
            "--output",
            new_manifest_json,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)

        # 1. Existing is older (27 < 28) -> safe (exit 0)
        existing_older = self._write_file("existing-27.json", json.dumps({"versionCode": 27}))
        r = self._run_cli("--from-manifest", new_manifest_json, "--check-downgrade-against", existing_older)
        self.assertEqual(r.returncode, 0, msg=r.stderr)

        # 2. Existing is same (28 == 28) -> safe (exit 0)
        existing_same = self._write_file("existing-28.json", json.dumps({"versionCode": 28}))
        r = self._run_cli("--from-manifest", new_manifest_json, "--check-downgrade-against", existing_same)
        self.assertEqual(r.returncode, 0, msg=r.stderr)

        # 3. Existing is newer (29 > 28) -> downgrade prevented (exit 10)
        existing_newer = self._write_file("existing-29.json", json.dumps({"versionCode": 29}))
        r = self._run_cli("--from-manifest", new_manifest_json, "--check-downgrade-against", existing_newer)
        self.assertEqual(r.returncode, 10, msg=r.stderr)
        self.assertIn("Downgrade prevented", r.stderr)

        # 3b. Existing newer with UTF-8 BOM -> downgrade prevented (exit 10)
        existing_bom = self._write_file("existing-bom.json", b"\xef\xbb\xbf" + b'{"versionCode": 35}')
        r = self._run_cli("--manifest", manifest_28, "--check-downgrade-against", existing_bom)
        self.assertEqual(r.returncode, 10, msg=r.stderr)

        # 3c. Combined generate + downgrade check writes output AND returns 10
        combined_out = os.path.join(self.tmpdir.name, "combined-28.json")
        r = self._run_cli(
            "--manifest",
            manifest_28,
            "--apk",
            apk_path,
            "--tag",
            "v1.0.1",
            "--output",
            combined_out,
            "--check-downgrade-against",
            existing_newer,
        )
        self.assertEqual(r.returncode, 10, msg=r.stderr)
        self.assertTrue(os.path.isfile(combined_out))

        # 4. Existing file missing -> graceful safe (exit 0)
        missing_path = os.path.join(self.tmpdir.name, "does-not-exist.json")
        r = self._run_cli("--from-manifest", new_manifest_json, "--check-downgrade-against", missing_path)
        self.assertEqual(r.returncode, 0, msg=r.stderr)

        # 5. Existing file corrupt / non-object / invalid versionCode / bool -> graceful safe (exit 0)
        for idx, payload in enumerate(
            [
                b"{not valid json",
                b"\xff\xfe\xfd",
                b"[]",
                b"{}",
                b'{"versionCode": "999"}',
                b'{"versionCode": true}',
                b'{"versionCode": 0}',
                b'{"versionCode": -5}',
            ]
        ):
            corrupt_path = self._write_file(f"corrupt-{idx}.json", payload)
            r = self._run_cli("--from-manifest", new_manifest_json, "--check-downgrade-against", corrupt_path)
            self.assertEqual(r.returncode, 0, msg=f"case {idx} stderr={r.stderr}")

    def test_invalid_inputs_rejected(self):
        good_manifest = self._write_file("good.xml", _make_android_manifest())
        good_apk = self._write_file("oronix-keybridge-v1.0.0.apk", b"valid-apk-bytes")
        out_path = os.path.join(self.tmpdir.name, "out.json")

        # Missing APK
        r = self._run_cli(
            "--manifest", good_manifest,
            "--apk", os.path.join(self.tmpdir.name, "missing.apk"),
            "--tag", "v1.0.0",
            "--output", out_path,
        )
        self.assertEqual(r.returncode, 1)

        # Empty APK (sizeBytes == 0)
        empty_apk = self._write_file("empty.apk", b"")
        r = self._run_cli(
            "--manifest", good_manifest,
            "--apk", empty_apk,
            "--tag", "v1.0.0",
            "--output", out_path,
        )
        self.assertEqual(r.returncode, 1)

        # Wrong package in AndroidManifest.xml
        wrong_pkg = self._write_file("wrong_pkg.xml", _make_android_manifest(package="com.evil.app"))
        r = self._run_cli("--manifest", wrong_pkg, "--apk", good_apk, "--tag", "v1.0.0", "--output", out_path)
        self.assertEqual(r.returncode, 1)

        # Invalid versionCode (0 / non-int)
        for bad_vc in ("0", "-1", "abc", ""):
            m = self._write_file(f"bad_vc_{bad_vc}.xml", _make_android_manifest(version_code=bad_vc))
            r = self._run_cli("--manifest", m, "--apk", good_apk, "--tag", "v1.0.0", "--output", out_path)
            self.assertEqual(r.returncode, 1, msg=f"versionCode={bad_vc!r} should fail")

        # Missing or invalid PROTOCOL_VERSION meta-data
        for idx, bad_proto in enumerate((None, "0", "-2", "v1")):
            m = self._write_file(f"bad_proto_{idx}.xml", _make_android_manifest(protocol_version=bad_proto))
            r = self._run_cli("--manifest", m, "--apk", good_apk, "--tag", "v1.0.0", "--output", out_path)
            self.assertEqual(r.returncode, 1, msg=f"protocol_version={bad_proto!r} should fail")

        # Tag mismatch against versionName
        r = self._run_cli("--manifest", good_manifest, "--apk", good_apk, "--tag", "v2.0.0", "--output", out_path)
        self.assertEqual(r.returncode, 1)

        # Tag with path traversal / forbidden chars
        for bad_tag in ("v1.0.0/../x", "v1.0.0?foo", "v1.0.0#frag", "v1.0.0 bar"):
            r = self._run_cli("--manifest", good_manifest, "--apk", good_apk, "--tag", bad_tag, "--output", out_path)
            self.assertEqual(r.returncode, 1, msg=f"tag={bad_tag!r} should fail")

        # Untrusted / non-HTTPS / userinfo / traversal repo URLs
        for bad_url in (
            "http://github.com/Era-Nova/oronix-keyboard",
            "https://github.com/evil-org/oronix-keyboard",
            "https://user:pass@github.com/Era-Nova/oronix-keyboard",
            "https://github.com/Era-Nova/../evil",
            "https://github.com/Era-Nova/oronix-keyboard?x=1",
            "https://evil.example.com/Era-Nova/oronix-keyboard",
        ):
            r = self._run_cli(
                "--manifest", good_manifest,
                "--apk", good_apk,
                "--tag", "v1.0.0",
                "--repo-url", bad_url,
                "--output", out_path,
            )
            self.assertEqual(r.returncode, 1, msg=f"repo_url={bad_url!r} should fail")

        # Negative minHostVersionCode
        r = self._run_cli(
            "--manifest", good_manifest,
            "--apk", good_apk,
            "--tag", "v1.0.0",
            "--min-host-version-code", "-1",
            "--output", out_path,
        )
        self.assertEqual(r.returncode, 1)

        # Summary empty / multiline / over 512 chars
        for bad_summary in ("   ", "line1\nline2", "x" * 513):
            r = self._run_cli(
                "--manifest", good_manifest,
                "--apk", good_apk,
                "--tag", "v1.0.0",
                "--summary-en", bad_summary,
                "--output", out_path,
            )
            self.assertEqual(r.returncode, 1, msg=f"summary_en len={len(bad_summary)} should fail")

        # Missing --tag with --apk
        r = self._run_cli("--manifest", good_manifest, "--apk", good_apk, "--output", out_path)
        self.assertEqual(r.returncode, 1)

        # Invalid --from-manifest JSON
        bad_json = self._write_file("bad-manifest.json", '{"schemaVersion": 2}')
        r = self._run_cli("--from-manifest", bad_json, "--print-updates-snippet")
        self.assertEqual(r.returncode, 1)

    def test_validate_release_manifest_rejects_oversize_and_bad_fields(self):
        manifest_path = self._write_file("AndroidManifest.xml", _make_android_manifest())
        apk_path = self._write_file("oronix-keybridge-v1.0.0.apk", b"apk-content")
        base = GEN.build_release_manifest(manifest_path, apk_path, "v1.0.0")

        # Uppercase sha256 rejected
        bad = dict(base, sha256=base["sha256"].upper())
        with self.assertRaises(ValueError):
            GEN.validate_release_manifest(bad)

        # Bool versionCode rejected
        bad = dict(base, versionCode=True)
        with self.assertRaises(ValueError):
            GEN.validate_release_manifest(bad)

        # Oversize APK (> 64 MiB) rejected
        bad = dict(base, sizeBytes=(64 * 1024 * 1024) + 1)
        with self.assertRaises(ValueError):
            GEN.validate_release_manifest(bad)

        # Wrong id rejected
        bad = dict(base, id="usbbridge")
        with self.assertRaises(ValueError):
            GEN.validate_release_manifest(bad)

        # raw.githubusercontent.com rejected for releaseUrl (allowed only for apkUrl)
        bad = dict(base, releaseUrl="https://raw.githubusercontent.com/Era-Nova/oronix-keyboard/main/README.md")
        with self.assertRaises(ValueError):
            GEN.validate_release_manifest(bad)

        # Percent-encoded path traversal rejected
        bad = dict(base, apkUrl="https://github.com/Era-Nova/oronix-keyboard/releases/download/v1.0.0/%2e%2e/a.apk")
        with self.assertRaises(ValueError):
            GEN.validate_release_manifest(bad)

        # Oversize serialized JSON (> 32 KiB) rejected
        bad = dict(base, extraPadding="a" * (33 * 1024))
        with self.assertRaises(ValueError):
            GEN.validate_release_manifest(bad)


if __name__ == "__main__":
    unittest.main()
