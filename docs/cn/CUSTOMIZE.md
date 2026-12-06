# 自定义构建

一次构建由以下三部分决定：

- [`.github/workflows/build.yml`](../../.github/workflows/build.yml) 中的 `env:` 代码块与构建矩阵（matrix）；
- 共享配置 [`devices/common/config`](../../devices/common/config) 以及每个板型设备组各自的一份配置；
- `devices/` 与 `patches/` 目录下的 overlay 文件与补丁。

## 构建参数

```yaml
env:
  UPSTREAM_REPO: JuliusBairaktaris/openwrt-ppe-nss   # OpenWrt source tree
  UPSTREAM_REF: ppe-nss                               # branch, tag or SHA
  NSS_REPO: JuliusBairaktaris/nss-packages            # nss-firmware feed
  NSS_REF: ppe-nss
  VARIANT: ppe-nss                                    # selects files.<variant> and patches/*/<variant>
  RELEASE_PREFIX: ppe-nss                             # tag = <prefix>-<timestamp>-<run id>
  KEEP: "3"                                           # newest releases kept per prefix
  FEEDS: |
    src-git nss https://github.com/JuliusBairaktaris/nss-packages.git;ppe-nss
    src-git luci https://github.com/JuliusBairaktaris/luci.git;luci-app-ppe-qos
```

`FEEDS` 中的每一行都会被添加到 `feeds.conf`。如果某行与已有 feed 同名，则会替换该已有 feed——这正是带有 `luci-app-qca-ppe-qos` 的 luci fork 替代默认 luci feed 的方式。新增 feed 并不会整包编入：只有配置中选中的软件包才会被编译。

## 设备组

`build` 任务会构建每一个设备组：

```yaml
    strategy:
      matrix:
        device: [xiaomi_ax3600, ipq807x-1g, ipq807x-512m, ipq807x-256m, ipq807x-6m-kernel, ipq60xx-1g, ipq60xx-512m]
```

一个设备组对应一个 `devices/<group>/` 目录。板型只有在共享同一 subtarget 与相同 RAM 容量时才会编入同一设备组，因为 ath11k 内存配置文件在编译时针对整个镜像固定。subtarget 在每个设备组的配置中设置，因此 IPQ807x 和 IPQ60xx 设备组可以并行构建。

要新增一款板型，只需向其对应设备组的配置中添加一行：

```
CONFIG_TARGET_DEVICE_qualcommax_<subtarget>_DEVICE_<board>=y
```

`CONFIG_TARGET_PER_DEVICE_ROOTFS=y` 会使每个镜像仅保留其自身板型所需的软件包。

## 配置文件

`scripts/prepare-build.sh` 按顺序拼接 `devices/common/config`、`devices/<group>/config` 以及（若设置了）`CONFIG_FRAGMENT` 文件；若同一个配置项被设置了两次，以后出现的文件为准。随后运行 `make defconfig` 并检查所有设置为 `y` 的配置项是否依然保持启用。Kconfig 会在依赖不满足时静默丢弃配置项，因此若出现配置项缺失，构建就会直接失败。

若要修改配置，请在真实的源码检出目录中编辑并导出差异：

```sh
git clone --branch ppe-nss https://github.com/JuliusBairaktaris/openwrt-ppe-nss openwrt
cat devices/common/config devices/xiaomi_ax3600/config > openwrt/.config
cd openwrt && make menuconfig
./scripts/diffconfig.sh > /tmp/delta.config
```

然后将差异拆分到 `devices/common/config` 和各设备组配置中。不要在共享配置中关闭某款板型的硬件支持：`DEVICE_PACKAGES` 会拉取各板型的 ath10k 固件、USB 和 10G PHY 支持，具备相应硬件的板型需要这些组件。

## 路由组播（Routed multicast）

网桥内的组播通过 switchdev 卸载，无需额外软件包。路由组播（来自 WAN 的 IPTV）需要一个填充内核组播路由表的守护进程，当前镜像默认未包含该组件。可在 `devices/common/config` 中添加 `CONFIG_PACKAGE_igmpproxy=y`（或 `smcroute`），并通过 overlay 文件提供你自己的 `/etc/config/igmpproxy`。内核组播路由选项已默认开启。

## Overlay 文件

共有四个层级的文件会依次复制到镜像中，后者覆盖前者：

1. `devices/common/files/`：所有镜像
2. `devices/common/files.<variant>/`：该 variant 的所有镜像
3. `devices/<group>/files/`：单个设备组
4. `devices/<group>/files.<variant>/`：单个设备组、单个 variant

目录路径会原样保留。`etc/uci-defaults/*` 脚本会在首次启动以及每次 sysupgrade 后运行一次；编写时应注意不要覆盖用户已修改的设置。`etc/rc.local` 会在每次启动时运行。

## 补丁

- `patches/feeds/<variant>/<feed>/*.patch` 会在 `feeds update` 之后应用到对应的 feed。`ppe-nss` 下的补丁会将 `sqm-scripts` 指向包含 `hw_ppe.qos` 的 fork。
- `patches/tree/<variant>/*.patch` 会应用到 OpenWrt 源码树，用于携带尚未合入当前构建分支的修复。已应用的补丁会自动跳过；无法应用的补丁会导致构建失败。

## 定时任务与触发器

```yaml
on:
  schedule:
    - cron: "0 1 * * *"
```

每日定时构建仅在任一仓库的 `ppe-nss` 提交与最新 release 记录的提交不同时才会执行构建。向 `devices/`、`patches/`、`scripts/prepare-build.sh` 或工作流推送代码，以及手动触发构建，总是会执行构建。若只需手动构建，请移除 `schedule:` 代码块。

## 缓存

共有两个 GitHub Actions 缓存用于加速构建：

- `dl-*` 保存已校验的源码下载包，防止因镜像源卡顿导致构建失败。删除 `dl-` 缓存项即可重新开始下载。
- `ccache-<variant>-<toolchain hash>-*` 保存编译器缓存。其缓存键覆盖所有工具链输入，因此工具链变更后会自动从空缓存重新开始。
