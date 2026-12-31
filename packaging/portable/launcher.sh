#!/bin/sh
set -eu
D=$(CDPATH= cd -P -- "$(dirname -- "$0")" && pwd -P)
cd "$D"
unset PYTHONPATH PYTHONHOME QT_PLUGIN_PATH QT_QPA_PLATFORM_PLUGIN_PATH QML2_IMPORT_PATH
export TUSGPT_APP_ROOT="$D" PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1
export SSL_CERT_FILE="$D/python/lib/python3.12/site-packages/certifi/cacert.pem"
exec "$D/python/bin/python3.12" -I -B -X utf8 "$D/src/bootstrap.py"
