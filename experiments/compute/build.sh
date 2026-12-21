#!/usr/bin/env bash
set -eu
src=../smec-reproduction/edge-manager-main/src
g++ -O2 -std=c++17 -fPIC -shared -I"$src" experiments/compute/history.cpp "$src"/*.cpp -pthread -o "$1"
