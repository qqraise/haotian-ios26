"""Haotian CS35L43 probes and opt-in protected HALO/secondary TDM playback.

Apply after existing overlays. Kernel source copies are validated before any
write. The old K90 audio route is intercepted before its hardware setup.
Mode 1 reads DEVID/REVID over bitbang I2C. Mode 2 also reads power state.
Mode 3 additionally reads serial-interface and clock configuration.
Mode 0 performs no amp transfers. All probe modes leave amp power unchanged.
haotian_audio_play=1 selects playback only after the locally populated firmware
and factory calibration reservation validates successfully.
"""
import hashlib
import json
from pathlib import Path
import sys

INCLUDE = 'haotian_cs35l43.inc'
SUPPORT = ('haotian_halo.h', 'haotian_cs35l43_play.inc',
           'haotian_test_tone.h', 'haotian_test_tone.inc')


def transform_amp(text):
    assert INCLUDE not in text, 'haotian audio overlay already applied'
    anchor = '\nbool\nannibale_i2c_xfer('
    assert text.count(anchor) == 1, 'unexpected amplifier transport source'
    marker = '#define say(...) printf("damp: " __VA_ARGS__)\n'
    assert text.count(marker) == 1, 'unexpected amplifier logging source'
    text = text.replace(marker, marker +
        '\n/* Haotian must never use the K90 amp initialization fallback. */\n'
        'static bool haotian_legacy_audio_blocked = true;\n'
        'static bool haotian_play_init(void);\n'
        'static bool haotian_play_probe(void);\n'
        'static bool haotian_play_power(bool);\n'
        'static void haotian_play_volume(uint32_t, bool);\n', 1)
    # Separate mapping and mutex setup from legacy GPIO configuration.
    old = '''static void
gpio_init_once(void)
{
\tif (tlmm_base == 0) {
\t\ttlmm_base = ml_io_map(TLMM_PHYS, TLMM_SIZE);
\t\tif (amp_lock_grp == NULL) {
\t\t\tamp_lock_grp = lck_grp_alloc_init("annibale-amp", LCK_GRP_ATTR_NULL);
\t\t\tamp_lock = lck_mtx_alloc_init(amp_lock_grp, LCK_ATTR_NULL);
\t\t}
'''
    lock_start = 'static lck_grp_t *amp_lock_grp;\nstatic lck_mtx_t *amp_lock;'
    assert text.count(lock_start) == 1, 'unexpected amplifier lock declarations'
    text = text.replace(lock_start,
        'static LCK_GRP_DECLARE(amp_lock_group, "annibale-amp");\n'
        'static LCK_MTX_DECLARE(amp_mutex, &amp_lock_group);\n'
        'static lck_mtx_t *const amp_lock = &amp_mutex;', 1)
    new = '''/* Caller holds amp_lock. */
static bool
gpio_map_locked(void)
{
\tif (tlmm_base == 0) {
\t\ttlmm_base = ml_io_map(TLMM_PHYS, TLMM_SIZE);
\t}
\treturn tlmm_base != 0;
}

static bool
gpio_init_once(void)
{
\tstatic bool initialized;
\tlck_mtx_lock(amp_lock);
\tif (!gpio_map_locked()) {
\t\tlck_mtx_unlock(amp_lock);
\t\treturn false;
\t}
\tif (!initialized) {
\t\tinitialized = true;
'''
    assert text.count(old) == 1, 'unexpected GPIO initialization'
    text = text.replace(old, new, 1)
    old = '\t\ttlmm_wr(GPIO_CFG(PIN_SCL), od_input_cfg(PIN_SCL));\n\t}\n}'
    new = old[:-1] + '\tlck_mtx_unlock(amp_lock);\n\treturn true;\n}'
    assert text.count(old) == 1, 'unexpected GPIO initialization tail'
    text = text.replace(old, new, 1)
    old = '''bool
annibale_i2c_xfer(uint8_t addr, const uint8_t *wbuf, size_t wlen, uint8_t *rbuf, size_t rlen)
{
\tbool ok = false;

\tgpio_init_once();
\tlck_mtx_lock(amp_lock);
'''
    new = '''/* Caller holds amp_lock. */
static bool
i2c_xfer_locked(uint8_t addr, const uint8_t *wbuf, size_t wlen, uint8_t *rbuf, size_t rlen)
{
\tbool ok = false;

'''
    assert text.count(old) == 1, 'unexpected I2C entry point'
    text = text.replace(old, new, 1)
    old = '''out:
\tlck_mtx_unlock(amp_lock);
\treturn ok;
}
'''
    new = '''out:
\treturn ok;
}

bool
annibale_i2c_xfer(uint8_t addr, const uint8_t *wbuf, size_t wlen, uint8_t *rbuf, size_t rlen)
{
\tif (!gpio_init_once()) {
\t\treturn false;
\t}
\tlck_mtx_lock(amp_lock);
\tbool ok = i2c_xfer_locked(addr, wbuf, wlen, rbuf, rlen);
\tlck_mtx_unlock(amp_lock);
\treturn ok;
}
'''
    assert text.count(old) == 1, 'unexpected I2C exit'
    text = text.replace(old, new, 1)
    guards = [
        ('annibale_audio_amp_set_volume(uint32_t below_eighths_db, bool muted)\n{\n', '\tif (haotian_legacy_audio_blocked) { haotian_play_volume(below_eighths_db, muted); return; }\n'),
        ('annibale_audio_amp_probe(void)\n{\n', '\tif (haotian_legacy_audio_blocked) { return haotian_play_probe(); }\n'),
        ('annibale_audio_amp_power(bool on)\n{\n', '\tif (haotian_legacy_audio_blocked) { return haotian_play_power(on); }\n'),
        ('annibale_audio_amp_status(const char *when)\n{\n', '\tif (haotian_legacy_audio_blocked) {\n\t\tprintf("haudio: legacy amp status blocked (%s)\\n", when);\n\t\treturn;\n\t}\n'),
    ]
    for entry, guard in guards:
        assert text.count(entry) == 1, 'unexpected legacy amplifier entry point'
        text = text.replace(entry, entry + guard, 1)
    for result in ('', ' false', ' false', ''):
        text = text.replace('\tgpio_init_once();', '\tif (!gpio_init_once()) { return' + result + '; }', 1)
    assert '\tgpio_init_once();' not in text, 'unexpected GPIO callers'
    return text.rstrip() + '\n\n#include "' + INCLUDE + '"\n#include "haotian_cs35l43_play.inc"\n'


def transform_reach(text):
    assert 'annibale_audio_haotian_init' not in text, 'haotian audio overlay already applied'
    def replace(old, new):
        nonlocal text
        assert text.count(old) == 1, 'unexpected AudioReach source: ' + old[:90]
        text = text.replace(old, new, 1)
    replace('say("initializing ADSP AudioReach & LPASS subsystem...\\n");',
        'extern bool annibale_audio_haotian_init(void);\n'
        '\tif (annibale_audio_haotian_init()) { return; }\n'
        '\tsay("initializing haotian protected secondary TDM playback...\\n");')
    replace('#define MOD_I2S_SINK            0x0700100au',
        '#define MOD_I2S_SINK            0x0700100eu /* TDM sink, not I2S. */')
    replace('gpr_pad_to(p, at + ((p->len - at + 7u) & ~7u));\n\tgpr_set32(p, at + 8, p->len - at - 16);',
        '/* APM param_size excludes the 8-byte transport alignment padding. */\n'
        '\tgpr_set32(p, at + 8, p->len - at - 16);\n'
        '\tgpr_pad_to(p, at + ((p->len - at + 7u) & ~7u));')
    replace('uint32_t at = gpr_param_begin(&p, IID_SPEAKER_I2S, 0x08001019);\n'
        '\tgpr_put32(&p, 0); gpr_put32(&p, 1); gpr_put16(&p, 2); gpr_put16(&p, 1);\n'
        '\tgpr_param_end(&p, at);',
        '/* Secondary LPAIF TDM: 4 x 32-bit slots at 48kHz, DSP_A.\n'
        '\t * Slots 0/1 carry T/B stereo. GPIO124 is the stock TDM output. */\n'
        '\tuint32_t at = gpr_param_begin(&p, IID_SPEAKER_I2S, 0x0800101b);\n'
        '\tgpr_put32(&p, 0); gpr_put32(&p, 1);\n'
        '\t/* pcm_tdm_api.h: internal sync; TDM_CTRL_DATA_OE_ENABLE (default 1). */\n'
        '\tgpr_put16(&p, 1); gpr_put16(&p, 1); gpr_put32(&p, 3);\n'
        '\tgpr_put16(&p, 4); gpr_put16(&p, 32);\n'
        '\t/* Frame sync mode 1 matches the working haotian topology token 267. */\n'
        '\tgpr_put16(&p, 1); gpr_put16(&p, 0); gpr_put16(&p, 1); gpr_put16(&p, 0);\n'
        '\tgpr_param_end(&p, at);\n'
        '\tat = gpr_param_begin(&p, IID_SPEAKER_I2S, 0x0800106a);\n'
        '\t/* lane_mask is one bit per data line. Playback DOUT is lane 1 (i2s1_data1, GPIO124);\n'
        '\t * lane 0 is the DIN pin GPIO122. Same value as the working haotian mainline topology. */\n'
        '\tgpr_put16(&p, 2); gpr_put16(&p, 0); gpr_param_end(&p, at);\n'
        '\tat = gpr_param_begin(&p, IID_SPEAKER_I2S, 0x0800113c);\n'
        '\tgpr_put32(&p, 0x202); gpr_put32(&p, 6144000);\n'
        '\tgpr_put32(&p, 4); gpr_put32(&p, 0); gpr_param_end(&p, at);')
    replace('"SET_CFG I2S SINK"', '"SET_CFG HAOTIAN TDM SINK"')
    replace('vol_below = cur_below;', 'vol_below = cur_below < 18u * 8u ? 18u * 8u : cur_below;')
    replace('\tannibale_guard_process(local, PERIOD_FRAMES);', '''\tannibale_guard_process(local, PERIOD_FRAMES);
    /* Report only amplitudes, never audio samples; bounded to avoid log load. */
    static unsigned diagnostic_count;
    if (has_audio && diagnostic_count<8) {
        uint32_t enabled=0;
        (void)PE_parse_boot_argn("haotian_audio_diag",&enabled,sizeof(enabled));
        if (enabled) {
            unsigned left=0,right=0;
            for (unsigned i=0;i<PERIOD_FRAMES;i++) {
                int l=local[2*i],r=local[2*i+1];
                unsigned al=l<0?(unsigned)-l:(unsigned)l,ar=r<0?(unsigned)-r:(unsigned)r;
                if (al>left) left=al;
                if (ar>right) right=ar;
            }
            diagnostic_count++;
            say("haotian post-guard DMA peak L=%u R=%u muted=%u\\n",left,right,muted);
        }
    }''')
    replace('annibale_guard_configure(true, 18 * 8);',
        '/* CS35L43 hardware gain stays fixed; apply user attenuation in PCM. */\n'
        '\tannibale_guard_configure(true, 0);\n\tannibale_guard_pcm_volume();')
    replace('{ 123, (1u << 2) | (2u << 6) | 0u }', '{ 123, (1u << 2) | (3u << 6) | 0u }')
    replace('{ 124, (1u << 2) | (3u << 6) | 1u }', '{ 124, (1u << 2) | (3u << 6) | 0u }')
    replace('(void)annibale_audio_amp_probe();',
        'if (!annibale_audio_amp_probe()) { say("haotian amp not ready\\n"); return; }')
    replace('(void)annibale_audio_amp_power(true);\n\t(void)annibale_audio_amp_power(false);',
        'if (!annibale_audio_amp_power(true) || !annibale_audio_amp_power(false)) return false;')
    replace('(void)queue_audio_period_async(s);', 'if (!queue_audio_period_async(s)) return false;')
    replace('say("audioreach: waiting for warmup inflight timed out after 300 ms, clearing\\n");\n'
        '\t\t\t__atomic_store_n(&in_flight_mask, 0, __ATOMIC_RELEASE);\n\t\t\tbreak;',
        'say("haotian warmup completion timeout; stopping\\n");\n\t\t\treturn false;')
    replace('build_audioreach_graphs(void)', 'haotian_build_audioreach_graphs(void)')
    replace('/* Feeder background thread with 4-slot async GPR pipelining paced by ADSP I2S1 clock */',
        '#include "haotian_test_tone.inc"\n\n'
        '/* Feeder background thread with 4-slot async GPR pipelining paced by ADSP TDM clock */')
    anchor='/* Transmit 20 ms PCM period to ADSP */'
    replace(anchor, '''/* Release both subgraphs after partial setup failure. */
static bool
build_audioreach_graphs(void)
{
    if (haotian_build_audioreach_graphs()) return true;
    (void)annibale_audio_amp_power(false);
    (void)gpr_graph_cmd(0x01001003, SG_PLAY, "STOP failed SG_PLAY");
    (void)gpr_graph_cmd(0x01001003, SG_SPEAKER, "STOP failed SG_SPEAKER");
    (void)gpr_graph_cmd(0x01001004, SG_PLAY, "CLOSE failed SG_PLAY");
    (void)gpr_graph_cmd(0x01001004, SG_SPEAKER, "CLOSE failed SG_SPEAKER");
    return false;
}

''' + anchor)
    replace('for (;;) {\n\t\tif (__atomic_load_n(&reach_write_failed, __ATOMIC_ACQUIRE)) {',
        'haotian_queue_test_tone();\n\tuint32_t watchdog_done = 0;\n\tuint64_t watchdog_time = mach_absolute_time();\n'
        '\textern bool haotian_audio_health(void);\n'
        '\tfor (;;) {\n\t\tif (!haotian_audio_health()) {\n'
        '\t\t\t__atomic_store_n(&reach_write_failed, true, __ATOMIC_RELEASE);\n\t\t}\n'
        '\t\tif (__atomic_load_n(&reach_write_failed, __ATOMIC_ACQUIRE)) {')
    replace('bool active = (backlog > 0)',
        'uint64_t watchdog_ns = 0;\n'
        '\t\tif (!inflight || done != watchdog_done) {\n'
        '\t\t\twatchdog_done = done; watchdog_time = mach_absolute_time();\n\t\t}\n'
        '\t\tabsolutetime_to_nanoseconds(mach_absolute_time() - watchdog_time, &watchdog_ns);\n'
        '\t\tif (inflight && watchdog_ns > 1000000000ULL) {\n'
        '\t\t\t__atomic_store_n(&reach_write_failed, true, __ATOMIC_RELEASE);\n'
        '\t\t\tcontinue;\n\t\t}\n'
        '\t\tbool active = (backlog > 0)')
    for indent in ('\t\t\t\t\t\t', '\t\t\t\t\t'):
        # Both startup failure sites must stop rather than repeatedly retry a faulted amp.
        start=indent+'amp_retry_cooldown = 50;'
        i=text.index(start)
        end=text.index('say("amplifier startup failed',i)
        end=text.index('\n',end)
        old=text[i:end]
        replace(old, indent+'__atomic_store_n(&reach_write_failed, true, __ATOMIC_RELEASE);\n'+
            indent+'(void)annibale_audio_amp_power(false);\n'+
            indent+'thread_terminate(current_thread());\n'+indent+'return;')
    replace('say("amplifier powerdown failed; continuing\\n");',
        '__atomic_store_n(&reach_write_failed, true, __ATOMIC_RELEASE);')
    return text


def transform_mic(text):
    """S1.1：haotian 门控 K90 麦克风硬件准备，绝不触 GPIO182/183 与 LPI 引脚。

    固定上游 annibale_mic.c 的 mic_hw_prepare() 入口带上一次性日志门控：
    fb_haotian==1 且未显式 haotian_mic==1 时直接返回 false，K90 路径逐字不变。
    幂等：已含门控标记则原样返回（与 haptics/apply_kernel.py 风格一致，
    便于 CI 在已应用过的树上重复跑主机测试）。
    """
    if 'haotian_mic' in text:
        return text
    old = ("static bool\nmic_hw_prepare(void)\n{\n"
           "\tif (mic_hw_prepared) {\n\t\treturn true;\n\t}\n")
    assert text.count(old) == 1, 'unexpected mic_hw_prepare() entry'
    gate = ("static bool\nmic_hw_prepare(void)\n{\n"
            "\t/* haotian 红线：GPIO182 是天通卫星天线开关、183 亦禁止触碰；默认不走 K90 DMIC 引脚路径。 */\n"
            "\t{\n"
            "\t\tstatic bool haotian_mic_logged;\n"
            "\t\tuint32_t haotian = 0, mic_on = 0;\n"
            "\n"
            "\t\tif (PE_parse_boot_argn(\"fb_haotian\", &haotian, sizeof(haotian)) && haotian == 1 &&\n"
            "\t\t    !(PE_parse_boot_argn(\"haotian_mic\", &mic_on, sizeof(mic_on)) && mic_on == 1)) {\n"
            "\t\t\tif (!haotian_mic_logged) {\n"
            "\t\t\t\thaotian_mic_logged = true;\n"
            "\t\t\t\tsay(\"haotian: K90 DMIC path disabled (fb_haotian=1, haotian_mic!=1); GPIO182/183 untouched\\n\");\n"
            "\t\t\t}\n"
            "\t\t\treturn false;\n"
            "\t\t}\n"
            "\t}\n"
            "\tif (mic_hw_prepared) {\n\t\treturn true;\n\t}\n")
    return text.replace(old, gate, 1)


def transform_adsp(text):
    """S1.5：在 annibale_adsp.c 做 250us 自适应轮询与 GPR 同步/发送锁拆分。

    - 新增 aadsp_last_rx_us：glink_poll_rx() 每消费一个有效包时打时刻戳，
      boot 线程在音频活跃或最近 1 秒有 RX 时以 250us 轮询，否则保留 5/20ms 退避。
    - 新增 aadsp_sync_lock（仅 wait_ms>0 持有，保护 waited_*），发送完成后、
      进入等待循环前释放 aadsp_tx_lock，让异步 OP_WRITE 不再被同步等待阻塞；
      锁序固定 sync -> tx。发送失败时仅当 waited_token 仍属于本次调用才清零，
      避免异步失败误清同步等待者的 token。
    - 不触碰 SCM_PAS_* 与退出链；mic 活跃接口在当前上游不存在，故只用
      annibale_audio_reach_is_active() 与 RX 时刻戳两个信号。
    幂等：已含 aadsp_last_rx_us 标记则原样返回。
    """
    if 'aadsp_last_rx_us' in text:
        return text

    def replace(old, new):
        nonlocal text
        assert text.count(old) == 1, 'unexpected ADSP source: ' + old[:90]
        text = text.replace(old, new, 1)

    replace('static LCK_MTX_DECLARE(aadsp_tx_lock, &aadsp_lck_grp);\n',
            'static LCK_MTX_DECLARE(aadsp_tx_lock, &aadsp_lck_grp);\n'
            '/* S1.5 锁拆分：sync 锁仅同步等待持有以保护 waited_*，锁序固定 sync->tx。 */\n'
            'static LCK_MTX_DECLARE(aadsp_sync_lock, &aadsp_lck_grp);\n')
    replace('static bool waited_done;\n',
            'static bool waited_done;\n'
            '/* 最近一次有效 GLINK RX 包的时刻（us，now_us() 口径），供 boot 线程判断活跃窗。 */\n'
            'static uint64_t aadsp_last_rx_us;\n')
    replace('\t\tr = (uint32_t)(((uint64_t)r + step_bytes) % (uint64_t)glink_their_q_size);\n'
            '\t\tsmem_poke(glink_their_read_at, r);\n',
            '\t\taadsp_last_rx_us = now_us(); /* 有效包已消费：标记活跃窗起点，不改变队列状态 */\n'
            '\t\tr = (uint32_t)(((uint64_t)r + step_bytes) % (uint64_t)glink_their_q_size);\n'
            '\t\tsmem_poke(glink_their_read_at, r);\n')
    replace('\tlck_mtx_lock(&aadsp_tx_lock);\n\tconst uint8_t *bytes = (const uint8_t *)pkt;\n',
            '\t/* S1.5：同步调用先取 sync 锁串行化 waited_*；异步调用不取，发送段仍由 tx 锁保护。 */\n'
            '\tif (wait_ms > 0) { lck_mtx_lock(&aadsp_sync_lock); }\n'
            '\tlck_mtx_lock(&aadsp_tx_lock);\n\tconst uint8_t *bytes = (const uint8_t *)pkt;\n')
    replace('\tif (!sent) {\n'
            '\t\tlck_mtx_lock(&aadsp_gpr_lock);\n'
            '\t\twaited_token = 0;\n'
            '\t\tlck_mtx_unlock(&aadsp_gpr_lock);\n'
            '\t\tlck_mtx_unlock(&aadsp_tx_lock);\n'
            '\t\treturn false;\n'
            '\t}\n',
            '\tif (!sent) {\n'
            '\t\tlck_mtx_lock(&aadsp_gpr_lock);\n'
            '\t\tif (waited_token == token) { waited_token = 0; } /* 不误清同步等待者的 token */\n'
            '\t\tlck_mtx_unlock(&aadsp_gpr_lock);\n'
            '\t\tlck_mtx_unlock(&aadsp_tx_lock);\n'
            '\t\tif (wait_ms > 0) { lck_mtx_unlock(&aadsp_sync_lock); }\n'
            '\t\treturn false;\n'
            '\t}\n')
    replace('\tif (wait_ms == 0) {\n\t\tlck_mtx_unlock(&aadsp_tx_lock);\n\t\treturn true;\n\t}\n\n'
            '\tuint64_t t0 = now_us();\n',
            '\tif (wait_ms == 0) {\n\t\tlck_mtx_unlock(&aadsp_tx_lock);\n\t\treturn true;\n\t}\n\n'
            '\t/* S1.5：发送已完成，进入等待前释放 tx 锁，让异步 OP_WRITE 可并发发送。 */\n'
            '\tlck_mtx_unlock(&aadsp_tx_lock);\n\tuint64_t t0 = now_us();\n')
    replace('\twaited_token = 0;\n\tlck_mtx_unlock(&aadsp_gpr_lock);\n'
            '\tlck_mtx_unlock(&aadsp_tx_lock);\n\treturn ok;\n}\n',
            '\twaited_token = 0;\n\tlck_mtx_unlock(&aadsp_gpr_lock);\n'
            '\tlck_mtx_unlock(&aadsp_sync_lock);\n\treturn ok;\n}\n')
    replace('\t\tsleep_ms(annibale_audio_reach_is_active() ? 1 : (glink_gpr_our_cid == 0 ? 5 : 20));\n',
            '\t\t/* S1.5 自适应轮询：音频活跃或最近 1 秒有 GLINK RX 时 250us，否则保留 5/20ms 退避。 */\n'
            '\t\tif (annibale_audio_reach_is_active() ||\n'
            '\t\t    (aadsp_last_rx_us != 0 && now_us() - aadsp_last_rx_us < 1000000ULL)) {\n'
            '\t\t\tsleep_us(250);\n'
            '\t\t} else {\n'
            '\t\t\tsleep_ms(glink_gpr_our_cid == 0 ? 5 : 20);\n'
            '\t\t}\n')
    return text


def main():
    root = Path(sys.argv[1]).resolve()
    includes = {name: Path(__file__).with_name(name).read_text(encoding='utf-8')
                for name in (INCLUDE, *SUPPORT)}
    trees = [root/'xnu/files', root/'xnu-src/xnu-12377.121.6']
    changes = []
    for tree in trees:
        directory = tree/'bsd/dev/annibale'
        for name, transform in [('annibale_audio_amp.c', transform_amp),
                                ('annibale_audio_reach.c', transform_reach),
                                ('annibale_mic.c', transform_mic),
                                ('annibale_adsp.c', transform_adsp)]:
            path = directory/name
            before = path.read_text(encoding='utf-8')
            changes.append((path, before, transform(before)))
        for name in includes:
            assert not (directory/name).exists(), 'include already present: ' + name
    for path, before, after in changes:
        path.write_text(after, encoding='utf-8')
        print(json.dumps({'path': str(path),
                          'before_sha256': hashlib.sha256(before.encode()).hexdigest(),
                          'after_sha256': hashlib.sha256(after.encode()).hexdigest()}))
    for tree in trees:
        for name, content in includes.items():
            (tree/'bsd/dev/annibale'/name).write_text(content, encoding='utf-8')


if __name__ == '__main__':
    main()
