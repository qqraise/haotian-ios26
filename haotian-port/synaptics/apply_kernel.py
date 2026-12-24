"""Apply this overlay after xnu26/apply.sh, before exporthdrs/build.

Only an isolated kernel checkout is modified. No hardware or Android operation.
"""
import pathlib,shutil,sys
overlay=pathlib.Path(__file__).resolve().parent
root=pathlib.Path(sys.argv[1]).resolve()
source=root/'xnu-src/xnu-12377.121.6'
assert source.is_dir(),'run xnu26/apply.sh first'
for tree in (root/'xnu/files',source):
    dest=tree/'bsd/dev/annibale';assert dest.is_dir()
    for name in ('haotian_synaptics.c','syna_gpio.h','syna_power.h','syna_touch_decode.h','syna_tcm_probe.h','syna_platform.h'):
        shutil.copy2(overlay/name,dest/name)
    p=dest/'annibale_input.c';s=p.read_text()
    assert 'haotian_synaptics_init' not in s,'overlay already applied'
    anchor='void\nannibale_input_init(void)'
    assert s.count(anchor)==1
    s=s.replace(anchor,'extern void haotian_synaptics_init(void);\n\n'+anchor)
    anchor='\tannibale_goodix_init();'
    assert s.count(anchor)==1
    p.write_text(s.replace(anchor,anchor+'\n\thaotian_synaptics_init();'))
p=source/'bsd/conf/files';s=p.read_text()
entry='bsd/dev/annibale/haotian_synaptics.c\tstandard'
assert 'haotian_synaptics' not in s
p.write_text(s+'\n'+entry+'\n')
print('haotian Synaptics overlay applied: opt-in haotiantouch=1; original Goodix remains disabled without touchscreen')
