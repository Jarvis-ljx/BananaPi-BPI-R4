# LuCI "Status -> Topology" page, from https://github.com/d1-m4ss/topologifi
#
# Upstream ships no OpenWrt package recipe at all: the Rust binary and the
# LuCI files are published as prebuilt packages in its own signed feed
# (https://d1-m4ss.github.io/topologifi). Building it in-tree would pull the
# Rust toolchain and a from-source LLVM into every image build, so we repack
# the aarch64 opkg payload instead. The binary is statically linked, the
# ipk is pinned by SHA256, so the result is reproducible and offline after
# the download step.

include $(TOPDIR)/rules.mk

PKG_NAME:=luci-app-topologifi
PKG_VERSION:=1.2.4
PKG_RELEASE:=1

PKG_SOURCE:=luci-app-topologifi_1.2.4-r1_aarch64_cortex-a53.ipk
PKG_SOURCE_URL:=https://d1-m4ss.github.io/topologifi/opkg/aarch64_cortex-a53
PKG_HASH:=75f8df2c6d0d154674c688f43b298319d2e5cd54b6397251fe85eced679435e8

PKG_LICENSE:=Apache-2.0
PKG_MAINTAINER:=d1-m4ss

include $(INCLUDE_DIR)/package.mk

define Package/luci-app-topologifi
  SECTION:=luci
  CATEGORY:=LuCI
  SUBMENU:=3. Applications
  TITLE:=Live network topology page for LuCI
  DEPENDS:=+luci-base +rpcd
  URL:=https://github.com/d1-m4ss/topologifi
endef

define Package/luci-app-topologifi/description
  Adds Status -> Topology: interfaces, bridges, VLANs and wireless peers
  drawn as a live graph. Nothing runs in the background, the rpcd helper
  only works while the page is open.
endef

# The opkg archive is a plain tar holding ./data.tar.gz; the payload is
# <prefix>/usr/libexec/rpcd/topologifi plus the LuCI assets.
define Build/Prepare
	mkdir -p $(PKG_BUILD_DIR)/payload
	$(TAR) -xzf $(DL_DIR)/$(PKG_SOURCE) -C $(PKG_BUILD_DIR)
	$(TAR) -xzf $(PKG_BUILD_DIR)/data.tar.gz -C $(PKG_BUILD_DIR)/payload
endef

define Build/Compile
endef

define Package/luci-app-topologifi/install
	$(INSTALL_DIR) $(1)/usr/libexec/rpcd
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/payload/usr/libexec/rpcd/topologifi $(1)/usr/libexec/rpcd/topologifi

	$(INSTALL_DIR) $(1)/www/luci-static/resources/view
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/payload/www/luci-static/resources/view/topologifi.js $(1)/www/luci-static/resources/view/topologifi.js

	$(INSTALL_DIR) $(1)/www/luci-static/resources/topologifi
	$(CP) $(PKG_BUILD_DIR)/payload/www/luci-static/resources/topologifi/* $(1)/www/luci-static/resources/topologifi/

	$(INSTALL_DIR) $(1)/usr/share/luci/menu.d
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/payload/usr/share/luci/menu.d/luci-app-topologifi.json $(1)/usr/share/luci/menu.d/luci-app-topologifi.json

	$(INSTALL_DIR) $(1)/usr/share/rpcd/acl.d
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/payload/usr/share/rpcd/acl.d/luci-app-topologifi.json $(1)/usr/share/rpcd/acl.d/luci-app-topologifi.json

	$(INSTALL_DIR) $(1)/lib/upgrade/keep.d
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/payload/lib/upgrade/keep.d/luci-app-topologifi $(1)/lib/upgrade/keep.d/luci-app-topologifi

	$(INSTALL_DIR) $(1)/usr/share/licenses/luci-app-topologifi
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/payload/usr/share/licenses/luci-app-topologifi/LICENSE $(1)/usr/share/licenses/luci-app-topologifi/LICENSE
	$(INSTALL_DATA) $(PKG_BUILD_DIR)/payload/usr/share/licenses/luci-app-topologifi/NOTICE $(1)/usr/share/licenses/luci-app-topologifi/NOTICE
endef

$(eval $(call BuildPackage,luci-app-topologifi))
