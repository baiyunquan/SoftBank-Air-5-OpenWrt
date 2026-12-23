# CKB01 独立同期 — 2026-12-22

## 独立開発方針

本リポジトリは `JuliusBairaktaris/Qualcommax_NSS_Builder`（Linux 7.3 へ移行済み）から独立しました。ローカルの `upstream` リモートを削除済みで、GitHub 上のフォーク関係は GitHub Support の `Detach a fork` により履歴と URL を保持したまま解除します。今後は公式 `openwrt/openwrt main`（SNAPSHOT、Linux 6.18.x）を追従し、`baiyunquan/openwrt` で NSS オーバーレイを独自に保守します。

## ソースリビジョン

- OpenWrt main (SNAPSHOT)：`openwrt/openwrt@4c9b8b49c42ae9b2dcef17f2372be1cea24548ab`（Linux `6.18.68`、`LINUX_KERNEL_HASH-6.18.68 = 9d7f704852de64d324b3583de3c639762895dfb4a00ef788a7109ac6591e340b`）。
- 旧ベース（保持）：`baiyunquan/openwrt@1176727b99d22dfca5ac3700c057e32948757673`（ブランチ `ckb01-nss-main-20261202`、Linux `6.18.64`）。
- 新マージブランチ：`baiyunquan/openwrt@980082901e8f52c097d6a5c37e755010f2e46a4e`（ブランチ `ckb01-nss-main-20261222`、マージコミット `a91f1b983b`、`e137ec2849` で `pending-6.18/{652-ppp,653-pppoe}` と `mac80211/nss-wifi/912` を更新、`980082901e` で `uclient-2026.12.14` に取り込み済みの旧 HTTP ヘッダーパッチ 2 件を削除）。
- NSS パッケージフィード：`JuliusBairaktaris/nss-packages@1f60d7e9409930bbd298eae1831c5b76d21eb1d2`（固定 SHA）。
- `mac80211`：`PKG_SOURCE_VERSION:=7.2`、`PKG_RELEASE` が `20 -> 23` に更新。`patches/nss-wifi/*` は変更不要。
- ビルド済みツールチェイン：公式 OpenWrt snapshot GCC 15.3.0 / musl。`scripts/ckb01-toolchain.py` は同一ディレクトリの `sha256sums` を動的に参照して検証し、フォールバック値を `fc7c717bc1452da5fb757a1abbb3a8f325df133209860bc2e5f6920a664a11e1` に更新しました。

## マージ判断と厳選 `nss-wifi-drv` 修正

- `qca_edma` / `qca_ppe` ドライバ・ヘッダ：`ppe-nss/ppe-nss` から 6.18 互換ガード付きの統合済みファイルと `soc/qcom/` ヘッダを採用し、`openwrt/main` の 60 コミット（仮想ポート / fraglist-GRO）との曖昧な手動マージを回避しました。`65ce246be4` は既存ベース（`3cdac6febc`）に含まれています。
- `package/base-files/files/sbin/sysupgrade`：NSS 側の `network shutdown/restart` と `main` の `ubus -S` exit-10 判定の両方を保持。
- `target/linux/qualcommax/patches-6.18/0956-net-dsa-qca8k-support-the-qca-etype-tagging-protocol.patch`：`pending-6.18/968-01..18`（`qca-8021q`）と対になる版を維持（Linux 6.18.68 + `714-02` へ `--fuzz=0`・+4 行オフセットで適用）。
- 厳選 cherry-pick した 2026-12 `nss-wifi-drv` 修正（7 件、適用順）：
  1. `68d2d3c4bb`（`6696ce6e19`）：不要な port-arming work item を削除
  2. `b73858c7c8`（`746fa751ab`）：NSS core 0 のみ駆動するよう強制
  3. `166f42b73f`（`7a4438d592`）：`npu_cpr` 電源ドメイン経由で NPU rail を投票（`0177` の `power-domains = <&npu_cpr 0>` と一致）
  4. `674a674284`（`1207f6c755`）：ファームウェアカウンタを conntrack に加算
  5. `902efd1e9d`（`04c84a874c`）：ルール破棄時の最終レコードを conntrack に加算
  6. `0c3c9b3051`（`f58a6998eb`）：VLAN ポート経由のブリッジ接続を維持
  7. `23b3616607`（`cb5af3d440`）：ポート離脱時にブリッジルールを取り下げ
- 明示的にスキップ：`e5654ef964`（公式 `main` の `firewall4` は `2026-11-12` `dab12e76` のため未対応。`/usr/share/nss-wifi/flowtable.sh` と `95-ckb01-nss-flowtable` を保持）および `07f3a89014`（`tag_8021q` 大規模改修）。

## パッチ更新と重複整理

- `0001-qualcommax-add-oppo-ckb01.patch`：`Base:` を `980082901e8f52c097d6a5c37e755010f2e46a4e` に更新し、`ipq807x.mk` / `config-default` の行番号を調整。
- `0002-qualcommax-enable-ckb01-ath11k.patch`：`ipq807x.mk` の行番号を調整。
- `0003-qualcommax-ckb01-sdx55.patch`（`950`）および `0006-qualcommax-ckb01-mhi-diagnostics.patch`（`951`）：Linux `6.18.68` + `backport-6.18/{908-2,908-3,935}` + `pending-6.18/{790,936}` に対して `--fuzz=0`・オフセット 0 で再生成（`6.18.68` の `mhi_pdev->no_m3 = info->no_m3;` に対応）。
- `0011-nss-wifi-drv-rmnet-redir.patch`：`nss_drv.h` と `nss_flow.c` の行番号を調整（`437 -> 455`）。
- `0012-qualcommax-ckb01-dae-socket-bpf.patch`：**重複削除**（公式 `qualcommax/config-6.18` で既定有効な `CONFIG_BLK_DEV_LOOP=y` を削除し、`BPF_STREAM_PARSER`、`NETKIT`、`NET_SOCK_MSG` のみ保持）。
- `0005`、`0009`、`0010`、`0013`：変更なし、`--fuzz=0` で検証済み。
