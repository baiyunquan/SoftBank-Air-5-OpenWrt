# SoftBank Air 5 / OPPO CKB01 OpenWrt

※ この日本語版は GPT を使用して翻訳しています。[中国語版 README](README.md)

このリポジトリでは、SoftBank Air ターミナル5（OPPO CKB01）向けの OpenWrt を開発しています。USB 起動に加え、SDX55 の純正イメージ更新機構を利用した USB スティック無しの RAM 起動に対応しています。2026-12-06 に私たちの実機でも確認しました。

## GitHub Actions でのビルド

- ソースは OpenWrt main と Qualcomm-NSS をマージしたコミット `1176727b99d22dfca5ac3700c057e32948757673` に固定しています。
- Linux 6.18.64 と公式 OpenWrt の GCC 15.3.0 ツールチェーンを使用します。ダウンロード済みのソース、ホストツール、コンパイルキャッシュを再利用します。
- CKB01 用の initramfs FIT（ITB）と、`AIR5BOOT` / `AIR5ROOT` を備えた USB ディスクイメージ（IMG および圧縮版）を生成します。
- FIT、initramfs、USB イメージ、事前検査の問題は警告として記録し、取得できた元の ITB、IMG、ログをアップロードします。コンパイルの失敗は別途報告します。

## 現在のプレリリースでの対応状況

- LAN1 は DHCP で接続する WAN ポートです。LAN2 と 2.4 GHz / 5 GHz の Wi-Fi は LAN に接続され、管理アドレスは `192.168.5.1` です。
- 実機の ART から校正データを読み込みます。標準の ath11k でデュアルバンド AP を動かし、前面 LED の状態も管理します。
- CKB01 専用の MHI 14 スロット構成、GICv2m による MSI ルーティング、QMI / QRTR、モデム管理ネットワークに対応しています。USB から起動した OpenWrt と SDX55 の間で通信を確認しています。
- 起動時に PCIe DIAG を有効にします。EFS の読み取り、純正のコマンド／ファイルプロキシ、必要に応じて繰り返し利用できる ADB 管理機能があります。
- SDX55 には中国の大手通信事業者 3 社向けの設定があり、中国聯通向けの CU プロファイルも含まれています。

## 現在の課題

- モデムのサービスプロバイダーロックにより、中国の通信事業者の SIM ではネットワークに登録できていません。SoftBank SIM は認識でき、情報も読み取れます。手元のカードは中国本土でローミングできないため、ネットワーク登録は未確認です。
- SIM ロックの解除とは別に、周波数帯の制限が残っています。

## 使い方

Releases から最新の IMG を入手し、[USB イメージと起動手順（中国語）](docs/USB_BringUp.md)に従って USB メモリに書き込んでください。[シリアルコンソールからの起動を自動化するツール（中国語）](docs/SERIAL_BOOT.md)も利用できます。

USB スティック無しで起動する場合は、最新 [Pre-release `ckb01-20261204-ac322de`](https://github.com/baiyunquan/SoftBank-Air-5-OpenWrt/releases/tag/ckb01-20261204-ac322de) の ITB を使い、[本プロジェクトの実機導入手順](docs/persistence.md)に従い、`/root/backup-itb/install.sh` でバックアップ、純正スクリプトによる更新、読み戻し検証を実行してください。その後、完全に電源を切って USB を抜き、再投入します。設定の自動保存・復元は未導入です。

## ドキュメント

- SDX55 からのスティックレス起動と永続化（[日本語](docs/persistence.md) · [中国語](docs/persistence_cn.md)）
- [Wi-Fi と ART](docs/CKB01_WIFI_PORTING.md)
- [SDX55 の対応状況](docs/CKB01_SDX55_PORTING.md)
- [MHI の構成と MSI](docs/CKB01_MHI_MAINLINE.md)
- SDX55 のウォッチドッグと USB 起動時のデバッグに関する実験（[日本語](docs/sdx55-boot-guard/README_JP.md) · [中国語](docs/sdx55-boot-guard/README.md)）
- [PCIe DIAG / EFS](docs/CKB01_DIAG_EFS.md)
- [純正の管理機能 / ADB](docs/CKB01_OEM_MANAGEMENT.md)
- [LED の点灯条件](docs/CKB01_LEDS.md)
- [上流ソースとの同期記録](docs/CKB01_UPSTREAM_SYNC.md)

## 出典

ビルドの仕組みは [Qualcommax_NSS_Builder](https://github.com/JuliusBairaktaris/Qualcommax_NSS_Builder) に由来し、システムのソースには [OpenWrt](https://github.com/openwrt/openwrt) と [openwrt-ppe-nss](https://github.com/JuliusBairaktaris/openwrt-ppe-nss) を使用しています。元のコミット履歴、ライセンス、各コンポーネントの出典を保持しています。PPE / NSS の更新を取り込み、ハードウェアアクセラレーションの対応を進められる構成です。

## 謝辞

[Chibiaoiro/openwrt-ckb01](https://github.com/Chibiaoiro/openwrt-ckb01) の作者による、SDX55 の純正イメージ更新機構、スティックレス起動、設定の永続化に関する調査・実装と実機検証に感謝します。私たち自身の実機操作を基に、自動化スクリプトと中国語・日本語の導入手順を用意しています。原作者の資料へのリンクも保持しています。
