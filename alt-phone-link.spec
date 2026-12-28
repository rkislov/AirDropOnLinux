Name: alt-phone-link
Version: 0.10.0
Release: alt0.1
Summary: Phone tethering and nearby file sharing
License: Apache-2.0 and MIT and BSD-3-Clause and ISC
Group: Networking/Other
Source0: %name-%version.tar.gz
BuildRequires: make rpm-build-python3 gcc-c++ pkg-config qt6-base-devel qt6-declarative-devel
BuildRequires: rust rust-cargo libdbus-devel
Requires: python3 python3-module-pygobject3 libgtk+3-gir libnm-gir NetworkManager-daemon NetworkManager-bluetooth
Requires: tun2socks >= 2.6.0
Requires: python3-module-cryptography nautilus-python python3-module-caja python3-module-pybluez
Requires: fuse3 libfuse3
Requires: iw iproute2 polkit bluez usbmuxd hostapd

%add_findprov_skiplist %_prefix/lib/alt-phone-link/*
%add_findreq_skiplist %_prefix/lib/alt-phone-link/*

%description
Phone tethering and file sharing for GNOME and Plasma with Owly and direct Android Bluetooth transfers.

%prep
%setup

%build
make libphonelink.so
export CARGO_PROFILE_RELEASE_LTO=false CARGO_PROFILE_RELEASE_OPT_LEVEL=1 CARGO_BUILD_JOBS=4
cd engines
(cd owly && cargo build --release --locked -p owly-cli -p owlyd)

%install
%makeinstall_std prefix=%_prefix
export DESTDIR=%buildroot
cd engines
sh owly/packaging/install.sh owly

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
%_datadir/caja-python/extensions/phone_link_menu.py
%_datadir/nautilus-python/extensions/phone_link_menu.py
%_datadir/kio/servicemenus/phone-link-send.desktop
%doc README.md LICENSE NOTICE
%_bindir/alt-phone-link
%_prefix/lib/alt-phone-link/
%_desktopdir/ru.altlinux.PhoneLink.desktop
%_datadir/icons/hicolor/512x512/apps/ru.altlinux.PhoneLink.png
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

%changelog
* Tue Dec 29 2026 Roman Kislov <roman@kislovs.ru> 0.10.0-alt0.1
- Add image clipboard, link and note handoff, Android video and optional V4L2 output.

* Mon Dec 28 2026 Roman Kislov <roman@kislovs.ru> 0.9.0-alt0.1
- Combine 0.8.1 and 0.9.0 with gallery, automatic imports and read-only FUSE access.


* Mon Dec 28 2026 Roman Kislov <roman@kislovs.ru> 0.8.0-alt0.1
- Add QR invitations, optional Android notifications and phone ringing.

* Fri Dec 18 2026 Phone Link contributors <phone-link@localhost> 0.7.6-alt0.1
- Extend GNOME compatibility and ship desktop integrations across distributions.

* Fri Dec 18 2026 Phone Link contributors <phone-link@localhost> 0.7.5-alt0.1
- Combine 0.7.4 and 0.7.5 with trusted sharing, clipboard and folder transfer.

* Fri Dec 18 2026 Phone Link contributors <phone-link@localhost> 0.7.3-alt0.1
- Add concurrent Wi-Fi Direct file transfers on compatible adapters.

* Fri Dec 18 2026 Phone Link contributors <phone-link@localhost> 0.7.2-alt0.1
- Automatically join an Android local-only hotspot for offline file transfers.

* Fri Dec 18 2026 Phone Link contributors <phone-link@localhost> 0.7.1-alt0.1
- Add encrypted Wi-Fi file acceleration, Bluetooth fallback, resume, speed and ETA.

* Fri Dec 18 2026 Phone Link contributors <phone-link@localhost> 0.7.0-alt0.1
- Replace Packet with direct bidirectional Bluetooth transfers for Android.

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
