#!/usr/bin/env bash
set -eu
ns=${NS3_HOME:-../ns-3.47}
g++ -O2 -std=c++23 -I"$ns/build/include" experiments/mobility/probes.cc -L"$ns/build/lib" -Wl,-rpath,"$(realpath "$ns/build/lib")" -lns3.47-wifi-default -lns3.47-propagation-default -lns3.47-mobility-default -lns3.47-network-default -lns3.47-core-default -o "$1"
