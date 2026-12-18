Name: alt-phone-link
Version: 0.6.5
Release: alt0.1
Summary: Phone tethering and nearby file sharing
License: Apache-2.0 and MIT and GPL-3.0-or-later
Group: Networking/Other
Source0: %name-%version.tar.gz
BuildRequires: make rpm-build-python3 gcc-c++ pkg-config qt6-base-devel qt6-declarative-devel
BuildRequires: rust rust-cargo libdbus-devel libgtk4-devel libadwaita-devel protobuf-compiler
BuildRequires: meson gettext-tools libgtk4-gir libadwaita-gir blueprint-compiler
Requires: python3 python3-module-pygobject3 libgtk+3-gir libnm-gir NetworkManager-daemon NetworkManager-bluetooth
Requires: tun2socks >= 2.6.0
Requires: python3-module-cryptography nautilus-python python3-module-pybluez
Requires: polkit bluez usbmuxd hostapd libadwaita-gir

%add_findprov_skiplist %_prefix/lib/alt-phone-link/*
%add_findreq_skiplist %_prefix/lib/alt-phone-link/*

%description
Phone tethering and file sharing for GNOME and Plasma with Owly and Packet.

%prep
%setup

%build
make libphonelink.so
export CARGO_PROFILE_RELEASE_LTO=false CARGO_PROFILE_RELEASE_OPT_LEVEL=1 CARGO_BUILD_JOBS=4
cd engines
(cd owly && cargo build --release --locked -p owly-cli -p owlyd)
sh ../packaging/build-packet.sh

%install
%makeinstall_std prefix=%_prefix
export DESTDIR=%buildroot
cd engines
sh owly/packaging/install.sh owly
meson install --no-rebuild -C packet/build
install -Dm644 packet/LICENSE %buildroot%_datadir/licenses/packet/LICENSE
rm -rf %buildroot%_datadir/packet/plugins
echo 'NoDisplay=true' >> %buildroot%_desktopdir/io.github.nozwock.Packet.desktop

%post
if test -d /run/systemd/system; then
    systemctl daemon-reload || :
    nmcli general reload conf || :
fi

%postun
if test -d /run/systemd/system; then
    systemctl daemon-reload || :
    nmcli general reload conf || :
fi

%files
/etc/xdg/autostart/phone-link-watch.desktop
%_datadir/nautilus-python/extensions/phone_link_menu.py
%_datadir/kio/servicemenus/phone-link-send.desktop
%doc README.md LICENSE NOTICE
%_bindir/alt-phone-link
%_prefix/lib/alt-phone-link/
%_desktopdir/ru.altlinux.PhoneLink.desktop
%_datadir/icons/hicolor/scalable/status/phone-hotspot-symbolic.svg
/etc/xdg/autostart/phone-link.desktop
%_datadir/gnome-shell/extensions/phone-link@altlinux.ru/
%_datadir/plasma/plasmoids/ru.altlinux.phonelink/
%_libdir/qt6/qml/ru/altlinux/phonelink/
%_bindir/owly
%_prefix/lib/owly/
%_prefix/lib/systemd/system/owlyd.service
%_prefix/lib/systemd/network/10-owly-awdl0.link
%_prefix/lib/NetworkManager/conf.d/90-owly-unmanaged.conf
%_datadir/dbus-1/system.d/io.github.t4t5.Owly.conf
%_datadir/dbus-1/system-services/io.github.t4t5.Owly.service
%_datadir/polkit-1/actions/io.github.t4t5.Owly.policy
%_datadir/doc/owly/
%_datadir/licenses/owly/
%_bindir/packet
%_datadir/licenses/packet/
%_datadir/packet/
%_datadir/icons/hicolor/*/apps/io.github.nozwock.Packet*.svg
%_desktopdir/io.github.nozwock.Packet.desktop
%_datadir/dbus-1/services/io.github.nozwock.Packet.service
%_datadir/glib-2.0/schemas/io.github.nozwock.Packet.gschema.xml
%_datadir/metainfo/io.github.nozwock.Packet.metainfo.xml
%_datadir/locale/*/LC_MESSAGES/packet.mo

%changelog
* Fri Dec 18 2026 Phone Link contributors <phone-link@localhost> 0.6.5-alt0.1
- Combine automatic reconnection with Android battery and cellular signal in both network menus.

* Fri Dec 18 2026 Phone Link contributors <phone-link@localhost> 0.6.3-alt0.1
- Preserve open TCP and UDP flows during Bluetooth and Wi-Fi handover.

* Fri Dec 18 2026 Phone Link contributors <phone-link@localhost> 0.6.2-alt0.1
- Add NetworkManager TUN routing for TCP, UDP and DNS over Android.

* Fri Dec 18 2026 Phone Link contributors <phone-link@localhost> 0.6.1-alt0.1
- Relay TCP over paired Bluetooth with an optional local Wi-Fi link.

* Fri Dec 18 2026 Phone Link contributors <phone-link@localhost> 0.6.0-alt0.5
- Distinguish manual hotspot activation from a confirmed Android start.

* Fri Dec 18 2026 Phone Link contributors <phone-link@localhost> 0.6.0-alt0.4
- Handle direct hotspot activation results from the Android receiver.

* Fri Dec 18 2026 Phone Link contributors <phone-link@localhost> 0.6.0-alt0.3
- Request Android hotspot activation over paired RFCOMM before joining saved Wi-Fi.

* Fri Dec 18 2026 Phone Link contributors <phone-link@localhost> 0.6.0-alt0.2
- Add Android Wi-Fi with Bluetooth PAN fallback and iPhone unlock guidance.

* Fri Dec 18 2026 Phone Link contributors <phone-link@localhost> 0.6.0-alt0.1
- Experimental Continuity source presence diagnostics and saved Wi-Fi selection.

* Fri Dec 18 2026 Phone Link contributors <phone-link@localhost> 0.5.0-alt1
- Discover paired phones and activate PAN or saved Wi-Fi from the network menu.

* Fri Dec 18 2026 Phone Link contributors <phone-link@localhost> 0.4.0-alt1
- Discover phone hotspots and send files from Nautilus and Dolphin.

* Fri Dec 18 2026 Phone Link contributors <phone-link@localhost> 0.3.0-alt1
- Bundle both sharing engines, diagnostics and desktop integrations.
