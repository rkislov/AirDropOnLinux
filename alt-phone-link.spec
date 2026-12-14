Name: alt-phone-link
Version: 0.1.0
Release: alt1
Summary: Phone tethering and nearby file sharing
License: MIT
Group: Networking/Other
Source0: %name-%version.tar.gz
BuildArch: noarch
BuildRequires: make
BuildRequires: rpm-build-python3
Requires: python3
Requires: python3-module-pygobject3
Requires: libgtk+3-gir
Requires: libnm-gir
Requires: NetworkManager-daemon

%add_findprov_skiplist %_prefix/lib/alt-phone-link/*
%add_findreq_skiplist %_prefix/lib/alt-phone-link/*

%description
A desktop application for phone tethering and nearby file sharing.
The app labels saved NetworkManager hotspot connections. AirDrop uses Owly and Quick Share opens Packet.

%prep
%setup

%install
%makeinstall_std prefix=%_prefix

%files
%doc README.md LICENSE packaging/p11/*.patch
%_bindir/alt-phone-link
%_prefix/lib/alt-phone-link/
%_desktopdir/ru.altlinux.PhoneLink.desktop
%_datadir/icons/hicolor/scalable/status/phone-hotspot-symbolic.svg

%changelog
* Sun Dec 13 2026 Phone Link contributors <phone-link@localhost> 0.1.0-alt1
- Initial package.
