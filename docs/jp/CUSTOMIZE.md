# ビルドのカスタマイズ

ビルドは以下の 3 つによって構成されます。

- [`.github/workflows/build.yml`](../../.github/workflows/build.yml) 内の `env:` ブロックとマトリックス（matrix）
- 共通設定 [`devices/common/config`](../../devices/common/config) とボードグループごとの設定
- `devices/` および `patches/` 配下のオーバーレイファイルとパッチ

## ビルドパラメータ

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

`FEEDS` の各行は `feeds.conf` に追加されます。既存のフィードと同じ名前の行を指定すると既存のフィードが置き換わり、これによって `luci-app-qca-ppe-qos` を含む luci フォークがデフォルトの luci フィードの代わりに使用されます。新しいフィードは全体がバンドルされるわけではなく、設定で選択されたパッケージのみがビルドされます。

## グループ

`build` ジョブはすべてのグループをビルドします。

```yaml
    strategy:
      matrix:
        device: [xiaomi_ax3600, ipq807x-1g, ipq807x-512m, ipq807x-256m, ipq807x-6m-kernel, ipq60xx-1g, ipq60xx-512m]
```

1 つのグループが 1 つの `devices/<group>/` ディレクトリに対応します。ath11k のメモリプロファイルはイメージ全体に対してビルド時に固定されるため、サブターゲットと RAM 容量が一致するボード同士のみが同じグループを共有できます。サブターゲットは各グループの設定で指定されるため、IPQ807x と IPQ60xx のグループは並行してビルドされます。

ボードを追加するには、該当するグループの設定に 1 行追加します。

```
CONFIG_TARGET_DEVICE_qualcommax_<subtarget>_DEVICE_<board>=y
```

`CONFIG_TARGET_PER_DEVICE_ROOTFS=y` により、各イメージには自身のボード用のパッケージのみが含まれます。

## 設定（config）

`scripts/prepare-build.sh` は `devices/common/config`、`devices/<group>/config`、および設定されている場合は `CONFIG_FRAGMENT` ファイルをこの順に連結します。同じシンボルが 2 回設定された場合は後のファイルが優先されます。その後 `make defconfig` を実行し、`y` に設定されたすべてのシンボルが引き続き有効であることを検証します。Kconfig は依存関係が満たされないシンボルを警告なしに削除するため、不足があるとビルドは失敗します。

設定を変更するには、実際のチェックアウト環境で編集してから差分を抽出します。

```sh
git clone --branch ppe-nss https://github.com/JuliusBairaktaris/openwrt-ppe-nss openwrt
cat devices/common/config devices/xiaomi_ax3600/config > openwrt/.config
cd openwrt && make menuconfig
./scripts/diffconfig.sh > /tmp/delta.config
```

その後、差分を `devices/common/config` とグループ設定に振り分けます。共通設定で特定ボードのハードウェアを無効にしないでください。`DEVICE_PACKAGES` が各ボードの ath10k ファームウェア、USB、10G PHY サポートを取り込むため、該当ハードウェアを持つボードではそれらが必要になります。

## ルーティングマルチキャスト

ブリッジ内のマルチキャストは追加パッケージなしで switchdev によりオフロードされます。ルーティングマルチキャスト（WAN からの IPTV）にはカーネルのマルチキャストルーティングテーブルを埋めるデーモンが必要であり、イメージには含まれていません。`devices/common/config` に `CONFIG_PACKAGE_igmpproxy=y`（または `smcroute`）を追加し、オーバーレイファイルとして独自の `/etc/config/igmpproxy` を同梱してください。カーネルのマルチキャストルーティングオプションはすでに有効化されています。

## オーバーレイファイル

4 つのレイヤーが順にイメージへコピーされ、後のものが優先されます。

1. `devices/common/files/`：すべてのイメージ
2. `devices/common/files.<variant>/`：該当バリアントのすべてのイメージ
3. `devices/<group>/files/`：特定の 1 グループ
4. `devices/<group>/files.<variant>/`：特定の 1 グループ・1 バリアント

ディレクトリパスはそのまま維持されます。`etc/uci-defaults/*` スクリプトは初回起動時および各 sysupgrade 後に 1 度実行されるため、ユーザーが変更した設定を上書きしないように記述してください。`etc/rc.local` は起動ごとに実行されます。

## パッチ

- `patches/feeds/<variant>/<feed>/*.patch` は `feeds update` の後にフィードへ適用されます。`ppe-nss` 用のパッチは、`sqm-scripts` を `hw_ppe.qos` を含むフォークへ向けます。
- `patches/tree/<variant>/*.patch` は OpenWrt ツリーに適用されます。ビルド対象のブランチにまだ取り込まれていない修正が含まれます。すでに適用済みのパッチはスキップされ、適用できないパッチがあるとビルドは失敗します。

## スケジュールとトリガー

```yaml
on:
  schedule:
    - cron: "0 1 * * *"
```

日次実行では、いずれかのリポジトリの `ppe-nss` コミットが最新リリースに記録されているものと異なる場合にのみビルドを行います。`devices/`、`patches/`、`scripts/prepare-build.sh` またはワークフローへのプッシュ、および手動実行では常にビルドが行われます。手動ビルドのみにする場合は `schedule:` ブロックを削除してください。

## キャッシュ

ビルドを高速化するため、2 つの GitHub Actions キャッシュを使用しています。

- `dl-*` は検証済みのソースダウンロードを保持し、ミラーの停滞によるビルド失敗を防ぎます。最初からやり直す場合は `dl-` エントリを削除してください。
- `ccache-<variant>-<toolchain hash>-*` はコンパイラキャッシュを保持します。キーにはツールチェインのすべての入力が含まれているため、ツールチェインが変更されると空のキャッシュから開始されます。
