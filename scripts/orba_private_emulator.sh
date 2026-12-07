#!/usr/bin/env bash
set -euo pipefail
mkdir -p proof
pkg=com.orbastudios.kralgenesis
test "$(adb -e shell getprop ro.kernel.qemu | tr -d '\r')" = 1
test "$(adb -e shell getprop ro.build.version.sdk | tr -d '\r')" = "$EXPECTED_API"
test "$(adb -e shell getprop ro.product.cpu.abi | tr -d '\r')" = x86_64
adb -e install -t input/orba-private-test-debug.apk > proof/install.txt
grep -Fx Success proof/install.txt
adb -e shell am start -W -n "$pkg/com.example.gptasistan.MainActivity" > proof/launch.txt
grep -q '^Status: ok' proof/launch.txt
for i in 1 2 3 4 5; do
  adb -e shell uiautomator dump /sdcard/orba-window.xml >/dev/null && adb -e pull /sdcard/orba-window.xml proof/window.xml >/dev/null && grep -q 'package="com.orbastudios.kralgenesis"' proof/window.xml && grep -q 'OMEGA · Modeller ve Ajanlar' proof/window.xml && break
  sleep 2
done
grep -q 'package="com.orbastudios.kralgenesis"' proof/window.xml
grep -q 'OMEGA · Modeller ve Ajanlar' proof/window.xml
adb -e shell pidof "$pkg" > proof/pid.txt
test -s proof/pid.txt
adb -e exec-out screencap -p > proof/ilk-ekran.png
test -s proof/ilk-ekran.png
cp input/SOURCE_COMMIT.txt proof/
sha256sum input/orba-private-test-debug.apk > proof/APK-SHA256.txt
printf 'api=%s\npackage=%s\nfresh_install=PASS\npublic_dashboard=PASS\nphysical_device=NOT_TESTED\n' "$EXPECTED_API" "$pkg" > proof/result.txt
