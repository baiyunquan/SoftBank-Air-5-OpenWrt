# シリアルレス一時 USB 起動・SPI での `boot+root` 有効化・SDX55 スティックレス導入手順

※ この日本語版は GPT を使用して翻訳しています。[中文](../cn/persistence.md) · [English](../en/persistence.md) · [README](../../README_JP.md)

2026-12-06、私たちの Actions ITB を SDX55 の純正スクリプトでインストールし、読み戻し検証後に完全に電源を切り、USB を抜いて OpenWrt が起動することを確認しました。本書では従来の SDX55 スティックレス手順に加え、**シリアルコンソールを使わずに一時起動イメージで初回ログインし、SPI 環境変数を変更して `boot+root` 永続ルート版イメージを使えるようにした上で、SDX55 内部の純正 ITB もバックアップ兼フォールバックとして置き換える手順**をまとめます。

---

## 1. 一時起動用 USB イメージ（Superfloppy 全体 FAT16）の書き込み

Release に含まれる **`air5-ckb01-usb-default.img.gz`**（展開後 `air5-ckb01-usb-default.img`）は [ckb01-usb-default-image.py](../../scripts/ckb01-usb-default-image.py) で生成され、**シリアル接続や U-Boot / SPI 環境変数の事前変更なし**で純正機を初めて OpenWrt RAM ルートへ起動するためのイメージです。

### USB メモリの構成要件

- **パーティションテーブル無しの全体 FAT16（Superfloppy）**：**MBR / GPT パーティションテーブルを絶対に作成しないでください**。**LBA 0** から直接 FAT16 BPB が配置され、セクタサイズ 512B、Hidden Sectors = 0、オフセット `0x1be..0x1fd` にパーティションエントリ無し（オールゼロ）、ファイルシステム識別子 `FAT16` となります。
- **ルートディレクトリ**：`/uImage-initramfs.itb` のみを配置（256 MiB 全体 FAT16；U-Boot の FAT 層は小文字変換して比較するため大文字小文字を区別しません）。
- **書き込み方法**：展開後、`dd`（または Etcher / Rufus の DD モード）で **USB ブロックデバイス全体**（`/dev/sdX`、**`/dev/sdX1` ではない**）へ直接書き込みます。

```sh
gzip -d air5-ckb01-usb-default.img.gz
sudo dd if=air5-ckb01-usb-default.img of=/dev/sdX bs=4M status=progress conv=fsync
```

> **制限事項と注意点**
> - **RAM ルート専用**：このイメージには **MBR 第 2 パーティション（`AIR5ROOT` ext4 永続ルート）を同居させることができません**。設定は再起動で消えるため、初回のシリアルレスログインおよび以下の設定変更用として使用してください。
> - **コールドブート推奨**：一部の USB メモリはウォームリブート時に U-Boot で `Device NOT ready` になることがあります。初回は**完全に電源を切って約 10 秒待ってから** USB を挿した状態で電源を入れてください。
> - **ログイン**：約 30 秒待った後、PC を **LAN2** ポート（LAN1 は DHCP WAN）に接続し、管理アドレス **`192.168.5.1`** へ `ssh root@192.168.5.1` でログインします（初期パスワードなし）。

---

## 2. SPI 環境変数を変更して `boot+root` イメージを使えるようにする

本機 `2021-10-26` 版純正 U-Boot は、先に `${hook_image}` を使う外部 MBR 第 1 パーティション（`boot+root` 経路）を試行しますが、出荷時の `0:APPSBLENV` には `hook_image` が未定義です。一時システムから `hook_image=uImage-initramfs.itb` を書き込むことで、次回から `AIR5BOOT` + `AIR5ROOT` を備えた永続ルート版イメージ `air5-ckb01-usb.img.gz` を利用できます。

> 注：初期の `2021-03-06` 版 U-Boot（`usb 0:0` 全体 FAT 経路のみで `hook_image` 分岐を持たない個体）では、この環境変数を設定しても無視され悪影響はありませんが、永続 `boot+root` 経路には切り替わりません。

1. IPQ SPI NOR 上の環境パーティション `0:appsblenv` を特定し、**必ず先にバックアップを取得**します。

```sh
grep -i appsblenv /proc/mtd
# 出力例: mtd6: 00010000 00010000 "0:appsblenv"
env_mtd=/dev/$(awk -F: '/appsblenv|APPSBLENV/ {print $1; exit}' /proc/mtd)
echo "ENV MTD: $env_mtd"
dd if="$env_mtd" of=/tmp/appsblenv.before.bin
```

すぐに PC 側から `scp root@192.168.5.1:/tmp/appsblenv.before.bin .` を実行し、元の SPI 環境バックアップを PC へ保存してください。

2. `/etc/fw_env.config` を確認（新しいビルドでは起動スクリプトが自動生成します）し、`fw_printenv` がエラー無く読めることを確認した上で `hook_image` を設定します。

```sh
if [ ! -s /etc/fw_env.config ]; then
  printf '%s\t0x0\t0x10000\t0x10000\n' "$env_mtd" >/etc/fw_env.config
fi
fw_printenv bootcmd bootargs
fw_setenv hook_image uImage-initramfs.itb
fw_printenv hook_image
```

CRC エラーがなく `hook_image=uImage-initramfs.itb` と表示されれば設定完了です。以後は Release の **`air5-ckb01-usb.img.gz`** を展開して USB 全体へ書き込めば、MBR 第 1 パーティションから起動し第 2 パーティション `AIR5ROOT` に設定が永続保存されます。

- **元の状態へ戻す場合**：`fw_setenv hook_image`（値なしで削除）を実行し、`fw_printenv` で消えたことを確認してください。

---

## 3. SDX55 純正 ITB を置き換えてスティックレスのバックアップにする

一時起動システム（または `boot+root` システム）でログインし、`ckb01-oem` でモデムと通信できる状態で、同じリリースの FIT を SDX55 側の仮想起動ディスクへ導入しておくと、**USB メモリを抜いた状態でも OpenWrt で起動できるフォールバック／バックアップ**になります。

### `/root/backup-itb/install.sh` の実行

新しい Actions ビルドは `ckb01-oem-tools` パッケージ経由で **`/root/backup-itb/install.sh`** を組み込みます（自動実行はされません）。旧イメージの場合はリポジトリの `packages/ckb01-oem-tools/files/install-itb.sh` をコピーし `chmod 700 /root/backup-itb/install.sh` を実行してください。

LAN1 (WAN) からダウンロードするか、PC から `/tmp/uImage-initramfs.itb` へ `scp` した上で、ファイルパスと実際の **SHA256** を指定して実行します（以下は検証済み Pre-release `ckb01-20261204-ac322de` の例です。別のビルドを使う場合は URL と SHA256 の両方を差し替えてください）：

```sh
wget -O /tmp/uImage-initramfs.itb 'https://github.com/baiyunquan/SoftBank-Air-5-OpenWrt/releases/download/ckb01-20261204-ac322de/openwrt-qualcommax-ipq807x-oppo_ckb01-initramfs-uImage.itb'
sha256sum /tmp/uImage-initramfs.itb
/root/backup-itb/install.sh /tmp/uImage-initramfs.itb 15d0f4b65b15c6bbac28a366ba4afbbc5b40358541bf0ea7fcef7a214d4df54c
```

### 処理内容

1. 機種、FIT ヘッダー、サイズ、ハッシュ、純正スクリプト、更新待ちファイルの有無、USB gadget の使用状態を確認します。
2. 現在の内部 FAT を `/root/backup-itb/<時刻-PID>/ipqimage.bin.before` に取得し、モデム側のハッシュと照合します。同じ場所にログと摘要を保存します。
3. 候補 ITB をモデムの一時ファイルに転送し、更新前 FAT と純正スクリプトを `/data/air5-itb-backups/<時刻-PID>/` にも保存します。
4. ハッシュ確認後、`/data/uImage-initramfs.itb` に移動してモデム側で `sync` を行い、純正 `/usr/lib/oppo/init_ipq_image2.sh` をその場で実行します。
5. 生成した FAT を読み取り専用でマウントし、ITB の SHA256 を照合してアンマウントします。モデムのルートを読み取り専用に戻し、成功時に `INSTALL_VERIFIED_NO_REBOOT` を表示します。

SPI U-Boot 本体プログラム、周波数帯、SIM、ウォッチドッグは変更しません。自動再試行・再起動も行いません。失敗時はログを確認し、通信タイムアウトを未書き込みと判断して直ちに電源を切らないでください。

---

## 4. 完了後の運用と純正への復旧

1. **純正バックアップを PC へ保存**：RAM 起動中は `/root/backup-itb/` も電源断で消えるため、**電源を切る前に必ず `scp` で `/root/backup-itb/` を PC へ保存**してください（モデム `/data/air5-itb-backups/` 側にもバックアップが残ります）。
2. **`boot+root` 永続ルートで起動**：`air5-ckb01-usb.img.gz` を書き込んだ USB メモリを挿して電源を入れると、設定済みの `hook_image` により Stage 1 で MBR 第 1 パーティションから起動し、第 2 パーティション `AIR5ROOT` がルートとしてマウントされます。
3. **USB 無しのバックアップ起動**：USB メモリを抜いて電源を入れると、Stage 1 が外付け USB を見つけられず Stage 2 へ進み、置き換えた SDX55 内の OpenWrt ITB で起動します（`AIR5ROOT` を約 30 秒待った後に RAM ルートで起動、管理アドレス `192.168.5.1`）。
4. **純正へ戻す場合**：保存しておいた `ipqimage.bin.before` から純正 `uImage-initramfs.itb` を取り出し、実際の SHA256 と共に `/root/backup-itb/install.sh` へ渡してインストールしてください。必要に応じて `fw_setenv hook_image` で SPI 環境変数も削除できます。

## 謝辞

SDX55 の純正更新機構とスティックレス起動の情報を共有してくださった [Chibiaoiro/openwrt-ckb01](https://github.com/Chibiaoiro/openwrt-ckb01) に感謝します。[原作者の文書](https://github.com/Chibiaoiro/openwrt-ckb01/blob/main/docs/persistence.md)も参照してください。本ページとスクリプトは私たち自身の実機操作および U-Boot の解析結果を基に整理しました。以前の転載文書の[ライセンス表示](../persistence-upstream-LICENSE.txt)を保持しています。
