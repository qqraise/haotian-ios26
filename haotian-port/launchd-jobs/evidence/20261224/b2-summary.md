# B2 系统服务验收（2026-12-24）

## 结果
`实机日志` ＋ `用户确认`：音乐、相簿、电话、图示拖曳、备忘录绘图、截图全部可正常执行。B2 完成标准达成。

## 修复链
1. `ramdisk-services.apfs`（`9bbee97e`）在 `ramdisk-combined.apfs`（`2a278fa9`，31 个服务）基础上从本机 23G90 原厂 launchd 快取补回 529 个按需服务，共 560 个；`ReportCrash` 一并登记，因此崩溃会留 `.ips`。
2. 首轮白屏（只见电量与 home indicator）由 `libannibale-sb26.dylib` 的 V57AP 地址 `0x22452fdc0` 与本机 D27AP `0x224523dc0` 不符造成，激活 hook 未安装而拉起 `Setup`。换成双地址回退 dylib（`8e13a2d6`）后白屏消失，见 [sb26 证据](../../sb26-activation/evidence/20261224/b2-activation-fix.md)。
3. 用 `ramdisk-services-sb26.apfs`（`bccf8b32`）与 `payload-b2-sb26.bin`（`3b9787f8`）跑 300 秒 App 验收轮。

## 上机证据（`.tmp/local-inputs/work/b2-app-run1/`，本地证据不提交）
- `sceneID:com.apple.Music-default`、`com.apple.mobileslideshow-default`、`com.apple.mobilephone-default` 均进入 `foreground` 后正常转 `inactive`
- `bootdiag: pid=267 name=MobilePhone`、`bootdiag: pid=215 name=ReportCrash`、`MobileNotes[336]`
- `druid; drag-and-drop` touch stream 建立与释放
- `Corpse: 0`、`EXC_CORPSE_NOTIFY: 0`、`Snapshot generation resulted in an error: 0`、`THE KERNEL HUNG: 0`
- 残余 `Code=4099` 为 DENY 中已排除的 `com.apple.notifications.logging` 与 `com.apple.routined.registration`，属预期
- monitor：`survived_seconds: 300`、`left_loader_at: null`、`result: returned 1441823 0`、`android_restored: true`

## 下一步
B3 喇叭（`--audio --audio-tone` 先播 0.6 秒测试音，看 `AUDIO_IN_MAX`，两个喇叭分开听；首次出声前音量调最低并在场）。
