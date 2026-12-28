#!/bin/bash
# Arguments: target CPU, extracted ALT package tree, native Qt5 plugin, optional format
set -euo pipefail
cd "$(dirname "$0")/.."
version=0.10.0
case "$1" in
    x86_64) deb=amd64; multi=x86_64-linux-gnu; machine=62 ;;
    aarch64) deb=arm64; multi=aarch64-linux-gnu; machine=183 ;;
    *) exit 2 ;;
esac
cpu=$1
alt=$2
plugin=$3
format=${4:-all}
export COPYFILE_DISABLE=1
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
root="$tmp/root"
mkdir -p "$root"/{etc/xdg/autostart,usr/bin,usr/lib/alt-phone-link,usr/share/{applications,kio/servicemenus,nautilus-python/extensions,caja-python/extensions,doc/alt-phone-link,icons/hicolor/scalable/status}} dist
mkdir -p "$root/usr/lib/alt-phone-link/segno" "$root/usr/share/icons/hicolor/512x512/apps"
cp src/segno/*.py src/segno/LICENSE src/segno/ORIGIN "$root/usr/lib/alt-phone-link/segno/"
cp data/icons/svyazka.png "$root/usr/share/icons/hicolor/512x512/apps/ru.altlinux.PhoneLink.png"
cp src/*.py src/mfusepy.LICENSE src/phone.pattern "$root/usr/lib/alt-phone-link/"
chmod 755 "$root/usr/lib/alt-phone-link/phone_link.py"
ln -s ../lib/alt-phone-link/phone_link.py "$root/usr/bin/alt-phone-link"
cp data/phone-link{,-watch}.desktop "$root/etc/xdg/autostart/"
cp data/icons/phone-hotspot-symbolic.svg "$root/usr/share/icons/hicolor/scalable/status/"
cp data/ru.altlinux.PhoneLink.desktop "$root/usr/share/applications/"
cp data/phone-link-send.desktop "$root/usr/share/kio/servicemenus/"
cp data/nautilus/phone_link_menu.py "$root/usr/share/nautilus-python/extensions/"
sed 's/Nautilus/Caja/g; s/"4.0"/"2.0"/g' data/nautilus/phone_link_menu.py > "$root/usr/share/caja-python/extensions/phone_link_menu.py"
cp README.md LICENSE NOTICE "$root/usr/share/doc/alt-phone-link/"
python3 packaging/desktops.py "$root"
# Use the same locked Owly engine, policy and D-Bus service as the native ALT build.
for file in bin/owly lib/owly/owlyd lib/systemd/system/owlyd.service lib/systemd/network/10-owly-awdl0.link \
    lib/NetworkManager/conf.d/90-owly-unmanaged.conf share/dbus-1/system.d/io.github.t4t5.Owly.conf \
    share/dbus-1/system-services/io.github.t4t5.Owly.service share/polkit-1/actions/io.github.t4t5.Owly.policy \
    share/doc/owly share/licenses/owly; do
    mkdir -p "$root/usr/$(dirname "$file")"
    cp -R "$alt/usr/$file" "$root/usr/$file"
done
python3 - "$machine" "$plugin" "$root/usr/bin/owly" "$root/usr/lib/owly/owlyd" <<'PY'
import sys
for file in sys.argv[2:]:
    with open(file, 'rb') as binary:
        header = binary.read(20)
        if file != sys.argv[2] and sys.argv[1] == '183' and b'/lib/ld-linux-aarch64.so.1\0' not in binary.read():
            sys.exit('Set ARM64 interpreter with patchelf before packaging: ' + file)
    if header[:6] != b'\x7fELF\x02\x01' or int.from_bytes(header[18:], 'little') != int(sys.argv[1]):
        sys.exit('Wrong architecture: ' + file)
PY
cat > "$tmp/reload" <<'SH'
#!/bin/sh
if [ -d /run/systemd/system ]; then
    systemctl daemon-reload || :
    nmcli general reload conf || :
fi
exit 0
SH
qml=qt5/qml/ru/altlinux/phonelink
install_plugin() {
    mkdir -p "$1/$qml"
    cp plasma/qmldir "$1/$qml/"
    cp "$plugin" "$1/$qml/libphonelink.so"
}
if [[ $format != deb ]]; then
    install_plugin "$root/usr/lib64"
    mkdir -p "$tmp"/{SOURCES,SPECS,BUILD,BUILDROOT,RPMS,SRPMS}
    tar -C "$root" -czf "$tmp/SOURCES/files.tar.gz" .
    cat > "$tmp/SPECS/phone.spec" <<SPEC
Name: alt-phone-link
Version: $version
Release: 1
Summary: Phone tethering and nearby file sharing for GNOME and Plasma
License: Apache-2.0 and MIT and BSD-3-Clause and ISC
Source0: files.tar.gz
AutoReqProv: no
Requires: fuse3, fuse3-libs
Requires: python3 >= 3.9, python3-gobject, gtk3, NetworkManager, NetworkManager-libnm
Requires: python3-cryptography, bluez, bluez-libs, iproute, iw, polkit, hostapd
Requires: glibc >= 2.34, libgcc, qt5-qtdeclarative >= 5.15, qt5-qtquickcontrols2, qt5-qtsvg
%description
Phone Link with NetworkManager menus, Owly and direct Android transfers.
%install
mkdir -p "%{buildroot}"
tar -xzf "%{SOURCE0}" -C "%{buildroot}"
%post
$(tail -n +2 "$tmp/reload")
%postun
$(tail -n +2 "$tmp/reload")
%files
%defattr(-,root,root,-)
$(cd "$root"; find etc usr \( -type f -o -type l \) -print | sed 's|^|/|')
SPEC
    rpmbuild --define "_topdir $tmp" --define "_tmppath $tmp" --define '_rpmformat 4' --define '__os_install_post %{nil}' \
        --define '_binary_payload w6.xzdio' --target "$cpu-linux" -bb "$tmp/SPECS/phone.spec"
    cp "$tmp"/RPMS/"$cpu"/*.rpm dist/
    rm -rf "$root/usr/lib64"
fi
if [[ $format != rpm ]]; then
    install_plugin "$root/usr/lib/$multi"
    mkdir -p "$root/DEBIAN"
    cat NOTICE LICENSE src/mfusepy.LICENSE src/segno/LICENSE "$root/usr/share/licenses/owly/LICENSE" > "$root/usr/share/doc/alt-phone-link/copyright"
    for script in postinst postrm; do install -m755 "$tmp/reload" "$root/DEBIAN/$script"; done
    cat > "$root/DEBIAN/control" <<CONTROL
Package: alt-phone-link
Version: $version-1
Architecture: $deb
Section: net
Priority: optional
Maintainer: Phone Link contributors <phone-link@localhost>
Depends: fuse3, libfuse3-3, python3 (>= 3.9), python3-gi, gir1.2-gtk-3.0, gir1.2-nm-1.0, network-manager, python3-cryptography, bluez, libbluetooth3, iproute2, iw, polkitd, hostapd, libc6 (>= 2.34), libgcc-s1, libstdc++6, qml-module-qtqml, qml-module-qtquick-controls2, qml-module-qtquick-layouts, qml-module-qtquick2, libqt5svg5
Recommends: python3-bluez
Suggests: v4l2loopback-dkms, python3-caja, python3-nautilus
Description: Phone tethering and nearby file sharing
 NetworkManager menus for GNOME and Plasma, Owly and direct Android transfers.
CONTROL
    dpkg-deb --root-owner-group -Zxz --build "$root" "dist/alt-phone-link_${version}-1_$deb.deb"
fi
