#!/usr/bin/env bash
# Lab startup only. The manager stays up for the lifetime of the box.
set -euo pipefail
cd /work
python3 -IB /run/ctl.py start
