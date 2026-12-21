#!/usr/bin/env bash
set -eu
dir=experiments/class_margin
ns=${NS3_HOME:-../ns-3.47}
src=$(mktemp --suffix=.cc)
trap 'unlink "$src"' EXIT
patch -o "$src" experiments/closed/loop.cc < "$dir/loop.patch"
g++ -O2 -std=c++23 -I"$dir" -I"$ns/build/include" "$src" -L"$ns/build/lib" -Wl,-rpath,"$(realpath "$ns/build/lib")" -lns3.47-wifi-default -lns3.47-propagation-default -lns3.47-mobility-default -lns3.47-network-default -lns3.47-core-default -o "$1"
