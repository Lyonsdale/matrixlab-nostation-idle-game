/* 附加在原廠韌體之後。原廠結尾 0x0804C300；原廠 .bss 結尾 0x20008A6C，堆疊從 0x20020000 往下，留 20 KB 給它 */
MEMORY { FLASH (rx) : ORIGIN = 0x0804D000, LENGTH = 0x8000  RAM (rwx) : ORIGIN = 0x20010000, LENGTH = 0xB000 }
ENTRY(plugin_reset)
SECTIONS {
  .text : { KEEP(*(.head)) *(.text*) *(.rodata*) . = ALIGN(4); } > FLASH
  .data : { _sdata = .; *(.data*) . = ALIGN(4); _edata = .; } > RAM AT > FLASH
  _sidata = LOADADDR(.data);
  .bss (NOLOAD) : { _sbss = .; *(.bss*) *(COMMON) . = ALIGN(4); _ebss = .; } > RAM
}
