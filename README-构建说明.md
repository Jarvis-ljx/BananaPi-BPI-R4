# BPI-R4 2.5GE（PoE）8GB — ImmortalWrt 25.12 干净构建（GitHub Actions）

以 **MedyMa/BananaPi-BPI-R4** 为骨架（同一套 `diy-part5.sh` / `diy-part6.sh`、同一个 `patches/` 与 `scripts/`），
只改两处：目标板换成 `DEVICE_bananapi_bpi-r4-poe`，编译后注入厂商 8GB（DDR4 4BG）预装载器。

产物与你现在在跑的 V6/V8 属于同一条线：ImmortalWrt 25.12、内核 6.12、`luci-app-modemband` /
`modemmanager` / `quectel-cm` / `kmod-pcie_mhi` / `kmod-nvme` 等全部沿用原 defconfig。

---

## 一、为什么 8GB 必须靠注入 preloader

上游所有 BPI-R4 设备用的都是 `mt7988-*-comb` 变体（`DRAM_USE_COMB=1`），DDR 只训练 4GB，
U-Boot 回填给内核的也就 4GB。真正生效的开关在 TF-A 的 `DDR4_4BG_MODE`，但 OpenWrt 没有为 BPI-R4 定义
`-4bg` 变体，所以干净构建出来的镜像天生是 4GB。

你之前已经在真机上验证过的最短路径：把厂商 8G SDK 里的预装载器覆盖进 bl2 区。
本次把它做成 CI 的一个步骤（`tools/patch-8g-bl2.py`），三份 blob 已经放在 `tools/bl2/`：

| 文件 | 大小 | 用途 | 来源 |
|---|---:|---|---|
| `preloader8g-sd.bin` | 254,288 | SD 卡 bl2（含 `SDMMC_BOOT` 头） | Sinovoip 8G SDK，md5 `ad4fcbb5263f122055ce2e571a76f849` |
| `preloader8g-emmc.bin` | 180,509 | eMMC（boot0 / emmc-img） | V6 构建产物 |
| `preloader8g-snand.bin` | 197,444 | SPI-NAND（snand-img） | V6 构建产物 |

三份都含 `4BG` 标记，脚本开工前会自检，缺一个就 fail，不会产出「看着成功其实只有 4G」的镜像。

注入位置（对应 `target/linux/mediatek/image/filogic.mk`）：

| 镜像 | 偏移 | 结束边界 |
|---|---|---|
| `*-sdcard.img(.gz)` | 17,408（sdmmc）/ 44 MiB（spim-nand-ubi）/ 51 MiB（emmc） | 6656 KiB / 45 MiB / 52 MiB |
| `*-emmc-img.bin` | 17,408 | 6656 KiB |
| `*-snand-img.bin` | 0 | 2048 KiB |
| `emmc-boot0-8g.bin`（额外生成） | — | 4 MiB 整窗 |

bl2 之外的字节（FIT、内核、rootfs、GPT、U-Boot/BL31）一个都不动。

---

## 二、跑起来（一次配置，之后一键）

1. **Fork** `https://github.com/MedyMa/BananaPi-BPI-R4`（私有 fork 也可以）。
2. 把本目录的三个部分原样拷进 fork 根目录：

```
immortalwrt/mediatek/defconfig-25.12-poe-8g      # 新增（不要覆盖原来的 defconfig-25.12）
immortalwrt/diy-part6-poe.sh                     # 新增（上游 diy-part6.sh 的 PoE 修正版，见预演报告）
tools/patch-8g-bl2.py
tools/bl2/preloader8g-sd.bin
tools/bl2/preloader8g-emmc.bin
tools/bl2/preloader8g-snand.bin
.github/workflows/bpi-r4-poe-8g.yml              # 新增
```

3. fork 的 **Settings → Actions → General → Workflow permissions** 选 **Read and write**（发布 Release 需要）。
4. **Actions → bpi-r4-poe-8g → Run workflow**，`publish` 勾上就是发 Release，不勾只留 artifact（30 天）。
5. 机器 `ubuntu-24.04`，首次约 1.5–3 小时（要编工具链）；之后有 ccache 与 toolchain 缓存，约 40–70 分钟。

---

## 三、产物

`openwrt/bin/targets/mediatek/filogic/` 下，前缀 `immortalwrt-mediatek-filogic-bananapi_bpi_r4-poe-`：

| 文件 | 用途 |
|---|---|
| `…-sdcard.img.gz` | 刷 TF 卡整盘启动（DIP **A=1 B=1**），已经带 8G preloader |
| `…-emmc-img.bin` | 写 eMMC 整盘（`dd` 到 `/dev/mmcblk0`），DIP **A=1 B=0** |
| `emmc-boot0-8g.bin` | eMMC 的 boot0 预装载器（新 eMMC / boot0 被擦时才需要） |
| `…-snand-img.bin` | NAND 安装系统（写 mtd0+mtd1 后 DIP **A=0 B=1**） |
| `…-squashfs-sysupgrade.itb` | LuCI 里 sysupgrade |
| `config.buildinfo`、`SHA256SUMS-8g.txt` | 本次真实生效的配置与校验和 |

---

## 四、刷完必须核这三行

```sh
dmesg | grep -i 'DDR4 4BG\|Detected DRAM size'   # 期望 4BG mode / 8192 MB
free -m                                          # 期望 MemTotal ≈ 8127 MB
ls /dev/nvme0n1                                  # 插了 NVMe 应能看到
```

串口里还应有 `NOTICE: EMI: DDR4 4BG mode`、`DRAM: 8 GiB`。

## 五、5G（RM520N-GL）

- USB / M.2(USB) 形态：`AT+QCFG="usbnet",2` 走 MBIM，`luci-proto-mbim` + `umbim` 已在镜像里。
- PCIe 形态：`kmod-pcie_mhi` + `kmod-mhi-bus` + `kmod-mhi-wwan-mbim` + `kmod-qrtr-mhi` 已在原 defconfig 里，插上就是 `wwan0`（用 `quectel-cm` 或 `luci-proto-qmi`）。
- 这两条都是**沿用你 V6 manifest 里已经存在的包**，不是新增，所以不会引入新的编译风险。

---

## 六、可能翻车的地方（按概率排）

1. **`diy-part5.sh` 的 `exit 1` 硬门**：它要求 `patches/filogic/25.12/*.patch`、`scripts/fix-mihomo-source.sh`、
   `rpcd-mod-router-status` 都在位 —— fork 自 MedyMa 仓库就都齐；如果你把脚本从别处拷来却漏了这些，第一步就会停。
2. **上游漂移**：25.12 分支每天在动，某些 Makefile 的 sed 目标文本变了会打不上。日志里搜 `Failed to apply` 或 `[DIY]` 行。
3. **`kmod-nvme`/`nvme-cli` 的 defconfig 校验**：workflow 里有两道 grep 门（device 必须解析成 poe、kmod-nvme 必须 =y），
   没过会直接失败而不是静默出 4G 镜像。
4. **8G 注入的偏移**：如果上游把 `filogic.mk` 的分区排布改了（比如 64M production 起点变化），
   `patch-8g-bl2.py` 里的 17k/44M/51M 要同步改；脚本会打印每段写入的 sha256，便于比对。

## 七、回滚

BL2 只在上电瞬间由 BootROM 读取，写坏不会变砖：把卡插回读卡器，重刷任意一份原镜像即可。
eMMC 场景同理 —— 重新 `dd` 整盘镜像，或从 SD 卡启动后重写 boot0。

---

## 八、v3 变更（2026.12.01，参照 AndreasCaliban BPI-R4-8P 指南）

| 变更 | 原因 |
|---|---|
| `CONFIG_PACKAGE_mmc-utils=y` | 指南的 eMMC 8G 流程靠 `mmc bootpart enable 1 1 /dev/mmcblk0`；之前镜像里没有 `mmc` 命令，用户拿到 `emmc-boot0-8g.bin` 也切不过去 |
| `CONFIG_PACKAGE_cfdisk=y` | 指南用 `cfdisk /dev/mmcblk0p5` 扩根分区；之前只有 `parted`，没有 cfdisk 的交互界面 |
| `CONFIG_PACKAGE_kmod-fs-f2fs=y` | 镜像里早就有 `mkf2fs`/`f2fsck`，却没有 f2fs 内核模块，格式化完挂不上 |
| mt7996 tx_power 补丁守卫 | 该补丁（Zero-EEPROM 功率修复）ImmortalWrt 25.12 分支**已自带**，之前的差异分析有误；现加守卫：一旦上游移除就自动补回仓库副本，并保证构建不会悄悄丢掉它 |

`diy-part6-poe.sh` 里 `configure` 阶段的硬门已同步加上这三项，缺失时约 7 分钟内失败，不会跑到 5 小时后才红。

## 九、v4 变更（发布格式对齐 openwrt.ai）

- `CONFIG_TARGET_ROOTFS_INITRAMFS=y` → 产出 `*-initramfs-kernel.bin`（首次安装 / 救援 / 写 eMMC）
- `CONFIG_TARGET_ROOTFS_TARGZ=y` → 产出 `*-rootfs.tar.gz`（Docker / LXC 用根文件系统）
- Release 说明改为参考页结构：型号/平台/分支/内核/生成日期表、默认后台与密码、每个文件的用途表、安装步骤、SHA256 清单
- `Organize and Rename Files` 增加产物存在性门禁：缺少 initramfs 或 rootfs.tar.gz 直接失败，不会发出残缺的 Release
- 	ools/patch-bpi-r4-initramfs.py：把 initramfs 改为独立产物 *-initramfs-kernel.bin，并从 SD 镜像配方里移除 12M–44M 的 ppend-image-stage initramfs-recovery.itb | check-size 44m（完整 rootfs 的 recovery itb 约 182MB，会撑爆 20M 的 install 分区），SD 分区偏移与 8G 注入窗口保持不变
- 为什么不能原样开 INITRAMFS：见上一行，原配方在 v4 首轮构建里直接报 	oo big: 194314240 > 46137344 后链式失败
