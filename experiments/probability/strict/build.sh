#!/usr/bin/env bash
set -eu
d=experiments/probability
tmp=$(mktemp -d)
trap 'unlink "$tmp/loop.cc"; unlink "$tmp/decision.h"; rmdir "$tmp"' EXIT
ns=${NS3_HOME:-../ns-3.47}
patch -o "$tmp/loop.cc" experiments/closed/loop.cc < "$d/loop.patch"
patch -o "$tmp/decision.h" "$d/decision.h" < "$d/strict/threshold.patch"
sed -i 's/edge::arm!="drop" && edge::arm!="boost" && edge::arm!="both"/edge::arm!="strict" \&\& edge::arm!="margin"/' "$tmp/loop.cc"
g++ -O2 -std=c++23 -I"$ns/build/include" "$tmp/loop.cc" -L"$ns/build/lib" -Wl,-rpath,"$(realpath "$ns/build/lib")" -lns3.47-wifi-default -lns3.47-propagation-default -lns3.47-mobility-default -lns3.47-network-default -lns3.47-core-default -o "$1"
