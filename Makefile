prefix ?= /usr
libdir = $(prefix)/lib/alt-phone-link
appdir = $(prefix)/share/applications
icondir = $(prefix)/share/icons/hicolor/scalable/status

.PHONY: install
install:
	install -d "$(DESTDIR)$(libdir)" "$(DESTDIR)$(prefix)/bin" "$(DESTDIR)$(appdir)"
	install -m 755 src/phone_link.py "$(DESTDIR)$(libdir)/phone_link.py"
	install -m 644 src/airdrop.py src/network.py src/tether.py src/sdp.py src/wake.py src/relay.py src/routing.py src/continuity.py src/integration.py src/discovery.py src/sharing.py src/gallery.py src/webcam.py src/phone_mount.py src/phone_files.py src/mfusepy.py src/mfusepy.LICENSE src/companion.py src/direct.py src/trust.py src/exchange.py src/p2p.py src/phone.pattern "$(DESTDIR)$(libdir)"
	install -d "$(DESTDIR)$(libdir)/segno"
	install -m 644 src/segno/*.py src/segno/LICENSE src/segno/ORIGIN "$(DESTDIR)$(libdir)/segno/"
	install -Dm 644 data/icons/svyazka.png "$(DESTDIR)$(prefix)/share/icons/hicolor/512x512/apps/ru.altlinux.PhoneLink.png"
	ln -sfn "../lib/alt-phone-link/phone_link.py" "$(DESTDIR)$(prefix)/bin/alt-phone-link"
	install -m 644 data/ru.altlinux.PhoneLink.desktop "$(DESTDIR)$(appdir)"
	install -Dm 644 data/icons/phone-hotspot-symbolic.svg "$(DESTDIR)$(icondir)/phone-hotspot-symbolic.svg"

qtlib ?= /usr/lib64/qt6
qmlpath = $(qtlib)/qml/ru/altlinux/phonelink
gnomepath = $(prefix)/share/gnome-shell/extensions/phone-link@altlinux.ru
plasmapath = $(prefix)/share/plasma/plasmoids/ru.altlinux.phonelink

libphonelink.so: plasma/plugin.cpp
	$(qtlib)/libexec/moc $$(pkg-config --cflags-only-I Qt6Quick) $< -o plugin.moc
	$(CXX) $(CXXFLAGS) -std=c++17 -fPIC -shared -I. $< -o $@ $$(pkg-config --cflags --libs Qt6Quick)

install: install-icons
install-icons: libphonelink.so
	install -Dm644 data/phone-link.desktop "$(DESTDIR)/etc/xdg/autostart/phone-link.desktop"
	install -Dm644 data/gnome/* -t "$(DESTDIR)$(gnomepath)"
	install -Dm644 data/plasma/metadata.json "$(DESTDIR)$(plasmapath)/metadata.json"
	install -Dm644 data/plasma/contents/ui/main.qml "$(DESTDIR)$(plasmapath)/contents/ui/main.qml"
	install -m644 data/icons/phone-hotspot-symbolic.svg "$(DESTDIR)$(plasmapath)/contents/ui/rings.svg"
	install -Dm644 plasma/qmldir "$(DESTDIR)$(qmlpath)/qmldir"
	install -m755 libphonelink.so "$(DESTDIR)$(qmlpath)"
	install -Dm644 data/phone-link-watch.desktop "$(DESTDIR)/etc/xdg/autostart/phone-link-watch.desktop"
	install -Dm644 data/nautilus/phone_link_menu.py "$(DESTDIR)$(prefix)/share/nautilus-python/extensions/phone_link_menu.py"
	install -d "$(DESTDIR)$(prefix)/share/caja-python/extensions"
	sed 's/Nautilus/Caja/g; s/"4.0"/"2.0"/g' data/nautilus/phone_link_menu.py > "$(DESTDIR)$(prefix)/share/caja-python/extensions/phone_link_menu.py"
	install -Dm644 data/phone-link-send.desktop "$(DESTDIR)$(prefix)/share/kio/servicemenus/phone-link-send.desktop"
	sed 's|^|export const phonePattern = /|; s|$$|/i;|' src/phone.pattern > "$(DESTDIR)$(gnomepath)/phones.mjs"
	install -m644 "$(DESTDIR)$(gnomepath)/phones.mjs" "$(DESTDIR)$(plasmapath)/contents/ui/phones.mjs"
