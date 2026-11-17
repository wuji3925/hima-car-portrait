#!/bin/sh
set -eu
cd "$(dirname "$0")/../人车卡通合照/方案A引擎"
python check_manifest.py
python run_pipeline.py --self-test
python -m generation.conformance --offline
python -m unittest discover -s tests
