# SDX55 NAND 上での OpenWrt 読み書き永続化手順（ルート A：デュアル LUN 仮想 USB ディスク）

[中文](../cn/persistence_op_in_sdx55.md) · [English](../en/persistence_op_in_sdx55.md) · [README に戻る](../../README_JP.md)

2026-12-06 実機検証済み：OpenWrt 側の起動ロジックを変更せず、SDX55 側の保護パーティション（`mtd0`–`mtd25`）にも触れずに、SDX55 から **デュアル LUN 仮想 USB ディスク** を公開することで、USB メモリなしでのコールドブート時に SDX55 NAND `/data` 上の読み書き可能な `ext4`（`AIR5ROOT`）を `/` として直接マウントできます。設定変更・ファイアウォール・追加パッケージは再起動後も保持され、同時に **外部デュアルパーティション USB メモリの最優先起動** も維持されます。

> USB なしの一時 RAM 起動や外部 USB 起動の手順については、[シリアルレス一時 USB 起動・SPI `boot+root`・SDX55 スティックレス導入手順](persistence.md) を先に参照してください。

---

## 一、 動作原理：OpenWrt 無改造で NAND 永続化と外部 USB 優先を両立する仕組み

1. **U-Boot Stage 2 はパーティションテーブル無し FAT（`usb 0:0`）を必須とする**：
   - 本機 `2021-10-26` U-Boot の `bootipq_usb` は 2 段階です。Stage 1 は外部 USB の MBR 第 1 パーティションにある `${hook_image}`（`fatload usb 0`）を優先読み込みし、見つからない場合のみ Stage 2 へ進み、SDX55 側の `gpio104=1` を駆動して `fatload usb 0:0 0x44000000 uImage-initramfs.itb` を実行します。
   - `:0` は LBA 0 先頭からの全体 FAT（Superfloppy）を意味するため、既存の `/usr/lib/oppo/ipqimage.bin` 自体を MBR 構成へ変更することはできません。
2. **デュアル LUN 分離による構造上の衝突回避**：
   - SDX55 の `configfs` `mass_storage.0` は動的に `lun.1` を追加できます：
     - **`lun.0`（読み取り専用 `ro=1`）**：`/oatptmp/ipqimage.bin`（Superfloppy FAT32）をそのまま維持し、U-Boot Stage 2 の `usb 0:0` 読み込みに利用します。
     - **`lun.1`（読み書き可能 `ro=0`）**：`/data/air5-openwrt/air5-rw.img`（MBR：1 MiB 未フォーマットスペーサの第 1 パーティション＋約 108 MiB `LABEL=AIR5ROOT` ジャーナル無し ext4 の第 2 パーティション）を公開し、OpenWrt `/init` の 30 秒探索ウィンドウ内で検出・`switch_root` させます。
   - **第 1 パーティションには FAT も `AIR5BOOT` ラベルも付けません**：U-Boot が `lun.1` を誤ロードするのを防ぎつつ、`/init` が求める「`partition == 2` かつ `LABEL=AIR5ROOT`」を満たします。
3. **`gpio104=1` ラッチによる `multiple AIR5ROOT` 回避とオンライン維持**：
   - OpenWrt `/init`（`0005-generic-initramfs-pivot-sda2.patch`）は、複数の `AIR5ROOT` を同時検出すると `multiple AIR5ROOT partitions; using RAM recovery` を出力して RAM 復旧モードへフォールバックします。
   - **外部 `boot+root` USB メモリを挿して起動した場合**、U-Boot Stage 1 がそのままカーネルを起動するため **SDX55 の `gpio104` を High にしません**。改修後の `usb_mode_switch.sh` は SDX55 のコールドブートごとに `stage2_latch=0` へ初期化され、`gpio104=1` を観測しない限り `lun.1` を絶対に接続しないため、外部 USB の `AIR5ROOT` のみが一意に認識されます。
   - **外部 USB なしで起動した場合**、U-Boot Stage 2 が `gpio104=1` を駆動し、SDX55 は `stage2_latch=1` をラッチしてデュアル LUN + `F000` + `gpio92=1` を維持します。その後 IPQ Linux が起動して `gpio104` が `0` に戻っても `901D` へ切り戻さず、OpenWrt の `/` 接続を保ち続けます。
   - **`mtd25 usb_qti` への書き込み抑止**：`usb_func_switch` は `/sbin/usb_composition F000 n n y y`（第 3 引数 `n`）で呼び出すため、`flash_erase` / `nandwrite` による `mtd25` 書き換えを起こしません。

---

## 二、 SDX55 NAND の安全境界と使用ディレクトリ

SDX55 のパーティション署名・検証調査に基づく安全境界：

- **`mtd0`–`mtd25`（`sbl`, `mibib`, `efs2`, `tz`, `abl`, `boot`, `modem`, `factory` 等）は一切変更しません。**
- 永続ストレージとして使用するディレクトリは `mtd26`（`system`）内の **`ubi0:usrfs`（マウント先 `/data`、実利用可能容量約 146 MiB、`dm-verity`／署名検証なし）** に限定します：

```text
/data/air5-openwrt/
├── air5-rw.img          # 標準 110 MiB（1 MiB ダミー領域 + 108 MiB ジャーナル無し ext4 AIR5ROOT）
├── mode.conf            # 動作モード設定（dual_lun / single_lun_timed / ram_only / debug）
└── backup-oem/          # 純正 usb_func_switch・usb_mode_switch.sh の原本バックアップ
```

- **容量設計とウェア抑制**：
  - `latest/` の展開後 rootfs は約 53 MiB のため、`110 MiB` イメージ（第 2 パーティション実効約 `102.5 MiB`）で起動後の OpenWrt `/` には約 **`46 MiB` の空き容量**（実測 `53.3M` 使用 / `46.0M` 空き）が確保され、SDX55 `/data` 側も最悪時で約 `35+ MiB` の余裕を維持します（UBIFS 圧縮により初期実消費は約 32 MiB、実測空き約 `107 MiB`）。
  - `ext4` のジャーナルを無効化（`-O ^has_journal`）し、ext4-on-UBIFS による二重の書き込み増幅を抑制しています。
- **`/usr/lib/oppo/` と `/usr/bin/` の変更点はスクリプト 2 ファイルのみ**：
  - `/usr/bin/usb_func_switch`
  - `/usr/lib/oppo/usb_mode_switch.sh`

---

## 三、 事前準備

1. **FIT と `rootfs.tar.gz` は必ず同一ビルドの組を使用する**：
   - OpenWrt `/init` は `AIR5ROOT` 内の `/etc/openwrt_release`、`/sbin/init`、`/lib/modules/$(uname -r)` を一致確認します。
   - 先に [persistence.md](persistence.md) の `/root/backup-itb/install.sh` を使い、同一ビルド由来の `uImage-initramfs.itb` を `/usr/lib/oppo/ipqimage.bin` へ導入してください。
2. **SDX55 `/data` の空き容量確認（作業前 115 MiB 以上推奨）**：
   - OpenWrt 上で `ckb01-oem exec 'df -m /data /tmp'` を確認します。
   - 以前に `/data/` へ約 29 MiB の純正イメージバックアップを置いていた場合は、**PC 側および外部 USB に同一 SHA-256 のバックアップが保存されていることを確認した上で**、SDX55 `/data/` 側の重複ファイルのみ削除して空き容量を確保してください。
3. **ホスト側ビルド依存ツール**：`python3`、`tar`、`fakeroot`、`mke2fs`/`e2fsck`/`debugfs`/`dumpe2fs`（`e2fsprogs`）、`sfdisk`。

---

## 四、 ビルドおよびデプロイ手順

### 方法 A（推奨）：`boot+root` USB 起動システム内からワンクリックで SDX55 をアップグレード

新しい `boot+root` イメージ（`air5-ckb01-usb.img.gz`）には一致する `/boot/uimage-initramfs.itb` と `/` が同梱されており、`ckb01-oem-tools` パッケージの **`/usr/sbin/ckb01-sdx55-upgrade`**（および **`/root/backup-itb/upgrade-sdx55.sh`**）を使って単一コマンドで SDX55 を更新できます：

1. 新しい `boot+root` USB メモリを挿してコールドブートし、`ssh root@192.168.5.1` でログインします。
2. 次の 1 コマンドを実行します（`/boot/uimage-initramfs.itb` の自動検証、実行中 `/` からの 110 MiB ジャーナル無し `AIR5ROOT` 生成、SDX55 `ipqimage.bin` および `/data/air5-openwrt/` の一括更新まで全自動で行います）：

```sh
ckb01-sdx55-upgrade
# SDX55 へ書き込まず事前検証のみ行う場合：
# ckb01-sdx55-upgrade --dry-run
```

> まだこのスクリプトを含まない既存の `boot+root` USB を使う場合は、リポジトリ内の [`packages/ckb01-oem-tools/files/upgrade-sdx55.sh`](../../packages/ckb01-oem-tools/files/upgrade-sdx55.sh) をルータにコピーして実行するだけでも単体で動作します（SDX55 側スクリプトを自己内蔵しています）。

3. `UPGRADE_VERIFIED_NO_REBOOT` を確認後、**電源を切って USB メモリを抜き、再通電**すると SDX55 NAND から新バージョンで起動します。

### 方法 B：PC 上で `air5-rw.img` をオフライン生成・検証する（手動手順）

リポジトリ内の [scripts/ckb01-sdx55-rw-image.py](../../scripts/ckb01-sdx55-rw-image.py) は、単一の `fakeroot` セッション内で展開と `mkfs.ext4` を実行し、`/usr/share/acl.d/wpad_acl.json` などの所有者を `0:0`（`root:root`）に保ちます（非 root 所有になると `ubusd` と Wi-Fi `wpad` が失敗します）：

```sh
python3 scripts/ckb01-sdx55-rw-image.py \
  /path/to/openwrt-qualcommax-ipq807x-oppo_ckb01-targz-rootfs.tar.gz \
  --output ./sdx55-rw-out \
  --total-mib 110
```

出力ディレクトリ `./sdx55-rw-out/` に `air5-rw.img`、`air5-rw.img.gz`（約 19 MiB）、および `image_sha256` を含む `sdx55-rw-image-report.json` が生成され、`sfdisk --verify`、`e2fsck -f -n`、`AIR5ROOT` ラベル、ジャーナル無効、`0:0` ACL 権限が自動検証されます。

### ステップ 2：ルータへ転送し SDX55 へデプロイする

関連スクリプトと純正原本は [`docs/sdx55-nand-persistence/`](../sdx55-nand-persistence/) に収録されています：

1. 圧縮イメージと [`docs/sdx55-nand-persistence/`](../sdx55-nand-persistence/) を OpenWrt `/tmp/sdx55-nand/` へ転送します：

```sh
ssh root@192.168.5.1 'mkdir -p /tmp/sdx55-nand'
scp ./sdx55-rw-out/air5-rw.img.gz docs/sdx55-nand-persistence/* root@192.168.5.1:/tmp/sdx55-nand/
```

2. ルータに SSH ログインしてデプロイスクリプトを実行します（`sdx55-rw-image-report.json` の `image_sha256` 指定を推奨）：

```sh
chmod +x /tmp/sdx55-nand/deploy-from-openwrt.sh
/tmp/sdx55-nand/deploy-from-openwrt.sh \
  /tmp/sdx55-nand/air5-rw.img.gz \
  /tmp/sdx55-nand \
  <image_sha256>
```

成功すると `SDX55_NAND_PERSISTENCE_INSTALLED` が表示され、SDX55 のルートマウントは自動的に `ro` に戻ります。

### ステップ 3：コールドブート二系統検証

1. **外部 USB なしでのコールドブート＆永続化検証**：
   - 外部 USB をすべて外して**電源を完全に抜き差し**し、約 1 分後に LAN2 または Wi-Fi で `192.168.5.1` へ接続します：
     ```sh
     awk '$2 == "/"' /proc/mounts   # /dev/sd*2 / ext4 rw,noatime 0 0 であること
     df -h /                        # Size ~102.5M, Available ~46M
     ubus list | grep hostapd       # AP オブジェクトが登録されていること
     ```
   - テストファイルを作成して `sync && reboot` 後も保持されることを確認します。
2. **外部 USB 優先起動の検証**：
   - デュアルパーティション `air5-ckb01-usb.img` を挿して電源を入れ直し、`/tmp/ckb01-usb-root` と `ls -l /sys/class/block/sd*` で外部 USB のみがマウントされ、SDX55 `lun.1` が競合しないことを確認します。

---

## 五、 `mode.conf` によるモード切替と復旧手順

OpenWrt から `ckb01-oem exec` を使うことで、SDX55 ルートを書き換えずに `/data/air5-openwrt/mode.conf` だけで動作を切り替えられます：

| `MODE` の値 | 動作 | 用途 |
| :--- | :--- | :--- |
| `dual_lun`（既定） | `gpio104=1` 後に `lun.0` (`ipqimage.bin`, `ro=1`) + `lun.1` (`air5-rw.img`, `ro=0`) を公開し、`F000 + gpio92=1` を維持 | 実機検証済みの標準構成 |
| `single_lun_timed` | U-Boot 中は `lun.0=ipqimage.bin` のみを出し、`gpio105=1` から `SWITCH_DELAY_SEC=12` 秒後に `lun.0` を `air5-rw.img` へ切替 | マルチ LUN 非互換 U-Boot 向け予備モード |
| `ram_only` | `lun.0=ipqimage.bin` のみを公開し `air5-rw.img` を隠す | 一時的に RAM 起動へ戻して修復・入れ替えを行う場合 |
| `debug` | `05c6:901d`（DIAG + ADB）へ切り替え、`gpio92=0` にする | SDX55 USB ADB/DIAG デバッグが必要な場合（`.usb_debug` ファイルでも可） |

- **ワンコマンドで一時 RAM 起動へ戻す**：
  ```sh
  ckb01-oem exec "sed -i 's/^MODE=.*/MODE=ram_only/' /data/air5-openwrt/mode.conf && sync"
  ```
- **純正スクリプトへ完全に復元する**（バックアップは `/data/air5-openwrt/backup-oem/` に保存）：
  ```sh
  ckb01-oem exec "
    set -e
    mount -o remount,rw /
    trap 'mount -o remount,ro /' EXIT
    cp -a /data/air5-openwrt/backup-oem/usb_func_switch /usr/bin/usb_func_switch
    cp -a /data/air5-openwrt/backup-oem/usb_mode_switch.sh /usr/lib/oppo/usb_mode_switch.sh
    chmod 0755 /usr/bin/usb_func_switch /usr/lib/oppo/usb_mode_switch.sh
    sync
    mount -o remount,ro /
  "
  ```

---

## 六、 運用・アップデート時の注意

1. **再起動時の `sync && reboot`**：フラッシュ摩耗低減のため ext4 ジャーナルを無効にしています。大きな変更やパッケージ導入後は電源直切りを避け、`sync && reboot` を行ってください。
2. **新ビルドへのアップグレード**：`ipqimage.bin` 内の FIT と `air5-rw.img` の `/lib/modules/$(uname -r)` は**同一ビルドで揃える**必要があります。先に `/root/backup-itb/install.sh` で新しい FIT を反映し、`mode.conf` を `ram_only` にして新 FIT で起動した上で、新しい `air5-rw.img` をビルド・配置してください。
