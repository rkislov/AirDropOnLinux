"""Check public Apple sign-in metadata and optional local Xcode SDKs. No user login."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import urllib.request

ISSUER = "https://appleid.apple.com"
DISCOVERY = ISSUER + "/.well-known/openid-configuration"
TERMS = re.compile(rb"(?:personal|instant)[ _-]?hotspot", re.I)


def public_scopes():
    with urllib.request.urlopen(DISCOVERY, timeout=12) as response:
        metadata = json.load(response)
    scopes = metadata.get("scopes_supported")
    if metadata.get("issuer") != ISSUER or not isinstance(scopes, list) or not all(
            isinstance(s, str) for s in scopes):
        raise ValueError("Не удалось проверить источник или перечень разрешений")
    return scopes


def sdk_report(platform):
    def xcrun(option):
        return subprocess.check_output(["xcrun", "--sdk", platform, option], text=True).strip()

    root = Path(xcrun("--show-sdk-path")) / "System/Library/Frameworks"
    matches = []
    count = 0
    for path in sorted(root.rglob("*")):
        if path.suffix not in (".h", ".swiftinterface") or not path.is_file():
            continue
        if "PrivateHeaders" in path.parts or path.name.endswith((".private.swiftinterface",
                                                                 ".package.swiftinterface")):
            continue
        count += 1
        data = path.read_bytes()
        if TERMS.search(data):
            for number, line in enumerate(data.splitlines(), 1):
                if TERMS.search(line):
                    matches.append(dict(file=str(path.relative_to(root)), line=number,
                                        text=line.decode(errors="replace").strip()))
    if not count:
        raise ValueError(f"{platform} — заголовки SDK не найдены")
    return dict(version=xcrun("--show-sdk-version"), files=count, mentions=matches)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xcode", action="store_true", help="Check macOS and iPhoneOS SDKs")
    args = parser.parse_args()
    checks = {"scopes_supported": public_scopes}
    if args.xcode:
        checks.update(macosx=lambda: sdk_report("macosx"), iphoneos=lambda: sdk_report("iphoneos"))
    result = {}
    failed = False
    for name, check in checks.items():
        try:
            result[name] = check()
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            result[name] = {"error": str(error)}
            failed = True
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
