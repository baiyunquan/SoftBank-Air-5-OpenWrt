# SDX55 の USB 起動用デバッグ切り替え

※ この日本語版は GPT を使用して翻訳しています。[中文](../../cn/sdx55-boot-guard/README.md) | [English](../../en/sdx55-boot-guard/README.md)

> 2026-12-04 の追記。この文書は 2026-10-19 に行った実験の記録です。その後、検証機ではスクリプトを交換しました。12 月 4 日の読み取りでは、現在のスクリプトはマーカーを参照せず、ハードウェアウォッチドッグの制御レジスタは `0` でした。下記の切り替え手順は 10 月版のスクリプトに対するものです。

10 月版のスクリプトを取り付けた後、SDX55 上でファイルの SHA-256 と切り替え用ファイルの存在を確認しました。2026-10-19 に USB から自動起動した OpenWrt は、少なくとも 781 秒間連続して動作しました。元の観測記録のファイル名は `USB_STABILITY_TEST_20261019.md` です。

## ウォッチドッグと再起動の仕組み

実機の純正スクリプト `/usr/lib/oppo/platform_pet_dog.sh` はハードウェアウォッチドッグの bark を約 25 秒、bite を約 29 秒に設定します。5 秒ごとに `0x17817004` へ `1` を書き込んでウォッチドッグを更新します。起動時のこの処理は約 120 秒間続きます。

実機の `/etc/sysdaemon/reglist/service_daemon_reg.json` には起動監視も設定されています。設定値は `StartTime=90` と `MonitorMode=1` で、監視先は IPQ 側の `169.254.10.1:19888` です。純正 IPQ 側のサービス基盤は OpenWrt に含まれていません。

過去の個々のリセットについては、原因を示すレジスタやフラグをまだ取得できていません。稼働中に一時的にウォッチドッグを更新するだけでは、OpenWrt の再起動は止まりませんでした。その後、切り替えファイルと変更したスクリプトを SDX55 に保存したところ、11 分を超えてリセットなしで動作しました。これは当時の設定で観測した結果です。

## 永続化した変更の内容

純正の `platform_pet_dog.sh` を 1 ファイル変更し（変更版：[`platform_pet_dog.sh`](../../sdx55-boot-guard/platform_pet_dog.sh)）、データ領域に `/data/air5-usb-debug-guard.enabled` を切り替えファイルとして追加します。

- ファイルがない場合は、従来どおり起動時に約 120 秒間ウォッチドッグを更新します。
- ファイルがある場合は、5 秒ごとの更新を継続し、`service_daemon` を一時停止します。この間、純正サービスの起動監視やハートビート監視による再起動を避けられます。
- ウォッチドッグレジスタの初期値は純正と同じです。ハードウェアウォッチドッグは有効なままです。
- デバッグ用の切り替えです。`service_daemon` を一時停止すると、そのプロセスが担当する他の監視も一緒に止まります。

純正ファイルは 350 バイトで、SHA-256 は `e4d254f1c1cdc90e3e2c2b3765a16b552626fc0a35588baef0746306a68e49e6` です。

変更後のファイルは 631 バイトで、SHA-256 は `83e04df461f1f629b6efc361515e13870c1b7ef60459cc9e243ad28c2d513b7a` です。

[`install-on-sdx55.sh`](../../sdx55-boot-guard/install-on-sdx55.sh) は、作業前に実機の純正ファイルと変更後のファイルの SHA-256 を照合し、シェルの構文も確認します。純正ファイルと監視設定は `/data/air5-usb-guard-backup` に保存します。次に、同一ディレクトリ内でのアトミックなリネームによってスクリプトを置き換え、UBIFS のルートを読み取り専用に戻します。作業後は、インストール状態とファイルの SHA-256 を実機から読み直して確認します。

## 元に戻す手順

SDX55 にアクセスできる純正 IPQ 側の root シェルで切り替えファイルを削除して同期し、装置全体の電源を切ってから入れ直してください。

```sh
oatprsync -e 169.254.10.2 'rm -f /data/air5-usb-debug-guard.enabled; sync'
```

一時停止中の `service_daemon` を復帰させるには、装置全体の再起動が必要です。

純正ファイルまで戻す場合は、まずバックアップの SHA-256 が上記の純正ファイルと一致することを確認し、SDX55 側の root シェルで作業します。

```sh
sha256sum /data/air5-usb-guard-backup/platform_pet_dog.sh.original
mount -o remount,rw /
cp -p /data/air5-usb-guard-backup/platform_pet_dog.sh.original /usr/lib/oppo/platform_pet_dog.sh.air5-restore
mv /usr/lib/oppo/platform_pet_dog.sh.air5-restore /usr/lib/oppo/platform_pet_dog.sh
sync
mount -o remount,ro /
rm -f /data/air5-usb-debug-guard.enabled
sync
```

## バックアップの範囲

稼働中の実機からの生 MTD バックアップは完了していません。`mtd0/sbl` と `mtd1/mibib` を読み取った後、`mtd2/efs2` の読み取りを開始したところ SDX55 との通信が途絶えました。全 27 パーティションのうち一部のみを取得済みです。原因を確認してから EFS2 の読み取りを再開してください。

純正のウォッチドッグスクリプトは PC 側の [`docs/sdx55-boot-guard/platform_pet_dog.sh.original`](../../sdx55-boot-guard/platform_pet_dog.sh.original) と、USB メモリ上の `air5-backup/sdx55-boot-guard/platform_pet_dog.sh.original` にも保存しています。
