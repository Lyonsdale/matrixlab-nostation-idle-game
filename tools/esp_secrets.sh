#!/bin/bash
# **只給舊版用（wifi、safe、qemu）。正式版 solo 不需要金鑰、密碼，也不必執行這個。** 還有裝置在跑舊版時不要刪掉已產生的檔案，救援要用。
# 產生 ESP32 的簽章金鑰與密碼（只在沒有時產生，絕不覆蓋），不在畫面顯示內容。0.4.2 起只用 ota_pass，ap_pass 給舊版用。
# 存放於 work/esp32_secret/（不進版本控制）。用法: bash tools/esp_secrets.sh
set -eo pipefail
P="$(cd "$(dirname "$0")/.." && pwd)"; W="${NOSTATION_BUILD:-$HOME/nostation-build}/esp"; D="$P/work/esp32_secret"
. "$W/env.sh"; mkdir -p "$D"; umask 077; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
if [ ! -f "$D/signing_key.pem" ]; then
    python -m espsecure generate_signing_key --version 2 --scheme rsa3072 "$T/k.pem" > /dev/null
    cp "$T/k.pem" "$D/signing_key.pem"; echo "已產生簽章金鑰"
else echo "簽章金鑰已存在，沿用"; fi
if [ ! -f "$D/passwords.csv" ]; then
    python - "$D/passwords.csv" <<'PY'
import secrets, sys
a = 'abcdefghjkmnpqrstuvwxyz23456789'          # 去掉容易看錯的字
p = lambda n: ''.join(secrets.choice(a) for _ in range(n))
open(sys.argv[1], 'w', newline='\n').write('key,type,encoding,value\nsec,namespace,,\nap_pass,data,string,%s\nota_pass,data,string,%s\n' % (p(12), p(16)))
PY
    echo "已產生熱點與更新密碼"
else echo "密碼已存在，沿用"; fi
cp "$D/passwords.csv" "$T/p.csv"
python "$IDF_PATH/components/nvs_flash/nvs_partition_generator/nvs_partition_gen.py" generate "$T/p.csv" "$T/s.bin" 0x4000 > /dev/null
cp "$T/s.bin" "$D/secret.bin"
openssl rsa -in "$D/signing_key.pem" -check -noout 2>&1 | head -1; ls -l "$D" | awk 'NR>1{print $5,$9}'
