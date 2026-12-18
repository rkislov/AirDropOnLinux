#!/bin/bash
# Build the QML module with the Qt 5.15 development tools on the target architecture.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
"$(pkg-config --variable=host_bins Qt5Core)/moc" $(pkg-config --cflags-only-I Qt5Quick) plasma/plugin.cpp -o "$tmp/plugin.moc"
${CXX:-g++} -std=c++17 -O2 -fPIC -shared -I"$tmp" plasma/plugin.cpp -o "${1:-libphonelink.so}" $(pkg-config --cflags --libs Qt5Quick)
