#!/bin/sh
set -eu

export PREMIER_DRAFT_DATA_DIR=/data

exec python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8989

