# 构建前置硬检查：annibale GPU zap 与 AIR 库

来源：`haotian/dada-network` 的 H-84/H-85（见 [PLAN.md](../../PLAN.md) §1 #11、§2 P0.1）。
缺 `gen80000_zap.mbn` 时 `adreno8` 停在第 18 步，Metal 只报 `no AnnibaleGPU service`；
缺 `libannibaleair.dylib` 时只报 `no compiler library`，桌面静默降级。两者是构建输入，
不是仓库文件，因此构建脚本现在**缺件即失败**，不再「有就拷、没有就跳过」。

## 检查内容（`gpu_inputs.py`）

| 输入 | 位置（RAM 盘 / staging 根下） | 硬检查 |
|---|---|---|
| GPU zap 固件 | `/fw/gen80000_zap.mbn`（兼容 `/fw-gpu/gen80000_zap.mbn`） | 非空；ELF32、小端；`e_type` 为可执行/共享；≤4 MiB |
| AIR 编译器库 | `/lib/libannibaleair.dylib` | 非空；thin 64-bit Mach-O；`CPU_TYPE_ARM64`＋`cpusubtype 0x80000002`（arm64e）；`MH_DYLIB`；`LC_ID_DYLIB` install name 必须恰为 `/annibale/lib/libannibaleair.dylib` |

主机有 Apple 工具时会同时交叉检查 `lipo -archs`（必须恰为 `arm64e`）与 `otool -D`
（必须含 `/annibale/lib/libannibaleair.dylib`）；纯 Python 解析在 Linux/无工具环境给出同样结论。
`arm64` 薄片（非 arm64e）会被 dyld 静默拒绝，这里直接判失败。

## 接到哪些构建脚本

- `haotian-port/launchd-jobs/build_ramdisk.py`：输出 RAM 盘打包后、写盘前调用 `check_ramdisk`；
  缺任一输入或架构不符即退出且不产生输出。可用 `--gpu-fw FILE`、`--air-lib FILE` 把本机
  输入拷入 staging（同样先过检查）。
- `haotian-port/persist-var/scripts/build_payload.py`：组装载荷前检查 `--ramdisk`；缺件即失败，
  manifest 写入 `gpu_inputs_verified: true`。合成夹具可用 `--no-gpu-preflight` 显式跳过。
- `.github/workflows/kernel.yml`：运行 `test_gpu_inputs.py`（缺件/错架构/错 install name 均失败）。

## 用法

```sh
# 单独检查一份 RAM 盘或已解开的 staging 根
python3 haotian-port/build-preflight/gpu_inputs.py --ramdisk ramdisk-audio-d27.apfs
python3 haotian-port/build-preflight/gpu_inputs.py --dir /path/to/extracted/root

# 单独检查两份输入文件
python3 haotian-port/build-preflight/gpu_inputs.py \
  --gpu-fw /path/to/gen80000_zap.mbn --air-lib /path/to/libannibaleair.dylib

# 主机测试（不需要手机、Apple 档案或厂商固件）
python3 haotian-port/build-preflight/test_gpu_inputs.py
python3 haotian-port/launchd-jobs/test_restore_jobs.py [mkapfs.py]
```

## 目录权限自查（PLAN P0.3）

沿用 `haotian-hakios` 的 `chmod 755` 教训（ramdisk stage 目录出现 `040755` 导致服务起不来）：

- `build_ramdisk.py`：从源盘解出的目录按原 mode 显式 chmod；新建目录（`fw/`、sensor 子目录、
  `/lib`、`/fw/gen80000_zap.mbn` 的父目录）一律显式 `0755`，不受构建 shell 的 umask 影响。
  `test_restore_jobs.py` 在 `umask 077` 下验证新目录仍为 `0755`。
- `sb26-activation/apply_sb26.py` 复用 `build_ramdisk.extract`，同样继承该修复。
- `audio/restore_audio_jobs.py` 新建 destination 目录时也显式 `0755`。

## 局限

- 只保证构建输入存在、格式与架构正确；**不证明** GPU/Metal 实机通过，也不代替 P0.4 的
  Metal 验收（帧率/合成路径）。
- 需要手机自己的 `gen80000_zap.mbn`（`/odm/firmware/`）与 arm64e `libannibaleair.dylib`；
  两者属本机输入，**不进仓库**。查不到时按 `AGENTS.md` 第 5 节问用户，不要用别的机型文件顶替。
