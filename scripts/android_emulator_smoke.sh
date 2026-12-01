#!/usr/bin/env bash
# Install and inspect the CI-built candidate on a fresh emulator only.
set -euo pipefail

apk_dir=build/emulator/apk
evidence_dir=build/emulator/evidence
package=com.example.gptasistan.genesis
mkdir -p "$evidence_dir"

capture_evidence() {
  result=$?
  trap - EXIT
  timeout 10 adb -e logcat -d -v threadtime > "$evidence_dir/logcat.txt" 2>&1 || true
  timeout 10 adb -e shell dumpsys activity activities > "$evidence_dir/activities.txt" 2>&1 || true
  printf '%s\n' "$result" > "$evidence_dir/exit-code.txt"
  exit "$result"
}
trap capture_evidence EXIT

(cd "$apk_dir" && sha256sum -c APK-SHA256SUMS) | tee "$evidence_dir/apk-hash-check.txt"
cp "$apk_dir/apk-metadata.json" "$evidence_dir/apk-metadata.json"
adb devices -l > "$evidence_dir/devices.txt"
adb -e shell getprop ro.product.cpu.abi > "$evidence_dir/abi.txt"
adb -e shell getprop ro.build.version.sdk > "$evidence_dir/api-level.txt"
adb -e shell getprop ro.kernel.qemu > "$evidence_dir/is-emulator.txt"
python3 - <<'PY'
import json
import os
from pathlib import Path

root = Path('build/emulator/evidence')
metadata = json.loads((root / 'apk-metadata.json').read_text())
assert metadata['package'] == 'com.example.gptasistan.genesis', 'Unexpected APK package'
expected = os.environ.get('KRAL_EXPECTED_SOURCE_SHA', '')
assert len(expected) == 40 and all(c in '0123456789abcdef' for c in expected), 'Expected source SHA missing'
assert metadata['source_commit'] == expected, 'APK/source commit mismatch'
assert metadata['expected_source_commit'] == expected, 'Recorded source expectation mismatch'
assert metadata['exact_source_head_verified'] is True, 'APK head provenance not verified'
assert (root / 'is-emulator.txt').read_text().strip() == '1', 'Target must be an emulator'
expected_api = os.environ.get('KRAL_EMULATOR_API', '30')
assert expected_api in ('30', '36'), 'Unsupported emulator API parameter'
assert (root / 'api-level.txt').read_text().strip() == expected_api, 'Unexpected emulator API'
assert (root / 'abi.txt').read_text().strip() == 'x86_64', 'Unexpected emulator architecture'
PY

timeout 60 adb -e install -t "$apk_dir/app-debug.apk" 2>&1 | tee "$evidence_dir/install.txt"
timeout 30 adb -e shell am start -W -n "$package/com.example.gptasistan.MainActivity" | tee "$evidence_dir/launch.txt"

# Wait for rendering without granting access or dismissing the app's owner lock.
for attempt in $(seq 1 10); do
  if timeout 15 adb -e shell uiautomator dump /sdcard/genesis-window.xml > "$evidence_dir/ui-dump.txt" 2>&1; then
    adb -e pull /sdcard/genesis-window.xml "$evidence_dir/window.xml" > "$evidence_dir/ui-pull.txt" 2>&1
    if python3 - <<'PY'
from pathlib import Path
import xml.etree.ElementTree as ET

nodes = list(ET.parse(Path('build/emulator/evidence/window.xml')).getroot().iter('node'))
texts = {node.get('text', '') for node in nodes}
assert 'OMEGA · Modeller ve Ajanlar' in texts, 'Public dashboard missing'
assert 'OMEGA · 8 model · 12 ajan' in texts, 'Public catalogue count missing'
assert 'KRAL ASİSTAN — cihaz kilidiyle aç' not in texts, 'Startup credential screen unexpectedly present'
# The Android theme renders Button labels in uppercase on the emulator.
assert any(node.get('class') == 'android.widget.Button'
           and node.get('package') == 'com.example.gptasistan.genesis'
           and node.get('clickable') == 'true' and node.get('enabled') == 'true'
           and node.get('text', '').casefold() == 'sohbet ve ayarlar'
           for node in nodes), 'Private workspace button missing'
PY
    then
      break
    fi
  fi
  if [ "$attempt" = 10 ]; then
    echo 'Public dashboard did not appear' >&2
    exit 1
  fi
  sleep 1
done
adb -e shell pidof "$package" | tee "$evidence_dir/pid.txt"
test -s "$evidence_dir/pid.txt"
python3 - <<'PY'
import json
import os
from pathlib import Path

root = Path('build/emulator/evidence')
apk = json.loads((root / 'apk-metadata.json').read_text())
result = {
    'source_commit': os.environ['KRAL_EXPECTED_SOURCE_SHA'],
    'github_run_id': os.environ['GITHUB_RUN_ID'],
    'apk_sha256': apk['sha256'],
    'package': apk['package'],
    'api_level': int(os.environ.get('KRAL_EMULATOR_API', '30')),
    'abi': 'x86_64',
    'installation_passed': True,
    'launch_passed': True,
    'owner_lock_screen_visible': False,
    'public_catalog_dashboard_visible': True,
    'owner_authentication_attempted': False,
    'persistence_on_emulator_tested': False,
    'physical_phone_tested': False,
    'live_model_tested': False,
}
(root / 'emulator-result.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result))
PY
