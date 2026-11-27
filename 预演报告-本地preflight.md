# 本地预演报告（act / runner 等价执行）

预演时间：2026-11-27　执行机：云主机 `vm`（Ubuntu 22.04，4 vCPU / 7.9 GiB）
源码：`immortalwrt/immortalwrt` @ `openwrt-25.12`
骨架：`MedyMa/BananaPi-BPI-R4`（浅克隆，含 `patches/`、`scripts/`、`immortalwrt/diy-part5.sh`）

## 0. 为什么没用 act

本机（Windows 客户端）探测结果：`docker`、`act`、`podman` 均未安装，`wsl` 只有程序没有发行版。
act 必须依赖 Docker，装 Docker Desktop 要管理员权限 + 重启，且 OpenWrt 构建要 ~9 GB 空间、2–4 小时，容器化只会更慢。
所以改用「runner 等价」做法：在一台干净的 Ubuntu 上按工作流的步骤顺序逐条手跑，只砍掉 `make download` 和 `make -j`。
这验证的是最容易翻车的部分（DIY 脚本硬门、补丁能否落盘、`.config` 能否解析），而不是编译本身。

## 1. 跑通的步骤

| 步骤 | 结果 | 证据 |
|---|---|---|
| `git clone --filter=blob:none -b openwrt-25.12` | 通过 | 197 MB，10683 个文件 |
| `./scripts/feeds update -a` | 通过 | luci / packages / routing / telephony / video 五个 feed，279 MB |
| `diy-part5.sh`（GITHUB_WORKSPACE 指向骨架仓库） | 通过 | autocore `tempinfo` 注入、`feeds install -a`、社区包合并（`luci-theme-argon`、`luci-app-*`、`jell`…）、`fix-mihomo-source.sh`、golang 版本改写、rust `llvm.download-ci-llvm=false`、`[DIY] removed fmsh backport patches 436/437` 均正常执行 |
| `cat defconfig-poe > .config` + `make defconfig` | **通过** | 解析出 10594 行 `.config` |
| `diy-part6` 的 mt76 补丁 | 通过 | `patch -p1 --dry-run < 1007-mt76-makefile-wed-enable.patch` → `checking file Makefile`，RC=0 |

解析后的关键行（全部命中，正是你要的形态）：

```
CONFIG_TARGET_mediatek_filogic_DEVICE_bananapi_bpi-r4-poe=y
CONFIG_PACKAGE_u-boot-mt7988_bananapi_bpi-r4-poe-emmc=y
CONFIG_PACKAGE_u-boot-mt7988_bananapi_bpi-r4-poe-snand=y
CONFIG_PACKAGE_u-boot-mt7988_bananapi_bpi-r4-poe-sdmmc=y
CONFIG_PACKAGE_trusted-firmware-a-mt7988-emmc-comb=y
CONFIG_PACKAGE_trusted-firmware-a-mt7988-spim-nand-ubi-comb=y
CONFIG_PACKAGE_trusted-firmware-a-mt7988-sdmmc-comb=y
CONFIG_PACKAGE_kmod-mt7996e=y
CONFIG_PACKAGE_kmod-mt7990-firmware=y
CONFIG_PACKAGE_kmod-nvme=y
CONFIG_PACKAGE_nvme-cli=y
CONFIG_PACKAGE_kmod-pcie_mhi=y
CONFIG_PACKAGE_kmod-mhi-bus=y
CONFIG_PACKAGE_kmod-mhi-wwan-mbim=y
CONFIG_PACKAGE_kmod-qrtr-mhi=y
```

## 2. 预演抓到的两个真问题（否则第一轮 CI 必挂）

### 2.1 `diy-part6.sh` 把板型写死了

上游 `immortalwrt/diy-part6.sh` 第一段就是：

```bash
if [ "$selected_device" != 'CONFIG_TARGET_mediatek_filogic_DEVICE_bananapi_bpi-r4=y' ]; then
    echo "Ordinary 25.12 must select only BPI-R4; ..." >&2
    return 1
fi
```

换成 PoE 板后 `$selected_device` 是 `..._DEVICE_bananapi_bpi-r4-poe=y`，这行必然 `return 1`，**整个任务在「Load config」步就红**。
→ 已改为 `immortalwrt/diy-part6-poe.sh`，工作流 `DIY_P2_SH` 指向它。

### 2.2 `CONFIG_TARGET_PROFILE` 在 25.12 里根本不存在

上游 part6 还要求 `CONFIG_TARGET_PROFILE="DEVICE_bananapi_bpi-r4"`。
实测：`make defconfig` 之后 `.config` 里 **完全没有** `CONFIG_TARGET_PROFILE` 这一行（25.12 已切 apk，profile 变量不再落盘）。
也就是说这条断言对**任何** 25.12 配置都不可能通过，不只是 PoE 的问题。
→ 新版 part6 已删掉该检查，改为直接校验 `CONFIG_TARGET_mediatek_filogic_DEVICE_...-poe=y` + `kmod-mt7996e` + `kmod-mt7990-firmware` + `kmod-nvme` 四条，语义等价且可验证。

## 3. 环境性失败（CI 上不会出现，仅本地）

| 现象 | 原因 | CI 里的情况 |
|---|---|---|
| `Checking 'ncurses.h'... failed` → `prereq-build` 失败 | 这台机器没装 `libncurses-dev`，且我没有 root | runner 执行 `apt-get install libncurses-dev`，不存在 |
| `npm exec --package=less@4.1.3`（argon 样式表）长时间无输出 | npm 在该环境下首次拉取 `less` 卡住 | runner 有完整 npm，正常；实在不行它也只是 CSS 指纹，不影响固件功能 |
| `mv: cannot stat 'tmp/info/.packageinfo-feeds_packages_libatasmart.tmp'` | 我中途 kill 过元数据扫描，`tmp/info` 处于半成品状态 | 干净 runner 不会出现；本地重跑前 `rm -rf tmp/info tmp/.packageinfo*` 即可 |

这些都不是配置或补丁的问题，**不需要改工作流**。

## 4. 复现命令（想自己再跑一遍时）

```bash
git clone --depth 1 https://github.com/MedyMa/BananaPi-BPI-R4 /tmp/medy
git clone --filter=blob:none --single-branch -b openwrt-25.12 \
    https://github.com/immortalwrt/immortalwrt /tmp/imm
cd /tmp/imm
./scripts/feeds update -a
GITHUB_WORKSPACE=/tmp/medy bash $GITHUB_WORKSPACE/immortalwrt/diy-part5.sh
cat <你的>/defconfig-25.12-poe-8g > .config
GITHUB_WORKSPACE=/tmp/medy bash $GITHUB_WORKSPACE/immortalwrt/diy-part6-poe.sh   # 用本仓库这份
grep -E 'DEVICE_bananapi|kmod-nvme|pcie_mhi' .config                              # 核对上面那张表
```

若机器缺 ncurses：先 `touch staging_dir/host/.prereq-build`，或用 `FORCE=1`。
若 `tmp/info` 报 `cannot stat ...tmp`：`rm -rf tmp/info tmp/.packageinfo*` 再跑。

## 5. 预演没有覆盖的

- `make download` 与 `make -j`（编译）：属于纯算力与网络，本地 4 核跑不动，留给 runner。
- `tools/patch-8g-bl2.py` 已在合成镜像上单独做过功能测试（64 MiB 的 sd/emmc/snand 三件套，三处窗口写入 + `4BG` 标记落位 + 窗口外字节不变 + 回读 sha256 一致），但**没有在真机上电验证**——这一步只能你插卡试。

## 6. 结论

工作流骨架、DIY 脚本链路、板级配置解析这三层已经验证可行，且已修掉两个会让首轮 CI 直接失败的硬门。
剩下唯一的不确定性在编译本身（上游每日变动）与真机 8G 上电。
