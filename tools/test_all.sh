#!/bin/bash
# 外掛與 ESP BOOT 的全部模擬測試。用法: bash tools/test_all.sh [plugin|espboot]      PY=<python> 可指定有裝 unicorn 的 Python，J=<同時幾組>（預設 8）
# 先編好 tools/build_plugin.sh 的正式版、trial、disktrial，以及 tools/build_esp32.sh wifi 0.14.0（ESP BOOT 的測試要用它的分割表與檔案）。沒有任何動作會碰到實機
cd "$(dirname "$0")/.."; export PYTHONIOENCODING=utf-8 PYTHONDONTWRITEBYTECODE=1; PY="${PY:-python3}"; J="${J:-8}"; "$PY" -c "import unicorn" 2> /dev/null || { echo "$PY 不能用或沒有裝 unicorn，請用 PY=<路徑> 指定別的 Python"; exit 1; }; O=work/testlog; mkdir -p $O work/espdisk
A="switch pages contrast status clock clock-bad clock-web clock-sleep clock-ntp clock-gone return esc hang ok noise bad mute gone badtime absent r-long r-crash r-late r-soft r-power r-esc r-i2c r-keys r-remote r-rgone"
B="disk write shuffle wbad wlost dup resume wrong swap chaos werr nosync wsecure none dog key hint screens dry stack"
[ "$1" = espboot ] && A=; [ "$1" = plugin ] && B=
n=0; run() { "$PY" tools/$1.py $2 > $O/$1-$2.txt 2>&1 & n=$((n+1)); [ $n -ge "$J" ] && wait -n; }
for t in $A; do run test_plugin $t; done; for t in $B; do run test_espdisk $t; done; wait; bad=0
for f in $(for t in $A; do echo test_plugin-$t; done; for t in $B; do echo test_espdisk-$t; done); do
    p=$(grep -c "^通過" $O/$f.txt); x=$(grep "^失敗\|Error" $O/$f.txt | cut -c1-250); echo "$f 通過 $p $x"; { [ "$p" = 0 ] || [ -n "$x" ]; } && bad=$((bad+1)); done
echo "沒過的組數：$bad"; [ $bad = 0 ]
