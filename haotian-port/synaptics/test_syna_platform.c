#include <stdint.h>
#include <string.h>
#include <assert.h>
#include <stdio.h>
#include "syna_platform.h"
int main(void)
{
    const uint64_t haotian[]={0x16000000-0x400000,0x10000,0x16080000-0x400000,0x200000};
    const uint64_t physical[]={0x16000000,0x10000,0x16080000,0x200000};
    assert(syna_platform_supported("haotian",8,haotian,sizeof(haotian)));
    assert(!syna_platform_supported("annibale",9,haotian,sizeof(haotian)));
    assert(!syna_platform_supported("haotian",8,physical,sizeof(physical)));
    assert(!syna_platform_supported("haotian",7,haotian,sizeof(haotian)));
    assert(!syna_platform_supported("haotian",8,haotian,16));
    puts("PASS loader-relative GIC fixture and explicit haotian device_type; rejects foreign/physical/truncated descriptors");
}
