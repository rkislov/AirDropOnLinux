#!/bin/sh
set -eu
mkdir -p vendor .cargo
cp -R rqs/core_lib vendor/rqs
cp -R mdns metrics vendor/
for dep in vendor/*; do
    echo '{"files":{},"package":null}' > "$dep/.cargo-checksum.json"
done
cat > .cargo/config.toml <<CONFIG
[source.packet-git]
directory = "$PWD/vendor"
[source.rqs]
git = "https://github.com/nozwock/rquickshare.git"
rev = "17702edc9f8b0d1e67c50f125e03ca3f8c291f3c"
replace-with = "packet-git"
[source.mdns]
git = "https://github.com/Martichou/mdns-sd"
branch = "unsolicited"
replace-with = "packet-git"
[source.metrics]
git = "https://github.com/Martichou/sys_metrics"
replace-with = "packet-git"
CONFIG
cd packet
# p11 gettext lacks AppStream release ITS rules.
sed -i '/^releases_conf =/,/^# GSchema/d' data/meson.build
meson setup build --prefix=/usr -Dprofile=default
meson compile -C build
