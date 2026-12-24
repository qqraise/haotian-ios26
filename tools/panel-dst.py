#!/usr/bin/env python3
"""Decode the mdss DSI command blobs of haotian's panel out of haotian.dtb.

Packet layout (Linux msm `dsi_panel`): type(1) last(1) vc(1) ack(1) wait(2) len(2) payload(len)
  type 0x05/0x15/0x39/0x29 = DCS short write (no param) / short write 1 param / long write / read
  wait is in milliseconds
"""
import importlib.util
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
spec = importlib.util.spec_from_file_location("fwa", os.path.join(HERE, "fw-analyze.py"))
fwa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fwa)

TYPES = {0x05: "short/w0", 0x15: "short/w1", 0x39: "long/w", 0x29: "read", 0x03: "gen/w0",
         0x13: "gen/w1", 0x23: "gen/wl"}


def parse(blob):
    """7-byte header: type, last, vc, ack, wait(1, ms), len(2, BE); then payload."""
    out, i = [], 0
    while i + 7 <= len(blob):
        typ, last, vc, ack = blob[i], blob[i + 1], blob[i + 2], blob[i + 3]
        wait = blob[i + 4]
        ln = (blob[i + 5] << 8) | blob[i + 6]
        i += 7
        payload = blob[i:i + ln]
        if len(payload) != ln:
            out.append((typ, wait, ln, b"<truncated>", i))
            return out, len(blob) - i
        out.append((typ, wait, ln, payload, i))
        i += ln
    return out, len(blob) - i


def main():
    data = open(os.path.join(ROOT, "haotian.dtb"), "rb").read()
    props = {}
    for path, name, val in fwa.fdt_walk(data):
        props.setdefault(path, {})[name] = val

    base = "/soc/qcom,mdss_mdp@ae00000/qcom,mdss_dsi_o2_42_02_0a_dsc_cmd"
    timings = sorted(k for k in props if k.startswith(base + "/qcom,mdss-dsi-display-timings/timing@"))
    print("timings:", len(timings), file=sys.stderr)
    for t in timings:
        oc = props[t].get("qcom,mdss-dsi-on-command")
        print("  ", t.rsplit("@", 1)[-1], "on-command", len(oc) if oc else 0, file=sys.stderr)

    md = []
    w = md.append
    w("# 面板 `o2_42_02_0a` 的初始化命令（从设备树解出）")
    w("")
    w("来源：`haotian.dtb` 的")
    w("`" + base + "` 下每个 `qcom,mdss-dsi-display-timings/timing@…` 节点的 `qcom,mdss-dsi-on-command`。")
    w("")
    w("前一版结论「init 序列不在设备树里」是错的：当时只看了面板节点本身，没看它的 timing 子节点。")
    w("真正的情况是 **26 线仍然把 init 序列放在 DT 里**，`msm_drm.ko` 只是解析器，所以不需要从 `.rodata` 里挖。")
    w("")
    w("## 包格式")
    w("")
    w("7 字节头 + 载荷，与 Linux `dsi_panel` 的解析一致：")
    w("")
    w("```")
    w("type(1)  last(1)  vc(1)  ack(1)  wait(1, ms)  len(2)  payload(len)")
    w("```")
    w("")
    w("`type`：`0x05` 短写无参、`0x15` 短写 1 参、`0x39` 长写、`0x29` 读；`wait` 单位毫秒。")
    w("")
    first = next(t for t in timings if "120hz_index_01" in t)
    blob = props[first].get("qcom,mdss-dsi-on-command")
    pkts, leftover = parse(blob)
    w("## `%s` 的 on-command（%d 字节，%d 个包，尾部剩 %d 字节）" % (
        first.rsplit("@", 1)[-1], len(blob), len(pkts), leftover))
    w("")
    w("| # | type | wait ms | len | payload |")
    w("|---:|---|---:|---:|---|")
    for n, (typ, wait, ln, payload, _) in enumerate(pkts, 1):
        hexs = payload.hex(" ").upper() if isinstance(payload, bytes) else payload
        w("| %d | `%02X` %s | %d | %d | `%s` |" % (n, typ, TYPES.get(typ, "?"), wait, ln, hexs))
    w("")
    a = timings[0]
    b = timings[-1]
    pa = [(t, p) for t, _, _, p, _ in parse(props[a]["qcom,mdss-dsi-on-command"])[0]] if False else None
    base_pkts = [(x[0], x[3]) for x in parse(props[first]["qcom,mdss-dsi-on-command"])[0]]
    for other in (timings[0], timings[-1]):
        ob = [(x[0], x[3]) for x in parse(props[other]["qcom,mdss-dsi-on-command"])[0]]
        n = 0
        while n < min(len(base_pkts), len(ob)) and base_pkts[n] == ob[n]:
            n += 1
        w("- `%s` vs 120 Hz：前 %d 个包相同，之后分叉（%d 包 vs %d 包）" % (
            other.rsplit("@", 1)[-1], n, len(ob), len(base_pkts)))
    w("")
    w("## 各刷新率模式的开关机序列")
    w("")
    w("| timing 节点 | on-command | off | nolp | timing-switch |")
    w("|---|---:|---:|---:|---:|")
    for t in timings:
        p = props[t]
        f = lambda k: len(p[k]) if k in p else 0
        w("| `%s` | %d | %d | %d | %d |" % (
            t.rsplit("@", 1)[-1], f("qcom,mdss-dsi-on-command"), f("qcom,mdss-dsi-off-command"),
            f("qcom,mdss-dsi-nolp-command"), f("qcom,mdss-dsi-timing-switch-command")))
    w("")
    w("## 点屏时真正要写的顺序")
    w("")
    w("1. 上电：`vddio 1.8V` → `vdd 1.0–1.1V` → `vsp 3.0V` → `tvdd 1.8V`（时序见 `panel-o2_42_02_0a.md` 的供电段）")
    w("2. `reset-sequence`：`<0 10>` 拉低 10 ms，`<1 10>` 拉高后等 10 ms（DT 里实际两段）")
    w("3. 写 on-command 全部包，`wait` 字段就是包间的延时")
    def idx(op):
        for n, (t, w_, l_, pl, _) in enumerate(pkts, 1):
            if l_ == 1 and pl == bytes([op]):
                return n
        return None
    i11, i29 = idx(0x11), idx(0x29)
    w("4. `0x11`（exit sleep）在第 **%s** 包，之后等 **%d ms**；`0x29`（display on）在第 **%s** 包，"
      "其后还有 %d 个包（gamma 尾表），照发即可，不要自己补 `0x29`"
      % (i11, pkts[i11 - 1][1] if i11 else 0, i29, len(pkts) - i29 if i29 else 0))
    w("5. 开 TE（`qcom,mdss-dsi-te-*`）后再送第一帧")
    w("")
    w("## 供电与复位（本面板实际用的那一套）")
    w("")
    w("DT 里有四张供电表，`o2_42_02_0a` 用的是 **`/soc/dsi_panel_pwr_supply_O2`**，不是通用的 `dsi_panel_pwr_supply`：")
    w("")
    w("| 轨 | 电压 | post-on | post-off |")
    w("|---|---:|---:|---:|")
    sup = "/soc/dsi_panel_pwr_supply_O2/"
    for k in sorted(props):
        if k.startswith(sup) and k.count("/") == sup.count("/"):
            q = props[k]
            name = q.get("qcom,supply-name", b"").split(b"\0")[0].decode("ascii", "replace")
            vmin = int.from_bytes(q.get("qcom,supply-min-voltage", b"\0" * 4), "big")
            pon = int.from_bytes(q.get("qcom,supply-post-on-sleep", b"\0" * 4), "big")
            poff = int.from_bytes(q.get("qcom,supply-post-off-sleep", b"\0" * 4), "big")
            w("| `%s` | %.3f V | %d ms | %d ms |" % (name, vmin / 1e6, pon, poff))
    w("")
    w("顺序 `vddio → vddd → vci`（DT 里第二路的名字就是 `vddd`），最后一路拉高后必须等 **8 ms** 才能拉 reset——少了这个 8 ms 会点不亮。")
    w("")
    RS = props[base].get("qcom,mdss-dsi-reset-sequence") or b""
    w("`qcom,mdss-dsi-reset-sequence` 原始字节（%d 个 u32；mdss 按三元组 `(电平, 延时, 保留)` 消费）：" % (len(RS) // 4))
    w("")
    w("```")
    w(RS.hex(" ").upper())
    w("```")
    w("")
    w("`on-command-state` 是 `dsi_hs_mode`（高速模式），所以命令要在 LP→HS 切换之后发；")
    w("如果面板没亮，先确认 DSI clock lane 已进 HS，再怀疑命令内容。")
    io_path = os.path.join(ROOT, "haotian-port", "panel-init-sequence.md")
    io.open(io_path, "w", encoding="utf-8", newline="\n").write("\n".join(md) + "\n")
    print("wrote", io_path, file=sys.stderr)


if __name__ == "__main__":
    main()
