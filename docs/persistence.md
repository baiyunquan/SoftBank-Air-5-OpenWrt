# SDX55 からのスティックレス起動：本プロジェクトの実機導入手順

※ GPT による日本語訳です。[中文版](persistence_cn.md) · [README](../README_JP.md)

2026-12-06、私たちの Actions ITB を SDX55 の純正スクリプトでインストールし、読み戻し検証後に完全に電源を切り、USB を抜いて OpenWrt が起動することを確認しました。以下はこの実機操作を自動化した手順です。

## スクリプトの実行

新しい Actions ビルドは `ckb01-oem-tools` パッケージ経由で **`/root/backup-itb/install.sh`** を組み込みます。起動時には実行しません。Actions の成果物にも `install-itb.sh` を含めます。旧イメージの場合はリポジトリの `packages/ckb01-oem-tools/files/install-itb.sh` を上記の場所にコピーし、`chmod 700 /root/backup-itb/install.sh` を実行してください。

稼働中の OpenWrt に root でログインし、`ckb01-oem` でモデムと通信できる状態で、[実機検証済み Pre-release `ckb01-20261204-ac322de`](https://github.com/baiyunquan/SoftBank-Air-5-OpenWrt/releases/tag/ckb01-20261204-ac322de) の ITB を導入します。

```sh
wget -O /tmp/uImage-initramfs.itb 'https://github.com/baiyunquan/SoftBank-Air-5-OpenWrt/releases/download/ckb01-20261204-ac322de/openwrt-qualcommax-ipq807x-oppo_ckb01-initramfs-uImage.itb'
/root/backup-itb/install.sh /tmp/uImage-initramfs.itb 15d0f4b65b15c6bbac28a366ba4afbbc5b40358541bf0ea7fcef7a214d4df54c
```


ファイルサイズは 21,957,680 bytes です。第 2 引数は SHA256 です。別のビルドではファイルと SHA256 の両方を変更してください。

## 処理内容

1. 機種、FIT ヘッダー、サイズ、ハッシュ、純正スクリプト、更新待ちファイルの有無、USB gadget の使用状態を確認します。
2. 現在の内部 FAT を `/root/backup-itb/<時刻-PID>/ipqimage.bin.before` に取得し、モデム側のハッシュと照合します。同じ場所にログと摘要を保存します。
3. 候補 ITB をモデムの一時ファイルに転送し、更新前 FAT と純正スクリプトを `/data/air5-itb-backups/<時刻-PID>/` にも保存します。
4. ハッシュ確認後、`/data/uImage-initramfs.itb` に移動してモデム側で `sync` を行い、純正 `/usr/lib/oppo/init_ipq_image2.sh` をその場で実行します。
5. 生成した FAT を読み取り専用でマウントし、ITB の SHA256 を照合してアンマウントします。モデムのルートを読み取り専用に戻し、成功時に `INSTALL_VERIFIED_NO_REBOOT` を表示します。

SPI U-Boot、周波数帯、SIM、ウォッチドッグは変更しません。自動再試行・再起動も行いません。失敗時はログを確認し、通信タイムアウトを未書き込みと判断して直ちに電源を切らないでください。

## インストール後

`/root/backup-itb/` のバックアップを PC に保存してください。RAM 起動中はこのディレクトリも再起動で消えます。モデム `/data` 側のバックアップは電源断後も残ります。

完全に電源を切って USB を抜き、約 10 秒後に再投入します。`AIR5ROOT` を約 30 秒待ってから RAM 起動します。LAN1 は WAN、LAN2 とデュアルバンド Wi-Fi は LAN、管理アドレスは **192.168.5.1** です。

設定の自動保存・復元は未導入です。RAM 内の変更は再起動で消えます。内部イメージ更新後は USB を抜いても純正には戻りません。純正へ戻すには、保存した純正 FAT から ITB を取り出し、そのファイルと実際の SHA256 を本スクリプトに渡してインストールします。

## 謝辞

SDX55 の純正更新機構とスティックレス起動の情報を共有してくださった [Chibiaoiro/openwrt-ckb01](https://github.com/Chibiaoiro/openwrt-ckb01) に感謝します。[原作者の文書](https://github.com/Chibiaoiro/openwrt-ckb01/blob/main/docs/persistence.md)も参照してください。本ページとスクリプトは私たち自身の実機操作を基に整理しました。以前の転載文書の[ライセンス表示](persistence-upstream-LICENSE.txt)を保持しています。
