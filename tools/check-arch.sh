#!/usr/bin/env bash
set -euo pipefail

# Zero-dependency static architecture & hygiene gate for Oronix KeyBridge.
# Enforces (5 gates):
#   1. Package-directory consistency & zero wildcard internal imports (java/ and test/)
#   2. Pure-JVM zero-Android boundary on KeyBridgeLogic.java and test/**
#   3. Zero AndroidX, zero AlertDialog/Spinner, zero KeybindingLogic references
#   4. Manifest hygiene (exact package, versionCode >= 27, zero permissions,
#      hardened <application>, <queries> only today.honkai.oronix, PROTOCOL_VERSION=1,
#      all 3 exported components + a11y meta-data resource link)
#   5. Accessibility XML hygiene (canRetrieveWindowContent=false,
#      canRequestFilterKeyEvents=true, typeWindowStateChanged,
#      flagRequestFilterKeyEvents, settingsActivity)

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

LOGIC_FILE="java/today/honkai/oronix/input/KeyBridgeLogic.java"

FAILURES=0

pass() {
    printf '  [PASS] %s\n' "$1"
}

fail() {
    printf '  [FAIL] %s\n' "$1" >&2
    FAILURES=$((FAILURES + 1))
}

# Scan Java files after stripping // comments, /* ... */ block comments, and
# string/char literals, printing "file:line:code" for lines matching regex $1.
scan_java_files() {
    local pat="$1"
    shift
    [ "$#" -eq 0 ] && return 0
    PAT="$pat" awk '
    BEGIN { pat = ENVIRON["PAT"] }
    FNR == 1 { in_bc = 0 }
    {
        line = $0
        n = length(line)
        out = ""
        in_str = 0
        in_chr = 0
        i = 1
        while (i <= n) {
            c = substr(line, i, 1)
            c2 = (i < n) ? substr(line, i, 2) : ""
            if (in_bc) {
                if (c2 == "*/") {
                    in_bc = 0
                    i += 2
                } else {
                    i++
                }
            } else if (in_str) {
                if (c == "\\") {
                    i += 2
                } else {
                    if (c == "\"") in_str = 0
                    i++
                }
            } else if (in_chr) {
                if (c == "\\") {
                    i += 2
                } else {
                    if (c == "\047") in_chr = 0
                    i++
                }
            } else if (c2 == "//") {
                break
            } else if (c2 == "/*") {
                in_bc = 1
                i += 2
            } else if (c == "\"") {
                in_str = 1
                out = out " "
                i++
            } else if (c == "\047") {
                in_chr = 1
                out = out " "
                i++
            } else {
                out = out c
                i++
            }
        }
        if (out ~ pat) {
            printf "%s:%d:%s\n", FILENAME, FNR, out
        }
    }' "$@"
}

echo "=== Oronix KeyBridge Architecture & Hygiene Gate ==="

ALL_SRC_FILES=()
if [ -d "java" ]; then
    mapfile -t ALL_SRC_FILES < <(find java -name '*.java' | sort)
fi
ALL_TEST_FILES=()
if [ -d "test" ]; then
    mapfile -t ALL_TEST_FILES < <(find test -name '*.java' | sort)
fi
ALL_JAVA_FILES=("${ALL_SRC_FILES[@]}" "${ALL_TEST_FILES[@]}")

# ---------------------------------------------------------------------------
# 1. Package-directory consistency & zero wildcard internal imports
# ---------------------------------------------------------------------------
c1_err=0
if [ "${#ALL_SRC_FILES[@]}" -eq 0 ]; then
    fail "No Java source files found under java/"
    c1_err=1
else
    matches="$(awk '
        FNR == 1 {
            if (NR > 1 && !found) {
                printf "%s: missing package declaration\n", prev_file
            }
            prev_file = FILENAME
            found = 0
        }
        found { next }
        /^[[:space:]]*package[[:space:]]+[a-zA-Z0-9_.]+[[:space:]]*;/ {
            sub(/^[[:space:]]*package[[:space:]]+/, "")
            sub(/[[:space:]]*;.*$/, "")
            pkg = $0
            found = 1
            dir = FILENAME
            sub(/\/[^\/]+$/, "", dir)
            sub(/^(java|test)\//, "", dir)
            gsub(/\//, ".", dir)
            if (pkg != dir) {
                printf "%s: package '\''%s'\'' does not match directory '\''%s'\''\n", FILENAME, pkg, dir
            }
        }
        END {
            if (NR > 0 && !found) {
                printf "%s: missing package declaration\n", prev_file
            }
        }' "${ALL_JAVA_FILES[@]}")"
    if [ -n "$matches" ]; then
        while IFS= read -r m; do
            fail "$m"
        done <<< "$matches"
        c1_err=1
    fi

    matches="$(scan_java_files '(^|[[:space:];])import[[:space:]]+(static[[:space:]]+)?today\.honkai\.oronix(\.[A-Za-z0-9_]+)*\.\*[[:space:]]*;' "${ALL_JAVA_FILES[@]}")"
    if [ -n "$matches" ]; then
        while IFS= read -r m; do
            fail "$m (wildcard internal import forbidden)"
        done <<< "$matches"
        c1_err=1
    fi
fi
if [ "$c1_err" -eq 0 ]; then
    pass "1. Package-directory consistency & zero wildcard internal imports (${#ALL_SRC_FILES[@]} src, ${#ALL_TEST_FILES[@]} tests)"
fi

# ---------------------------------------------------------------------------
# 2. Pure-JVM zero-Android boundary on KeyBridgeLogic.java and test/**
# ---------------------------------------------------------------------------
c2_err=0
PURE_JVM_FILES=()
if [ ! -f "$LOGIC_FILE" ]; then
    fail "Missing pure-JVM logic file: $LOGIC_FILE"
    c2_err=1
else
    PURE_JVM_FILES+=("$LOGIC_FILE")
fi
if [ "${#ALL_TEST_FILES[@]}" -eq 0 ]; then
    fail "No Java test files found under test/"
    c2_err=1
else
    PURE_JVM_FILES+=("${ALL_TEST_FILES[@]}")
fi
if [ "${#PURE_JVM_FILES[@]}" -gt 0 ]; then
    matches="$(scan_java_files '(^|[^A-Za-z0-9_$.])android\.' "${PURE_JVM_FILES[@]}")"
    if [ -n "$matches" ]; then
        while IFS= read -r m; do
            fail "Pure-JVM zero-Android violation in $m"
        done <<< "$matches"
        c2_err=1
    fi
fi
if [ "$c2_err" -eq 0 ]; then
    pass "2. Pure-JVM zero-Android boundary (${#PURE_JVM_FILES[@]} files: KeyBridgeLogic + test/**)"
fi

# ---------------------------------------------------------------------------
# 3. Zero AndroidX, zero AlertDialog/Spinner, zero KeybindingLogic references
# ---------------------------------------------------------------------------
c3_err=0
if [ "${#ALL_JAVA_FILES[@]}" -gt 0 ]; then
    matches="$(scan_java_files '(^|[^A-Za-z0-9_$.])(androidx\.|(android\.app\.)?AlertDialog([^A-Za-z0-9_]|$)|(android\.widget\.)?Spinner([^A-Za-z0-9_]|$)|KeybindingLogic([^A-Za-z0-9_]|$))' "${ALL_JAVA_FILES[@]}")"
    if [ -n "$matches" ]; then
        while IFS= read -r m; do
            fail "Forbidden AndroidX/legacy widget/KeybindingLogic reference in $m"
        done <<< "$matches"
        c3_err=1
    fi
fi
if [ "$c3_err" -eq 0 ]; then
    pass "3. Zero AndroidX, zero AlertDialog/Spinner, zero KeybindingLogic references"
fi

# ---------------------------------------------------------------------------
# 4. Manifest hygiene
# ---------------------------------------------------------------------------
c4_err=0
c4_out="$(python3 - <<'PY'
import sys
import xml.etree.ElementTree as ET

ANDROID_NS = "{http://schemas.android.com/apk/res/android}"
EXPECTED_PKG = "today.honkai.oronix.keybridge"
EXPECTED_HOST_PKG = "today.honkai.oronix"

FORBIDDEN_PERMS = {
    "uses-permission",
    "uses-permission-sdk-23",
    "permission",
    "permission-tree",
    "permission-group",
}
COMPONENT_TAGS = {
    "activity",
    "activity-alias",
    "service",
    "receiver",
    "provider",
}
EXPECTED_COMPONENTS = {
    ("activity", EXPECTED_PKG + ".KeyBridgeSetupActivity"),
    ("service", EXPECTED_PKG + ".KeyBridgeAccessibilityService"),
    ("service", EXPECTED_PKG + ".KeyBridgeIpcService"),
}

errs = []

def resolve_name(pkg, name):
    if not name:
        return ""
    if name.startswith("."):
        return pkg + name
    if "." not in name:
        return pkg + "." + name
    return name

try:
    root = ET.parse("AndroidManifest.xml").getroot()
    if root.tag.split("}", 1)[-1] != "manifest":
        errs.append("AndroidManifest.xml root element must be <manifest>")
    pkg = root.attrib.get("package", "")
    if pkg != EXPECTED_PKG:
        errs.append(f'AndroidManifest.xml package must be "{EXPECTED_PKG}" (got {pkg!r})')

    vc_raw = root.attrib.get(ANDROID_NS + "versionCode", "")
    try:
        vc = int(vc_raw, 10)
    except ValueError:
        vc = -1
    if vc < 27:
        errs.append(f"AndroidManifest.xml android:versionCode must be integer >= 27 (got {vc_raw!r})")

    uses_sdk = root.find("uses-sdk")
    if uses_sdk is None:
        errs.append("AndroidManifest.xml missing <uses-sdk>")
    else:
        min_sdk = uses_sdk.attrib.get(ANDROID_NS + "minSdkVersion")
        target_sdk = uses_sdk.attrib.get(ANDROID_NS + "targetSdkVersion")
        if min_sdk != "29":
            errs.append(f'AndroidManifest.xml minSdkVersion must be "29" (got {min_sdk!r})')
        if target_sdk != "35":
            errs.append(f'AndroidManifest.xml targetSdkVersion must be "35" (got {target_sdk!r})')

    for elem in root.iter():
        local = elem.tag.split("}", 1)[-1]
        if local in FORBIDDEN_PERMS:
            errs.append(f"AndroidManifest.xml must declare ZERO <{local}> elements")

    queries_nodes = root.findall("queries")
    if len(queries_nodes) != 1:
        errs.append(f"AndroidManifest.xml must have exactly 1 <queries> element (found {len(queries_nodes)})")
    else:
        q_children = list(queries_nodes[0])
        q_pkgs = []
        for ch in q_children:
            ch_tag = ch.tag.split("}", 1)[-1]
            if ch_tag != "package":
                errs.append(f"AndroidManifest.xml <queries> must only contain <package>, found <{ch_tag}>")
            else:
                q_pkgs.append(ch.attrib.get(ANDROID_NS + "name"))
        if q_pkgs != [EXPECTED_HOST_PKG]:
            errs.append(f'AndroidManifest.xml <queries> must only query "{EXPECTED_HOST_PKG}" (got {q_pkgs!r})')

    app = root.find("application")
    if app is None:
        errs.append("AndroidManifest.xml missing <application>")
    else:
        required_app_attrs = {
            "allowBackup": "false",
            "fullBackupContent": "false",
            "extractNativeLibs": "false",
            "usesCleartextTraffic": "false",
        }
        for attr, expected in required_app_attrs.items():
            actual = app.attrib.get(ANDROID_NS + attr)
            if actual != expected:
                errs.append(f'AndroidManifest.xml <application> must set android:{attr}="{expected}" (got {actual!r})')

        meta = {}
        for md in app.findall("meta-data"):
            name = md.attrib.get(ANDROID_NS + "name")
            val = md.attrib.get(ANDROID_NS + "value")
            if name:
                meta[name] = val

        proto_key = EXPECTED_PKG + ".PROTOCOL_VERSION"
        if meta.get(proto_key) != "1":
            errs.append(f'AndroidManifest.xml <meta-data> {proto_key} must be "1" (got {meta.get(proto_key)!r})')

        if ANDROID_NS + "name" in app.attrib:
            errs.append(f"AndroidManifest.xml <application> must not declare unexpected android:name ({app.attrib.get(ANDROID_NS + 'name')!r})")

        found_components = set()
        for ch in list(app):
            tag = ch.tag.split("}", 1)[-1]
            if tag not in COMPONENT_TAGS:
                continue
            fqcn = resolve_name(pkg, ch.attrib.get(ANDROID_NS + "name", ""))
            comp_key = (tag, fqcn)
            if comp_key in found_components:
                errs.append(f"AndroidManifest.xml declares duplicate component: {comp_key}")
            found_components.add(comp_key)
            exported = ch.attrib.get(ANDROID_NS + "exported")
            if exported != "true":
                errs.append(f'{fqcn} must set android:exported="true" (got {exported!r})')
            if comp_key == ("service", EXPECTED_PKG + ".KeyBridgeAccessibilityService"):
                perm = ch.attrib.get(ANDROID_NS + "permission")
                if perm != "android.permission.BIND_ACCESSIBILITY_SERVICE":
                    errs.append(
                        f"KeyBridgeAccessibilityService must require BIND_ACCESSIBILITY_SERVICE (got {perm!r})"
                    )
                a11y_res = None
                for smd in ch.findall("meta-data"):
                    if smd.attrib.get(ANDROID_NS + "name") == "android.accessibilityservice":
                        a11y_res = smd.attrib.get(ANDROID_NS + "resource")
                if a11y_res != "@xml/key_bridge_accessibility":
                    errs.append(
                        f'KeyBridgeAccessibilityService meta-data android.accessibilityservice must reference "@xml/key_bridge_accessibility" (got {a11y_res!r})'
                    )

        missing = sorted(EXPECTED_COMPONENTS - found_components)
        extra = sorted(found_components - EXPECTED_COMPONENTS)
        if missing:
            errs.append(f"AndroidManifest.xml missing expected components: {missing}")
        if extra:
            errs.append(f"AndroidManifest.xml declares unexpected components: {extra}")
except Exception as e:
    errs.append(f"Failed to parse AndroidManifest.xml: {e}")

for err in errs:
    print(err)
sys.exit(1 if errs else 0)
PY
)" || c4_err=1
if [ -n "$c4_out" ]; then
    while IFS= read -r m; do
        fail "$m"
    done <<< "$c4_out"
fi
if [ "$c4_err" -eq 0 ]; then
    pass "4. Manifest hygiene (versionCode>=27, 0 permissions, hardened <application>, <queries>=today.honkai.oronix, PROTOCOL_VERSION=1, 3 components)"
fi

# ---------------------------------------------------------------------------
# 5. Accessibility XML hygiene
# ---------------------------------------------------------------------------
c5_err=0
c5_out="$(python3 - <<'PY'
import sys
import xml.etree.ElementTree as ET

ANDROID_NS = "{http://schemas.android.com/apk/res/android}"
A11Y_XML = "res/xml/key_bridge_accessibility.xml"
EXPECTED_ATTRS = {
    "canRetrieveWindowContent": "false",
    "canRequestFilterKeyEvents": "true",
    "accessibilityEventTypes": "typeWindowStateChanged",
    "accessibilityFlags": "flagRequestFilterKeyEvents",
    "settingsActivity": "today.honkai.oronix.keybridge.KeyBridgeSetupActivity",
}

errs = []
try:
    root = ET.parse(A11Y_XML).getroot()
    if root.tag.split("}", 1)[-1] != "accessibility-service":
        errs.append(f"{A11Y_XML} root element must be <accessibility-service>")
    for attr, expected in EXPECTED_ATTRS.items():
        actual = root.attrib.get(ANDROID_NS + attr)
        if actual != expected:
            errs.append(f'{A11Y_XML} must set android:{attr}="{expected}" (got {actual!r})')
except Exception as e:
    errs.append(f"Failed to parse {A11Y_XML}: {e}")

for err in errs:
    print(err)
sys.exit(1 if errs else 0)
PY
)" || c5_err=1
if [ -n "$c5_out" ]; then
    while IFS= read -r m; do
        fail "$m"
    done <<< "$c5_out"
fi
if [ "$c5_err" -eq 0 ]; then
    pass "5. Accessibility XML hygiene (canRetrieveWindowContent=false, canRequestFilterKeyEvents=true, typeWindowStateChanged, flagRequestFilterKeyEvents, settingsActivity)"
fi

if [ "$FAILURES" -gt 0 ]; then
    printf '=== Architecture gate FAILED (%d violation(s)) ===\n' "$FAILURES" >&2
    exit 1
fi
echo "=== Architecture gate PASSED ==="
