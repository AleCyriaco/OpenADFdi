#!/bin/sh
# Teste da .oxt no LibreOffice do macOS, em perfil temporario (nao toca no seu).
cd "$(dirname "$0")/.." && python3 build.py || exit 1
export PYTHONDONTWRITEBYTECODE=1 OADFDI_ROOT="$PWD" OADFDI_TMP="$(mktemp -d)"
mkdir -p "$OADFDI_TMP/profile/user/Scripts/python" && cp tests/lo_test.py "$OADFDI_TMP/profile/user/Scripts/python/"
/Applications/LibreOffice.app/Contents/MacOS/soffice "-env:UserInstallation=file://$OADFDI_TMP/profile" --headless --norestore \
  'vnd.sun.star.script:lo_test.py$run?language=Python&location=user' & P=$!
i=0; while [ $i -lt 120 ] && kill -0 $P 2>/dev/null && ! grep -q '^FIM' "$OADFDI_TMP/log" 2>/dev/null; do sleep 1; i=$((i+1)); done
kill $P 2>/dev/null; cat "$OADFDI_TMP/log"; grep -q '^TUDO OK' "$OADFDI_TMP/log"; R=$?; rm -rf "$OADFDI_TMP"; exit $R
