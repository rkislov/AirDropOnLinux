#!/bin/bash
# Python/GTK application for distributions without ALT's Owly and Qt plugin builds.
set -euo pipefail
cd "$(dirname "$0")/.."
version=0.7.5
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
root="$tmp/root"
mkdir -p "$root"/{etc/xdg/autostart,usr/bin,usr/lib/alt-phone-link,usr/share/{applications,kio/servicemenus,nautilus-python/extensions,caja-python/extensions,doc/alt-phone-link}} dist
cp src/*.py src/phone.pattern "$root/usr/lib/alt-phone-link/"
chmod 755 "$root/usr/lib/alt-phone-link/phone_link.py"
ln -s ../lib/alt-phone-link/phone_link.py "$root/usr/bin/alt-phone-link"
cp data/phone-link-watch.desktop "$root/etc/xdg/autostart/"
cp data/ru.altlinux.PhoneLink.desktop "$root/usr/share/applications/"
cp data/phone-link-send.desktop "$root/usr/share/kio/servicemenus/"
cp data/nautilus/phone_link_menu.py "$root/usr/share/nautilus-python/extensions/"
sed 's/Nautilus/Caja/g; s/"4.0"/"2.0"/g' data/nautilus/phone_link_menu.py > "$root/usr/share/caja-python/extensions/phone_link_menu.py"
cp README.md LICENSE NOTICE "$root/usr/share/doc/alt-phone-link/"
export COPYFILE_DISABLE=1
if [[ ${1:-all} != deb ]]; then
    mkdir -p "$tmp"/{SOURCES,SPECS,BUILD,BUILDROOT,RPMS,SRPMS}
    tar -C "$root" -czf "$tmp/SOURCES/files.tar.gz" .
    cat > "$tmp/SPECS/phone.spec" <<EOF
Name: alt-phone-link
Version: $version
Release: 1
Summary: Android file and clipboard sharing for Linux desktops
License: Apache-2.0
BuildArch: noarch
Source0: files.tar.gz
AutoReqProv: no
Requires: python3 >= 3.9, python3-gobject, gtk3, NetworkManager, NetworkManager-libnm
Requires: python3-cryptography, bluez, bluez-libs, iproute, iw
%description
Phone Link for GTK desktops with Caja, Nautilus and Dolphin integration.
%install
mkdir -p "%{buildroot}"
tar -xzf "%{SOURCE0}" -C "%{buildroot}"
%files
/etc/xdg/autostart/phone-link-watch.desktop
/usr/bin/alt-phone-link
/usr/lib/alt-phone-link
/usr/share/applications/ru.altlinux.PhoneLink.desktop
/usr/share/kio/servicemenus/phone-link-send.desktop
/usr/share/nautilus-python/extensions/phone_link_menu.py
/usr/share/caja-python/extensions/phone_link_menu.py
/usr/share/doc/alt-phone-link
EOF
    rpmbuild --define "_topdir $tmp" --define '_rpmformat 4' --define '__os_install_post %{nil}' \
        --define '_binary_payload w6.xzdio' --target noarch-linux -bb "$tmp/SPECS/phone.spec"
    cp "$tmp"/RPMS/noarch/*.rpm dist/
fi
if [[ ${1:-all} != rpm ]]; then
    mkdir -p "$root/DEBIAN"
    cat > "$root/DEBIAN/control" <<EOF
Package: alt-phone-link
Version: $version-1
Architecture: all
Section: net
Priority: optional
Maintainer: Phone Link contributors <phone-link@localhost>
Depends: python3 (>= 3.9), python3-gi, gir1.2-gtk-3.0, gir1.2-nm-1.0, network-manager, python3-cryptography, bluez, libbluetooth3, iproute2, iw
Recommends: python3-bluez
Suggests: python3-caja, python3-nautilus
Description: Phone Link for GTK desktops
 Android file and clipboard sharing with Caja, Nautilus and Dolphin integration.
EOF
    dpkg-deb --root-owner-group -Zxz --build "$root" "dist/alt-phone-link_${version}-1_all.deb"
fi
