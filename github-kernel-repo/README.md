# haotian 内核云编译仓库（只放 workflow）

这个目录就是**要上传到 GitHub 的全部内容**——仓库里不需要任何源码，
workflow 自己会去 clone `iola1999/hackios-xnu-kernel` 并在 macOS runner 上构建。

## 1. 建仓库

GitHub → New repository，名字随意（如 `haotian-kernel-ci`），**Public**（公开仓库的 macOS runner 免费；
私有仓库 macOS 按 10x 分钟计费）。不要勾 "Add a README"。

## 2. 上传这两个文件

保持目录结构：

```
.github/workflows/kernel.yml
README.md            （本文件，可选）
```

网页上传：仓库页面 → Add file → Upload files，把 `.github` 整个目录拖进去
（注意 GitHub 网页上传需要把文件夹拖入，或先建 `.github/workflows/` 目录再传 `kernel.yml`）。

或者用 git（把下面两行的占位换成你的账号/仓库名）：

```sh
cd github-kernel-repo
git init -b main
git add . && git commit -m "kernel build workflow"
git remote add origin https://github.com/<你的账号>/<仓库名>.git
git push -u origin main
```

## 3. 触发构建

仓库 → Actions → 左侧 `kernel-xnu12377` → **Run workflow**。

- `ref`：默认 `k90-port`（第一阶段原样构建 K90 内核，不改代码）
- `wifi`：`yes` 带 ath12k Wi-Fi 驱动；`no` 更快、payload 更小（`NO_WIFI=1`）

首次构建约 20–40 分钟。若报 runner 标签不存在，把 `kernel.yml` 里的 `runs-on: macos-26`
改成 `macos-15`；若报磁盘不足，优先删更多旧 Xcode，或改用 self-hosted runner。

## 4. 取产物并上机

构建成功后，Actions 运行页底部 → Artifacts → 下载 `kernel-xnu12377-k90-port`，解压得到
`mach.development.bcm2837`（同目录有 `kernel.sha256`）。放到 `D:/haotian-uefi/`，
然后在项目根目录跑：

```sh
# 手机先在 loader（fastboot devices 显示 xnuloader）；不在就先：
#   fastboot boot D:/haotian-uefi/Mu-haotian-xnu2.img
tools/kernel-run.sh D:/haotian-uefi/mach.development.bcm2837 15 "-v"
```

脚本会打包 payload、`fastboot stage`、`oem run`、等内核返回（`loader_return_after=15`），
最后把日志存到 `D:/haotian-uefi/kernel-run.log` 并打印末 80 行。

第一阶段没有根盘，内核会在挂载 root 时 panic——这是预期内的，
关键看 verbose 日志里内核走到了哪一步、有没有 panic 在更早的地方。
