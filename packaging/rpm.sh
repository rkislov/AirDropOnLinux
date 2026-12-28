#!/bin/bash
set -euo pipefail
name=alt-phone-link-0.10.0
top=$(mktemp -d)
trap 'rm -rf "$top"' EXIT
mkdir -p "$top"/{BUILD,SOURCES,SPECS,RPMS,SRPMS} "$top/$name/engines" dist
cp -r Makefile README.md LICENSE NOTICE data src plasma packaging "$top/$name/"
cp alt-phone-link.spec "$top/SPECS/"
(
    cd "$top/$name/engines"
    while read -r hash dir repo rev; do
        if test -n "${ARCHIVES:-}"; then
            cp "$ARCHIVES/$dir.tar.gz" source.tgz
        else
            curl -fsSL --retry 4 "https://codeload.github.com/$repo/tar.gz/$rev" -o source.tgz
        fi
        echo "$hash  source.tgz" | sha256sum -c -
        mkdir "$dir"
        tar -xzf source.tgz --strip-components=1 -C "$dir"
        rm source.tgz
    done < ../packaging/engines.lock
)
tar --exclude=__pycache__ --exclude=.DS_Store -C "$top" -czf "$top/SOURCES/$name.tar.gz" "$name"
rpmbuild --define "_topdir $top" -ba "$top/SPECS/alt-phone-link.spec"
cp "$top"/RPMS/*/alt-phone-link-0*.rpm "$top"/SRPMS/*.rpm dist/
