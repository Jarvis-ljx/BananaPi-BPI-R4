#!/bin/sh
# Rebase the vendor wireless driver and the MTK network datapath patches onto
# the firmware revision that is currently proven on the board:
#   3bda8cd5e751  "kernel: upgrade the MT7988 vendor target to Linux 6.12.117"
#   (ImmortalWrt 25.12-SNAPSHOT r6-g3bda8cd, kernel 6.12.117)
#
# The reference board runs exactly that build with working ra0/rai0/rax0 and a
# WAN interface that obtains its lease from the upstream router, so the driver
# stack and the PPE/DSA/HNAT patch set are rolled back to it while the image
# framework (6.12.118 kernel, SD recovery layout, LuCI menus) stays current.
set -e

BASE_SHA=3bda8cd5e751a651ef4a71a6077eeb90b315f088
BASE_SHORT=3bda8cd
# 上一张成功出包的源码树（release 2026.12.09-…-94c3b77）。
TREE_SHA=94c3b772c1085bccd33dfe9cde47131551b7f177
TREE_SHORT=94c3b77

[ -d .git ] || { echo "[pin] not a git work tree" >&2; exit 1; }
[ -f package/mtk/drivers/mt_wifi7/Makefile ] || {
	echo "[pin] vendor wifi tree missing" >&2
	exit 1
}

if [ "$(sed -n 's/^PKG_RELEASE:=//p' package/mtk/drivers/mt_wifi7/Makefile | head -n 1)" = "14" ] && \
   [ ! -f "target/linux/mediatek/patches-6.12/9999999999999999999999-mt7530-restore-vlan0-for-unaware-bridges.patch" ]; then
	echo "[pin] already on ${BASE_SHORT}"
	exit 0
fi

if ! git cat-file -e "${BASE_SHA}^{commit}" 2>/dev/null; then
	echo "[pin] fetching ${BASE_SHORT}"
	git fetch --filter=blob:none --depth=1 origin "$BASE_SHA" >/dev/null 2>&1
fi

echo "[pin] restoring the vendor wireless tree from ${BASE_SHORT}"
for dir in package/mtk/drivers package/kernel/mtk_npu; do
	rm -rf "$dir"
	git checkout "$BASE_SHA" -- "$dir"
done

# 上游 main 在 94c3b77 之后继续前进：be14-ucg 升到 r35 并依赖树内并不存在的虚拟包
# be14-wext-identity-abi2-lifetime，直接让 package/install 失败。把无线用户态两件
# 固定回上一张成功出包的组合（mtwifi-cfg r32 + be14-ucg r31）。
if ! git cat-file -e "${TREE_SHA}^{commit}" 2>/dev/null; then
	echo "[pin] fetching ${TREE_SHORT} for the wireless userland"
	git fetch --filter=blob:none --depth=1 origin "$TREE_SHA" >/dev/null 2>&1
fi

echo "[pin] restoring the wireless userland from ${TREE_SHORT}"
for dir in package/mtk/applications/mtwifi-cfg package/mtk/applications/be14-ucg; do
	[ -d "$dir" ] || continue
	rm -rf "$dir"
	git checkout "$TREE_SHA" -- "$dir"
done

# Network datapath patches that appeared after the baseline: dropping them
# restores the PPE/DSA/HNAT behaviour the reference board boots with.
# package/kernel/mtk_npu is rolled back with them because the newer NPU tree
# embeds struct flow_offload_vlan_stack, which only the dropped patch defines.
for patch in \
	99999999999999999999-mtk-hnat-preserve-bridge-wifi-forwarding.patch \
	9999999999999999999999-mt7530-restore-vlan0-for-unaware-bridges.patch \
	9999999999999999999999-mtk-eth-01-retain-rx-allocation-failure-cleanup.patch \
	9999999999999999999999-mtk-eth-02-protect-short-tx-fragments-on-all-netsys.patch \
	9999999999999999999999-mtk-eth-03-bound-native-shaper-queues.patch \
	9999999999999999999999-mtk-eth-04-clean-partial-rx-rings-and-pool-mappings.patch \
	9999999999999999999999-mtk-eth-05-clean-zero-low-dma.patch \
	9999999999999999999999-mtk-eth-06-fix-rss-dim-and-netsys-recovery.patch \
	9999999999999999999999-mtk-eth-honor-eee-settings.patch \
	9999999999999999999999-mtk-hnat-offload-stacked-vlans.patch \
	9999999999999999999999-mtk-hnat-preserve-extdev-vlan-tags.patch \
	99999999999999999999999-mtk-hnat-02-scope-pppoe-retirement.patch \
	99999999999999999999999-mtk-hnat-03-preserve-ppe-accounting.patch \
	; do
	rm -f "target/linux/mediatek/patches-6.12/$patch"
done

echo "[pin] mt_wifi7 release:$(sed -n 's/^PKG_RELEASE:=//p' package/mtk/drivers/mt_wifi7/Makefile | head -n 1)" \
	"mt_wifi_osal:$(sed -n 's/^PKG_RELEASE:=//p' package/mtk/drivers/mt_wifi_osal/Makefile | head -n 1)" \
	"mt_wifi_cmn:$(sed -n 's/^PKG_RELEASE:=//p' package/mtk/drivers/mt_wifi_cmn/Makefile | head -n 1)" \
	"mt_hwifi:$(sed -n 's/^PKG_RELEASE:=//p' package/mtk/drivers/mt_hwifi/Makefile | head -n 1)" \
	"mtwifi-cfg:$(sed -n 's/^PKG_RELEASE:=//p' package/mtk/applications/mtwifi-cfg/Makefile | head -n 1)" \
	"be14-ucg:$(sed -n 's/^PKG_RELEASE:=//p' package/mtk/applications/be14-ucg/Makefile | head -n 1)"
echo "[pin] remaining mtk-eth/mtk-hnat/mt7530 patches:$(ls target/linux/mediatek/patches-6.12 | grep -c -E 'mtk-eth|mtk-hnat|mt7530' || true)"
