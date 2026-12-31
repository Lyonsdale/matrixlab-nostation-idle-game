#!/bin/bash
# 安裝 ESP32-C3 開發工具（Linux 或 WSL，不需要 sudo）。全部放在 $NOSTATION_BUILD/esp，刪掉該資料夾即可移除。
# 用法: bash tools/setup_esp.sh      之後: . ~/nostation-build/esp/env.sh
set -eo pipefail
W="${NOSTATION_BUILD:-$HOME/nostation-build}/esp"; V=v5.5.7
export IDF_PATH="$W/esp-idf" IDF_TOOLS_PATH="$W/tools"
mkdir -p "$W"; cd "$W"
[ -f esp-idf/tools/idf.py ] || { rm -rf esp-idf; git clone -q --depth 1 -b $V --recurse-submodules --shallow-submodules -j 4 https://github.com/espressif/esp-idf.git; }
echo "1/4 原始碼 $(git -C esp-idf describe --tags)"
T="$IDF_PATH/tools/idf_tools.py"      # 下載後會自行核對 SHA-256
python3 "$T" --non-interactive install --targets=esp32c3 required cmake ninja
echo "2/4 編譯器"
# 系統沒有 python3-venv 時：先建不含 pip 的環境，再補上 pip
PV=$(python3 -c 'import sys;print("%d.%d"%sys.version_info[:2])'); E="$IDF_TOOLS_PATH/python_env/idf5.5_py${PV}_env"
if [ ! -x "$E/bin/pip" ]; then
    python3 -m venv --without-pip "$E"
    python3 -c "import urllib.request as u; u.urlretrieve('https://bootstrap.pypa.io/get-pip.py', '$W/get-pip.py')"
    "$E/bin/python" "$W/get-pip.py" -q
fi
echo "3/4 pip"
"$E/bin/python" "$T" --non-interactive install-python-env
cat > "$W/env.sh" <<X
export IDF_PATH="$IDF_PATH" IDF_TOOLS_PATH="$IDF_TOOLS_PATH"
. "\$IDF_PATH/export.sh" > /dev/null
X
# ESP32-C3 模擬器（選用，失敗不影響編譯）。缺少的程式庫從 Ubuntu 套件取出，不必安裝到系統
(
    Q="$W/qemu"; mkdir -p "$Q/deb" "$Q/lib"
    [ -x "$Q/bin/qemu-system-riscv32" ] || {
        python3 "$T" --non-interactive download qemu-riscv32
        tar xf "$IDF_TOOLS_PATH"/dist/qemu-riscv32-softmmu-*.tar.xz -C "$Q" --strip-components=1
    }
    L="$Q/lib:$Q/lib/sdl2-classic:$Q/lib/pulseaudio"
    for i in 1 2 3 4 5 6; do
        miss=$(LD_LIBRARY_PATH="$L" ldd "$Q/bin/qemu-system-riscv32" | awk '/not found/{print $1}' | sort -u)
        [ -z "$miss" ] && break
        for so in $miss; do
            case $so in
                libSDL2-2.0.so.0) d=libsdl2-classic ;;
                libvorbis.so.0) d=libvorbis0a ;;
                *) d=$(echo "$so" | sed -E 's/\.so\.?/ /; s/[_]/-/g' | awk '{n=tolower($1); print n (n ~ /[0-9]$/ && $2 != "" ? "-" : "") $2}') ;;
            esac
            (cd "$Q/deb" && apt-get download -q "$d" > /dev/null 2>&1 || apt-get download -q "${d}t64" > /dev/null 2>&1) || echo "找不到套件: $so ($d)"
        done
        for f in "$Q"/deb/*.deb; do dpkg -x "$f" "$Q/x"; done
        cp -a "$Q"/x/usr/lib/x86_64-linux-gnu/. "$Q/lib/"
    done
    printf '#!/bin/bash\nLD_LIBRARY_PATH="%s" exec "%s" "$@"\n' "$L" "$Q/bin/qemu-system-riscv32" > "$Q/run"; chmod +x "$Q/run"
    "$Q/run" --version | head -1
) || echo "注意：模擬器沒有裝好（不影響編譯）"
echo "4/4 完成"; bash -c ". '$W/env.sh' && idf.py --version && riscv32-esp-elf-gcc --version | head -1"; du -sh "$W"
