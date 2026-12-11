#!/bin/sh
set -eu
flask --app bugtracker db upgrade
# Train on first start only; run `flask --app bugtracker train` to retrain.
[ -f "$TRIAGE_MODEL_PATH" ] || flask --app bugtracker train
exec "$@"
