#!/bin/sh
# Builds the demo and the conformance agent into bin/.
set -eu
cd "$(dirname "$0")"
mkdir -p bin
blood pkg fetch
blood build demo.main -o bin/demo
blood build conformance.main -o bin/conformance-agent
