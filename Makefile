prefix ?= /usr
libdir = $(prefix)/lib/alt-phone-link
appdir = $(prefix)/share/applications
icondir = $(prefix)/share/icons/hicolor/scalable/status

.PHONY: install
install:
	install -d "$(DESTDIR)$(libdir)" "$(DESTDIR)$(prefix)/bin" "$(DESTDIR)$(appdir)"
	install -m 755 src/phone_link.py "$(DESTDIR)$(libdir)/phone_link.py"
	install -m 644 src/airdrop.py src/network.py "$(DESTDIR)$(libdir)"
	ln -sfn "../lib/alt-phone-link/phone_link.py" "$(DESTDIR)$(prefix)/bin/alt-phone-link"
	install -m 644 data/ru.altlinux.PhoneLink.desktop "$(DESTDIR)$(appdir)"
	install -Dm 644 data/icons/phone-hotspot-symbolic.svg "$(DESTDIR)$(icondir)/phone-hotspot-symbolic.svg"
