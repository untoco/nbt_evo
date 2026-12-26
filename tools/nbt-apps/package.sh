#!/bin/sh
set -eu
version=$1
sequence=$2
if [ "$3" = test ]; then
    key=/tmp/ephemeral.pem
    openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out "$key" 2>/tmp/keygen.log
    dest=/tmp/test.nbt
else
    key=/signing.pem
    dest="/out/pulse-$version-$sequence.nbt"
fi
openssl pkey -in "$key" -pubout -out /tmp/verify.pem
python3 /opt/manager/tools/package.py --app pulse --compat nbt_6.5_armv7 \
    --bridge 1.5 --bridge-uses show,controller --version "$version" --sequence "$sequence" \
    --key "$key" --output /tmp/pulse.nbt /out/pulse
python3 /opt/verify.py /tmp/pulse.nbt /out/pulse /tmp/verify.pem "$version" "$sequence"
(set -C; cat /tmp/pulse.nbt > "$dest")
sha256sum "$dest"
