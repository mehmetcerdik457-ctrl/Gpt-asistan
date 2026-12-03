"""Release verification must reject unsigned bundles and conflicting manifests."""
import base64
import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from scripts import android_release_artifact as release


def vi(value):
    result = bytearray()
    while value > 127:
        result.append((value & 127) | 128)
        value >>= 7
    return bytes(result + bytes([value]))


def pb(number, value):
    if isinstance(value, int):
        return vi(number << 3) + vi(value)
    if isinstance(value, str):
        value = value.encode()
    return vi((number << 3) | 2) + vi(len(value)) + value


def attr(name, value, *, android=True, compiled=None):
    result = pb(2, name) + pb(3, value)
    if android:
        result += pb(1, release.ANDROID_NS)
    if compiled is not None:
        result += pb(6, pb(7, compiled))
    return pb(4, result)


def node(name, attrs=b"", children=()):
    return pb(1, pb(3, name) + attrs + b"".join(pb(5, child) for child in children))


def manifest(*, debug=False, extra_application=False):
    attrs = (attr("package", release.PACKAGE, android=False) + attr("versionCode", "8")
             + attr("versionName", "1.0.7-genesis-candidate"))
    application = node("application", attr("debuggable", "false", compiled=pb(8, int(debug))))
    children = [node("uses-sdk", attr("minSdkVersion", "26", compiled=pb(6, 26))
                     + attr("targetSdkVersion", "36", compiled=pb(6, 36))), application]
    if extra_application:
        children.append(application)
    return node("manifest", attrs, children)


class ReleaseManifestTests(unittest.TestCase):
    def test_reads_aapt2_xml_manifest_and_uses_compiled_boolean(self):
        result = release.bundle_manifest(manifest())
        self.assertEqual(result, {"package": release.PACKAGE, "version_code": 8,
                                  "version_name": "1.0.7-genesis-candidate", "min_sdk": 26,
                                  "target_sdk": 36, "debuggable": False})
        self.assertTrue(release.bundle_manifest(manifest(debug=True))["debuggable"])

    def test_truncated_manifest_and_duplicate_elements_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "TRUNCATED"):
            release.bundle_manifest(manifest()[:-1])
        with self.assertRaisesRegex(ValueError, "ELEMENTS_INVALID"):
            release.bundle_manifest(manifest(extra_application=True))
        with self.assertRaisesRegex(ValueError, "DUPLICATE_FIELD"):
            release.bundle_manifest(manifest() + manifest())

    def test_validates_native_abis_and_dex_without_extracting_archive_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            bundle = Path(folder) / "release.aab"
            with zipfile.ZipFile(bundle, "w") as archive:
                archive.writestr("base/manifest/AndroidManifest.xml", manifest())
                archive.writestr("base/dex/classes.dex", b"fixture bytecode")
                for abi in release.ABIS:
                    archive.writestr(f"base/lib/{abi}/libfixture.so", b"fixture native lib")
            abis, dex, actual = release.archive_content(bundle, bundle=True)
            self.assertEqual(abis, release.ABIS)
            self.assertEqual(dex, {"classes.dex": hashlib.sha256(b"fixture bytecode").hexdigest()})
            self.assertFalse(actual["debuggable"])


class ReleaseBundleSignatureTests(unittest.TestCase):
    def setUp(self):
        self.cert = b"synthetic public certificate fixture"
        self.digest = hashlib.sha256(self.cert).hexdigest()
        self.pem = ("Signer #1:\nCertificate #1:\n-----BEGIN CERTIFICATE-----\n"
                    + base64.b64encode(self.cert).decode() + "\n-----END CERTIFICATE-----\n")

    def test_pinned_self_signed_certificate_warning_is_allowed(self):
        verified = subprocess.CompletedProcess([], 4, stdout="\njar verified, with signer errors.\n", stderr="")
        with patch.object(release.subprocess, "run", return_value=verified), patch.object(release, "command", return_value=self.pem):
            release.verify_bundle_signature(Path("fixture.aab"), self.digest)

    def test_unsigned_entries_and_missing_verified_marker_are_rejected(self):
        for status, output in ((16, "jar verified."), (20, "jar verified."), (0, "jar is unsigned.")):
            with self.subTest(status=status, output=output):
                result = subprocess.CompletedProcess([], status, stdout=output, stderr="")
                with patch.object(release.subprocess, "run", return_value=result), self.assertRaisesRegex(ValueError, "SIGNATURE_INVALID"):
                    release.verify_bundle_signature(Path("fixture.aab"), self.digest)

    def test_unexpected_signer_and_multiple_signers_are_rejected(self):
        verified = subprocess.CompletedProcess([], 0, stdout="jar verified.\n", stderr="")
        for certificates, expected_error in ((self.pem, "PIN_MISMATCH"),
                                              (self.pem + "Signer #2:\n", "SIGNER_AMBIGUOUS")):
            with patch.object(release.subprocess, "run", return_value=verified), patch.object(release, "command", return_value=certificates):
                with self.assertRaisesRegex(ValueError, expected_error):
                    release.verify_bundle_signature(Path("fixture.aab"), "0" * 64)


class ReleaseIdentityGateTests(unittest.TestCase):
    """Exercise the production CLI; simulate only SDK/crypto and archive I/O."""
    def setUp(self):
        import json
        import os
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        old_cwd = Path.cwd()
        os.chdir(self.root)
        self.addCleanup(os.chdir, old_cwd)
        Path("config").mkdir()
        self.sha = "a" * 40
        self.pin = "b" * 64
        Path("config/android-owner-signing.json").write_text(json.dumps({"certificate_sha256": self.pin}))
        Path("config/android-release-target.json").write_text(json.dumps({
            "schema": "kral.release-target.v1", "package": release.PACKAGE,
            "version_code": 13, "version_name": "1.0.12"
        }))
        self.apk = Path("app-release.apk")
        self.aab = Path("app-release.aab")
        self.apk.write_bytes(b"synthetic APK fixture")
        self.aab.write_bytes(b"synthetic AAB fixture")
        self.report = {
            "source_commit": self.sha, "owner_signing_verified": True,
            "release_apk_aab_verified": True, "status": "OWNER_SIGNER_PIN_VERIFIED",
            "expected_certificate_sha256": self.pin, "actual_certificate_sha256": self.pin
        }
        self.manifest = {
            "package": release.PACKAGE, "version_code": 13, "version_name": "1.0.12",
            "min_sdk": 26, "target_sdk": 36, "debuggable": False
        }
        self.signer = self.pin
        self.actual_sha = self.sha

    def run_gate(self):
        import json
        import sys
        Path("signing.json").write_text(json.dumps(self.report))
        m = self.manifest
        badging = (f"package: name='{m['package']}' versionCode='{m['version_code']}' "
                   f"versionName='{m['version_name']}'\nsdkVersion:'26'\ntargetSdkVersion:'36'\n")
        if m["debuggable"]:
            badging += "application-debuggable\n"
        def external(*args):
            if args[:2] == ("git", "rev-parse"):
                return self.actual_sha
            if args[1:3] == ("dump", "badging"):
                return badging
            if args[1] == "verify":
                return "Signer #1 certificate SHA-256 digest: " + self.signer
            raise AssertionError("unexpected external command")
        dex = {"classes.dex": "c" * 64}
        args = ["release", str(self.apk), str(self.aab), "output",
                "--expected-sha", self.sha, "--signing-report", "signing.json", "--sdk", "/fixture-sdk"]
        with patch.object(sys, "argv", args), patch.object(release, "command", side_effect=external), \
                patch.object(release, "archive_content", side_effect=[(release.ABIS, dex, None), (release.ABIS, dex, m.copy())]), \
                patch.object(release, "verify_bundle_signature"):
            release.main()

    def test_exact_reviewed_target_is_accepted(self):
        self.run_gate()
        self.assertTrue(Path("output/release-metadata.json").is_file())

    def test_wrong_version_code_rejected_even_when_apk_and_aab_agree(self):
        self.manifest["version_code"] = 12
        with self.assertRaisesRegex(ValueError, "RELEASE_VERSION_MISMATCH"):
            self.run_gate()
        self.assertFalse(Path("output/release-metadata.json").exists())

    def test_wrong_version_name_rejected_even_when_apk_and_aab_agree(self):
        self.manifest["version_name"] = "1.0.11"
        with self.assertRaisesRegex(ValueError, "RELEASE_VERSION_MISMATCH"):
            self.run_gate()
        self.assertFalse(Path("output/release-metadata.json").exists())

    def test_wrong_package_rejected(self):
        self.manifest["package"] = "com.example.gptasistan"
        with self.assertRaisesRegex(ValueError, "IDENTITY_INVALID"):
            self.run_gate()

    def test_debuggable_release_rejected(self):
        self.manifest["debuggable"] = True
        with self.assertRaisesRegex(ValueError, "IDENTITY_INVALID"):
            self.run_gate()

    def test_wrong_source_sha_rejected(self):
        self.actual_sha = "d" * 40
        with self.assertRaisesRegex(ValueError, "SOURCE_SHA_MISMATCH"):
            self.run_gate()

    def test_wrong_certificate_rejected(self):
        self.signer = "d" * 64
        with self.assertRaisesRegex(ValueError, "SIGNER_PIN_MISMATCH"):
            self.run_gate()

    def test_unverified_signature_report_rejected(self):
        self.report["owner_signing_verified"] = False
        with self.assertRaisesRegex(ValueError, "SIGNING_REPORT_INVALID"):
            self.run_gate()
