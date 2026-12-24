# 本机编译内核上机验证（2026-12-25，证据级：实机日志）

## 轮次记录头

```text
任务：验证补齐 mcce 9 处 NEON clobber 后本机编译的内核可启动、minicrypto 自测全过
本轮唯一变因：内核（cef51d39 原始 → 16a6c312 打包）替换上一版 95da499c（kernel-packed-unixnu33）
产物 SHA256 前 8 码：loader 30ee1db2 / kernel(raw) cef51d39 / kernel(packed) 16a6c312 /
                    ramdisk-audio-d27 bbaa09e3 / bootstrap 4bf011b5 / payload 996a1366
DSU 指纹：f61fa44841707782
配置：build_payload.py --audio（haotian_audio_play=1, annibale_speaker=1, tone=0, diag=0），
      --return-after 0，identity default，loader-version dsu-batt-ab-03
监控：boot_autolock_monitor.py --seconds 300 --step 2 --keep-every 10 --initial-delay 5
安全：仅 fastboot boot / stage / oem run / oem stop / reboot；无 flash/erase/set_active；
      本轮未触发声（tone=0），未操作手机分区。
```

## 结果

- **300 s 全程运行**（`survived_seconds = 300`），loader 未被重启/掉线；结束 `oem stop`
  返回 `result: returned 1441954 0`，随后自动 `reboot`，Android `_a` 恢复在线
  （`android_restored = True`，`sys.boot_completed = 1`）。
- **无 panic、无 minicrypto self-test failed**（`final.log` 全文无这两类行）。
- **FIPS POST 24/24 PASSED**（`FIPSPOST_USER [1610370027] fipspost_post:217: all tests PASSED (94 ms)`），
  覆盖 AES-ECB/CBC/CCM/GCM/CMAC/XTS、HKDF、PBKDF、DRBG、FFDH、RSA、SHAKE、ML-KEM、ML-DSA。
- 内核启动早期：`minicrypto: CE caps: AES=1 PMULL=1 SHA1=1 SHA256=1 SHA512=1 RNDR=1`
  （SHA-512 由既有标量短路保留，CE 其余路径在补齐 clobber 后自测通过）。
- 音频链路：`haudio: validated local bundle; full PM readback=0`、
  `haudio: T CS35L43 identity=0x35a42/0xa1`（`--audio` 配置与上一轮 `0f43c130` 相同）。
- 本轮新内核的 S1.2 日志痕迹：`minisandbox: request 2 (SANDBOX_SYSCALL_CHECK) answered for
  MessagesBlastDoo[260]`（分支已进入实机）；**但同窗口内仍有 1 次
  `ERROR: [MessagesBlastDoorService:260] EXC_GUARD AST` 与多个 `MessagesBlastDoo[354/379/395/406/431/436]`
  新 PID**，未读取 DSU 崩溃报告，**不能宣称 BlastDoor 崩溃风暴已清零**，需下一步单变量复测。

## 日志片段（脱敏）

```text
== KERNEL LOG (the kernel is still running) ==
Darwin Kernel Version 25.6.0: Mon Oct 26 12:50:44 CST 2026; builder:xnu12377[xnu-12377.121.6-1-gaec10a9-dirty]/BUILD/obj/DEVELOPMENT_ARM64_BCM2837
minicrypto: CE caps: AES=1 PMULL=1 SHA1=1 SHA256=1 SHA512=1 RNDR=1
minicrypto: registered (ARMv8/v9 CE: AES, PMULL, SHA256, SHA512, RNDR; per-CPU PRNG pool)
FIPSPOST_USER [1610370027] fipspost_post:217: all tests PASSED (94 ms)
minisandbox: request 2 (SANDBOX_SYSCALL_CHECK) answered for MessagesBlastDoo[260]
haudio: validated local bundle; full PM readback=0
haudio: T CS35L43 identity=0x35a42/0xa1; loading protection firmware
battery: BQ27Z561 SOC=85% V=4263 mV I=-357 mA T=31.85 C
```

## 未覆盖 / 下一步

- 本轮只是 **内核启动与 300 s 稳定性**验证，未做用户手动交互（铃声试听、C1/C2/Metal 验收）。
- BlastDoor 仍见 EXC_GUARD/多 PID；需在下一轮 `oem dsu demand` + 只读崩溃报告核对。
- Stage 0 的 `--audio-hal builtin`、S0.2 boot-arg、S0.3 TCS3720 等实验尚未上机，需各自单变量轮次。
