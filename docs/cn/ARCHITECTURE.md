# 架构

## 工作流

| 工作流 | 构建内容 | 发布产物 |
|---|---|---|
| `build.yml` | openwrt-ppe-nss 的 `ppe-nss` 分支，六个设备组 | `ppe-nss-*`，每次构建生成一个新的 release |
| `lint.yml` | 无 | 在工作流和脚本变更时运行 `actionlint`、`shellcheck` 和 `yamllint` |
| `custom.yml` | 每个 `[build]` issue 构建一个镜像，基于某个 release 的 ImageBuilder | `custom-<issue>-<run>` prerelease，七天后删除 |
| `pages.yml` | 无 | 重新发布 `gh-pages` 上的镜像选择器 |

## build.yml 流水线

```mermaid
flowchart LR
    check --> release --> build --> publish --> prune --> feed
    check --> stats
```

| 任务（Job） | 脚本 | 作用 |
|---|---|---|
| `check` | `scripts/check-updates.sh` | 将两个仓库的 `ppe-nss` 引用解析为提交哈希。定时运行时，如果最新 release 已经记录了这两个提交，则跳过本次构建。Push 和手动触发始终执行构建。 |
| `stats` | `scripts/download-stats.sh` | 更新 `stats` 分支上的下载次数徽章，统计范围包括已被清理的 release。 |
| `release` | | 创建一个草稿（draft）release 并写入发布说明，包括源码提交记录。 |
| `build` | `scripts/prepare-build.sh` | 每个设备组对应一个任务。在解析出的提交处检出源码，配置 feeds、补丁、配置和 overlay，恢复缓存，执行编译，并将 sysupgrade 镜像、`sha256sums-<group>.txt`、`config-<group>.buildinfo`、独立 ImageBuilder `imagebuilder-<group>.tar.zst` 以及 overlay `files-<group>.tar.gz` 上传到草稿 release，同时将其 target 软件包、`profiles.json` 和清单作为工作流 artifact 上传。 |
| `publish` | | 当所有任务均成功后发布该草稿并将其设为 latest。如果任一任务失败，则删除该草稿。 |
| `prune` | `scripts/prune-releases.sh` | 为每个前缀保留最新的 `KEEP` 个 release。 |
| `feed` | `scripts/publish-site.sh` | 将每次构建的 target 软件包（内核、所有 kmod、所有非共享软件包、已签名的 `packages.adb`）推送到 `gh-pages` 的 `<tag>/<group>/`（镜像中的 `997-kmod-feed` uci-defaults 即指向此处），移除已不存在的 release 的 feed，并生成包含 `releases.json` 和 `<tag>/boards.json` 的镜像选择器（`site/`）。 |

## 镜像选择器、自定义镜像与更新

`gh-pages` 即为镜像选择器。`releases.json` 列出所有 release，而 `<tag>/boards.json` 按板型和设备组记录 sysupgrade 镜像、校验和以及镜像的软件包列表。当 `site/` 发生变更时，`pages.yml` 会重新发布镜像选择器。

自定义镜像对应来自 `custom-build.yml` 表单的一个 issue，由镜像选择器负责填写。`custom.yml` 会使用 `scripts/custom-request.py` 对其进行校验，在该 release 的 ImageBuilder 中结合该 release 的 overlay 文件执行 `make image`，将生成镜像附带到 `custom-<issue>` prerelease 上，在 issue 下回复并关闭该 issue。每日定时任务会删除超过七天的自定义 prerelease。

每个镜像都包含 `/etc/ppe-release`（记录 tag、group、site 和 repository）。`ppe-update` 会读取 `releases.json` 和 `boards.json`，刷写其板型和设备组对应的最新镜像（自动更新会选择发布时长已达到其延迟阈值的最新镜像），并在重启后重新安装 `/etc/apk/world` 中新镜像所缺失的软件包。在刷写前，它会在一个空的 apk root 中针对新 release 的 feed 解析这些软件包，如果有软件包无法安装则中止；重启后，仍然安装失败的软件包会继续列在 `/etc/ppe-update/packages` 及 LuCI 页面上，其余软件包则会完成安装。`/lib/upgrade/keep-apk-conffiles.sh` 会将软件包在运行时创建的配置文件（例如 tailscale 的状态文件）加入 sysupgrade 备份中，否则备份仅包含 apk 记录了校验和的文件。

## 设计选择

- **全有或全无（All or nothing）。** 单个 release 包含所有板型。如果仅有一个设备组失败而发布部分 release，会让用户误以为“该板型不受支持”，因此只要任一任务失败就会丢弃整个草稿。
- **单个镜像同时包含两代固件线。** 镜像内置 NSS 固件 12.5 和 11.4，默认以 12.5 启动；`nss-wifi.general.firmware` 会在启用 802.11s mesh 时选择 11.4。
- **按内存容量分组。** ath11k 内存配置文件在编译时针对整个镜像固定，因此只有内存容量相同的板型才能共享同一次构建。
- **可复现的输入。** `SOURCE_DATE_EPOCH` 取自检出源码的提交时间，并固定 `TZ=UTC`、`LC_ALL=C` 以及 kbuild 用户名和主机名。镜像跟踪分支最新提交，因此每次构建都会固定一个提交，而下一次构建会继续前进。
- **缓存。** 已校验的源码下载和 ccache 会在多次运行之间保留（参见 [CUSTOMIZE.md](CUSTOMIZE.md#caches)）。构建目录本身从不缓存。
- **使用脚本而非内联 shell。** 逻辑集中在 `scripts/` 目录中，统一使用 `set -euo pipefail` 和 `scripts/lib/log.sh`，便于本地运行与检查。

## 测试

`scripts/tests/prune-releases.test.sh` 覆盖负责删除 release 的 `prune-releases.sh`。`check-updates.sh` 会打印其决策并在输入无效时失败。其余部分负责驱动 `make`，由 lint 工作流覆盖检查。
