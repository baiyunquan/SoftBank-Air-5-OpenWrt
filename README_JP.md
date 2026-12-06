# SoftBank Air 5 / OPPO CKB01 OpenWrt

※ この日本語版は GPT を使用して翻訳しています。[中文](README.md) · [日本語](README_JP.md) · [English](README_EN.md)

このリポジトリでは、SoftBank Air ターミナル5（OPPO CKB01）向けの OpenWrt を開発しています。シリアルレスの一時全体 FAT16 USB 起動、デュアルパーティション永続ルート（`boot+root`）USB 起動、および SDX55 純正イメージ更新機構を利用したスティックレス RAM 起動に対応しています。2026-12-06 に実機でもスティックレス起動を確認済みです。

## GitHub Actions でのビルド

- ソースは OpenWrt main と Qualcomm-NSS をマージしたコミット `1176727b99d22dfca5ac3700c057e32948757673` に固定しています。
- Linux 6.18.64 と公式 OpenWrt の GCC 15.3.0 ツールチェーンを使用します。ダウンロード済みのソース、ホストツール、コンパイルキャッシュを再利用します。
- 成果物と Release 公開ファイル：
  - `openwrt-qualcommax-ipq807x-oppo_ckb01-initramfs-uImage.itb`：単体 initramfs FIT イメージ。
  - `air5-ckb01-usb.img.gz`：`AIR5BOOT` / `AIR5ROOT` を備えた永続ルート版（`boot+root`）USB ディスクイメージ。
  - `air5-ckb01-usb-default.img.gz`：256 MiB 全体 FAT16 Superfloppy 一時 RAM 起動イメージ（MBR/GPT パーティション無し；シリアル接続なしで初回起動し、SPI の `hook_image` 設定や SDX55 バックアップ更新を行う用途）。
- FIT、initramfs、USB イメージ、事前検査の問題は警告として記録し、取得できた元の ITB、IMG、ログをアップロードします。コンパイルの失敗は別途報告します。

## 現在のプレリリースでの対応状況

- LAN1 は DHCP で接続する WAN ポートです。LAN2 と 2.4 GHz / 5 GHz の Wi-Fi は LAN に接続され、管理アドレスは `192.168.5.1` です。
- 実機の ART から校正データを読み込みます。標準の ath11k でデュアルバンド AP を動かし、前面 LED の状態も管理します。
- CKB01 専用の MHI 14 スロット構成、GICv2m による MSI ルーティング、QMI / QRTR、モデム管理ネットワークに対応しています。USB から起動した OpenWrt と SDX55 の間で通信を確認しています。
- 起動時に PCIe DIAG を有効にします。EFS の読み取り、純正のコマンド／ファイルプロキシ、繰り返し利用できる ADB 管理機能、さらに `uboot-envtools`（`0:appsblenv` 自動設定）を組み込んでいます。
- SDX55 には中国の大手通信事業者 3 社向けの設定があり、中国聯通向けの CU プロファイルも含まれています。

## 現在の課題

- モデムのサービスプロバイダーロックにより、中国の通信事業者の SIM ではネットワークに登録できていません。SoftBank SIM は認識でき、情報も読み取れます。手元のカードは中国本土でローミングできないため、ネットワーク登録は未確認です。
- SIM ロックの解除とは別に、周波数帯の制限が残っています。

## 使い方

- **シリアルレス初回起動・`boot+root` 有効化・SDX55 スティックレス導入**：Releases から `air5-ckb01-usb-default.img.gz` を入手し、[シリアルレス一時 USB 起動・SPI での `boot+root` 有効化・SDX55 スティックレス導入手順](docs/jp/persistence.md)に従って `dd` で USB デバイス全体 `/dev/sdX` へ書き込み起動します。起動後に `0:appsblenv`（`hook_image`）を設定して `air5-ckb01-usb.img.gz` を使えるようにし、`/root/backup-itb/install.sh` で SDX55 内部 ITB をフォールバックとして置き換えます。
- **シリアルコンソール手順**：[USB イメージと起動手順](docs/jp/USB_BringUp.md) または [シリアルコンソール自動入口ツール](docs/jp/SERIAL_BOOT.md) を利用して U-Boot から `hook_image` を設定できます。

## ドキュメント

3 言語のドキュメントを同じファイル名で [中文 (`docs/cn/`)](docs/cn/) · [日本語 (`docs/jp/`)](docs/jp/) · [English (`docs/en/`)](docs/en/) に整理しています：

- シリアルレス一時 USB・SPI `boot+root`・SDX55 スティックレス手順：[中文](docs/cn/persistence.md) · [日本語](docs/jp/persistence.md) · [English](docs/en/persistence.md)
- SDX55 NAND デュアル LUN 永続化 OpenWrt（ルート A）：[中文](docs/cn/persistence_op_in_sdx55.md) · [日本語](docs/jp/persistence_op_in_sdx55.md) · [English](docs/en/persistence_op_in_sdx55.md)
- USB 起動とデュアルパーティション構成：[中文](docs/cn/CKB01_USB_BRINGUP.md) · [日本語](docs/jp/CKB01_USB_BRINGUP.md) · [English](docs/en/CKB01_USB_BRINGUP.md)
- シリアルからの U-Boot USB 起動：[中文](docs/cn/USB_BringUp.md) · [日本語](docs/jp/USB_BringUp.md) · [English](docs/en/USB_BringUp.md)
- シリアル自動入口スクリプト：[中文](docs/cn/SERIAL_BOOT.md) · [日本語](docs/jp/SERIAL_BOOT.md) · [English](docs/en/SERIAL_BOOT.md)
- デフォルト全体 FAT16 イメージ説明：[中文](docs/cn/CKB01_USB_DEFAULT_IMAGE.md) · [日本語](docs/jp/CKB01_USB_DEFAULT_IMAGE.md) · [English](docs/en/CKB01_USB_DEFAULT_IMAGE.md)
- Wi-Fi と ART：[中文](docs/cn/CKB01_WIFI_PORTING.md) · [日本語](docs/jp/CKB01_WIFI_PORTING.md) · [English](docs/en/CKB01_WIFI_PORTING.md)
- SDX55 の対応状況：[中文](docs/cn/CKB01_SDX55_PORTING.md) · [日本語](docs/jp/CKB01_SDX55_PORTING.md) · [English](docs/en/CKB01_SDX55_PORTING.md)
- SDX55 ウォッチドッグと USB デバッグ実験：[中文](docs/cn/sdx55-boot-guard/README.md) · [日本語](docs/jp/sdx55-boot-guard/README.md) · [English](docs/en/sdx55-boot-guard/README.md)
- MHI の構成と MSI：[中文](docs/cn/CKB01_MHI_MAINLINE.md) · [日本語](docs/jp/CKB01_MHI_MAINLINE.md) · [English](docs/en/CKB01_MHI_MAINLINE.md)
- PCIe DIAG / EFS：[中文](docs/cn/CKB01_DIAG_EFS.md) · [日本語](docs/jp/CKB01_DIAG_EFS.md) · [English](docs/en/CKB01_DIAG_EFS.md)
- 純正の管理機能 / ADB：[中文](docs/cn/CKB01_OEM_MANAGEMENT.md) · [日本語](docs/jp/CKB01_OEM_MANAGEMENT.md) · [English](docs/en/CKB01_OEM_MANAGEMENT.md)
- LED の点灯条件：[中文](docs/cn/CKB01_LEDS.md) · [日本語](docs/jp/CKB01_LEDS.md) · [English](docs/en/CKB01_LEDS.md)
- アーキテクチャとカスタマイズ：[Architecture](docs/jp/ARCHITECTURE.md) · [Customize](docs/jp/CUSTOMIZE.md) · [上流同期記録](docs/jp/CKB01_UPSTREAM_SYNC.md)

## 出典

ビルドの仕組みは [Qualcommax_NSS_Builder](https://github.com/JuliusBairaktaris/Qualcommax_NSS_Builder) に由来し、システムのソースには [OpenWrt](https://github.com/openwrt/openwrt) と [openwrt-ppe-nss](https://github.com/JuliusBairaktaris/openwrt-ppe-nss) を使用しています。元のコミット履歴、ライセンス、各コンポーネントの出典を保持しています。PPE / NSS の更新を取り込み、ハードウェアアクセラレーションの対応を進められる構成です。

## 謝辞

[Chibiaoiro/openwrt-ckb01](https://github.com/Chibiaoiro/openwrt-ckb01) の作者による、SDX55 の純正イメージ更新機構、スティックレス起動、設定の永続化に関する調査・実装と実機検証に感謝します。私たち自身の実機操作を基に、自動化スクリプトと中国語・日本語・英語の手順を用意しています。原作者の資料へのリンクも保持しています。
