# CKB01 / SoftBank Air 5 ath11k デュアルバンド対応

## 2026-10-21 永続 rootfs 修正

実機で確認済み：CI の一般ユーザーが rootfs を展開した後に直接 `mkfs.ext4` を実行すると、ACL ファイルの所有者が `1001:1001` になります。`ubusd` はこれらの ACL をスキップし、`hostapd`/`wpa_supplicant` はプロセスが存在しても ubus オブジェクトを登録できず、その結果 `netifd` が繰り返し待機状態に陥ります。所有者を復元して ACL をリロードし、`wpad` を再起動したところオブジェクトが出現しました。本機の ART を再検証して `/tmp/ckb01-caldata.status` を復元した後、2.4GHz チャネル 1 および 5GHz チャネル 149/80MHz の両方で `AP-ENABLED` に到達しました。ソースコードでは同一の `fakeroot` セッションでパッケージの所有権を保持するように修正し、さらに毎回の起動時の S09 段階で ART を検証することで、永続化ファイルと一時状態の不整合を回避しています。今回の結果は AP の起動までをカバーしており、端末のアソシエーションおよび新起動サービスの再起動受け入れ検証は別途記録します。

## 提供状態とデフォルト設定

これは USB FIT/initramfs 向けのワイヤレス対応初版です。2026-10-20 に 1 台の CKB01 実機にて ART キャリブレーション読み取り、デュアルバンド AP、AX211 アソシエーション、および反復ローカルリンクテストを検証済みです。ユーザー判断により追加の 30 分安定性テストは実施しないこととしました。サンプリング時点でのデバイス稼働時間（uptime）は 1 時間 44 分、AX211 の継続アソシエーション時間は約 12 分です。結果は本機および 30 cm 測定点のみを対象としており、量産や遠距離での検証と同等ではありません。純正 U-Boot を保持したまま、Actions 成果物 `air5-ckb01-usb.img` を外付け USB メモリ全体に書き込み、電源を切ったデバイスに挿して通電します。イメージには MBR、第 1 プライマリパーティション FAT16、およびルートディレクトリの `uimage-initramfs.itb` が含まれており、U-Boot コンソールに入ることなく純正 USB 起動フローで自動ロードされます。新しいパーティションレイアウトでの自動起動については引き続き実機確認待ちです。設定は RAM 上に置かれるため、再起動するとイメージのデフォルト値に戻ります。

| 項目 | 2.4GHz | 5GHz |
|---|---|---|
| SSID | Air5-2G | Air5-5G |
| 暗号化 / パスワード | WPA2 AES / Air5-OpenWrt | WPA2 AES / Air5-OpenWrt |
| 地域 / 帯域幅 | CN / HE20 | CN / HE80 |
| 優先チャネル | 1 | 149、利用可否フォールバックとして 36 |
| 接続ネットワーク | lan、192.168.5.1/24 | lan、192.168.5.1/24 |

ワイヤレスは通常の ath11k データパスで動作します。実際の空間ストリーム数およびアンテナ能力は BDF、キャリブレーション、およびファームウェアの報告に従います。今回の無線測定は物理 Ethernet ポートマッピングの判定には使用しません。

## 純正の根拠

- ローカルの `extracted_root` および `extracted_kernel/rootfs` 内の `lib/read_caldata_to_fs.sh` は、`ap-hk*` に対して `0:ART`、`skip=4096`、`count=131072` を使用し、`/tmp/IPQ8074/caldata.bin` を生成しています。
- 2 つの純正 `lib/firmware/IPQ8074/WIFI_FW/bdwlan.bin` はいずれも 131072 バイトで、SHA256 は `9fdaff50396c03e097f713067df149be3c9b1d36689e4d20eff455f00c886944` であり、内容は純正 `bdwlan.b290` と同一です。純正バージョン文字列は `WLAN.HK.2.4-02142-QCAHKSWPL_SILICONZ-1.395212.1 v2` です。
- 実機記事のログでは `chip_id=0`、`board_id=0xff` で `IPQ8074/bdwlan.bin` をロードしており、BDF アドレスは `0x4b0c0000`、個体別キャリブレーションアドレスは `0x4b0e0000` となっています。ログ中の `offset 0x20000` は両者のターゲットメモリオフセットであり、ART のソースオフセットはスクリプトで確認された `0x1000` です。
- 純正 FDT の WCSS 予約領域は `0x4b000000 + 0x3700000`、ETR/M3 は `0x4e700000` / `0x4e800000` に配置されています。そのため OpenWrt の `ipq8074-512m.dtsi` と `qcom,ath11k-fw-memory-mode = <1>` を使用します。
- 本機の `0:art` は実機で 2 回読み出してローカルの元バックアップと一致することを確認済みです。`0x1000` から抽出した 131072 バイトのキャリブレーション断片の SHA256 は `6d177df460b50e8dbe24cfbefddef9d1f58e9d2c61a3d5d888fa8b70d3e7372a`、XOR16 チェックサムは `0xffff` です。完全な ART および個体別キャリブレーションデータはリポジトリに含めません。
- 実機の ath11k は `board_id` `0xff` およびリポジトリ内の純正 BDF を受け入れ、無線ファームウェアは正常に起動し、2.4/5 GHz PHY それぞれが 4 本の設定可能なチェーンを報告しました。BDF はボード単位のデータであり、個体別キャリブレーションの代替にはなりません。

ソース内の出荷時キャリブレーション、ファクトリーモード、およびフラッシュ書き込みスクリプトは調査資料としてのみ参照しています。

## BDF とファームウェア

固定バージョンの Qualcomm `ath11k-bdencoder` を使用：
`qca/qca-swiss-army-knife@6209ad4248f73a3d4ba6a9647ce062a1f8aecde2`。
元のツールおよび著作権表示は `tools/ath11k-bdencoder` にあります。

```sh
python3 scripts/ckb01-bdf.py          # 再生成
python3 scripts/ckb01-bdf.py --check  # 再現性の検証
```

マッピングには `bus=ahb,qmi-chip-id=0,qmi-board-id=255,variant=OPPO-CKB01` のみを含め、`QCA-ATH11K-BOARD` 形式の `board-2.bin` を生成します。元の BDF、マッピング、出典、およびすべてのダイジェストは `devices/oppo_ckb01/firmware/` にあります。ボードデータは `/lib/firmware/ath11k/IPQ8074/hw2.0/board-2.bin` にインストールされます。

実行時ファームウェアは固定 OpenWrt ソースの `ath11k-firmware-ipq8074`（linux-firmware 20260910）をそのまま使用し、secure WCSS remoteproc がロードできるよう `/lib/firmware/IPQ8074/` にインストールされます。純正 QSDK の実行時ファームウェアと現代の ath11k を混在させてはいません。

## 起動データフローとエラー処理

1. ath11k が `ath11k/IPQ8074/hw2.0/cal-ahb-c000000.wifi.bin` を要求します。
2. `10-ckb01-caldata` は `0:ART` / `ART` / `0:art` / `art` ラベルから MTD キャラクタデバイスを特定し、パーティションサイズが 262144 バイトであることを要求します。全体を 2 回読み取って比較し、`0x1000 + 0x20000` を抽出して `XOR16=0xffff` を検証します。
3. キャリブレーション検証通過後、そのままの形でアトミックにファームウェア要求パスへ公開します。全工程で ART は読み取り専用であり、一時コピーは終了時に削除されます。ソース、オフセット、サイズ、ART/caldata の SHA256 は `/tmp/ckb01-caldata.status` に書き込まれます。失敗時は理由を保持し、キャリブレーションファイルは公開しません。
4. `S95ckb01-wifi` は procd 経由でワンショットヘルパーを起動し、BusyBox `timeout` で 120 秒に制限します。ヘルパーは有効なキャリブレーションと両バンドの上流 UCI 検出結果を待機し、band に応じてデバイスをマッチングします。
5. HE AP 機能と利用可能なチャネルを確認した後に `ckb01_2g` / `ckb01_5g` AP を書き込み、上流が生成したデフォルト VIF を無効化してから `netifd reload` を要求します。2.4GHz は 1 を優先して他の利用可能チャネルを選択し、5GHz は 149 を優先し次に 36 を選択しますが、対応する 80MHz ブロックの 4 チャネルすべてで AP が許可されており DFS/no-IR/no-80MHz 制限がないことが条件となります。
6. ワイヤレス MAC は有効なドライバアドレスの保持を優先し、サンプルアドレス、無効または重複アドレスの場合は本機 ART ダイジェストからバンドごとに派生させた安定したローカルアドレスを使用します。キャリブレーションバイトに対する MAC やリージョンの改変は行いません。
7. デバイス初期化済みフラグにより、再実行時に今回の起動中に LuCI で変更された設定を上書きしないように保証します。

`/tmp/ckb01-wifi.status` の `configured` は AP 設定と reload 要求を送信済みであることのみを示しており、実際の起動結果は `hostapd` / `ubus call network.wireless status` で確認してください。キャリブレーション欠落、単一バンドのみ、または利用可能チャネルなしの場合は失敗を記録し、有線ネットワークは独立して動作します。

## 診断と今後の実機受け入れ検証

```sh
cat /tmp/ckb01-caldata.status /tmp/ckb01-wifi.status
ubus call network.wireless status
iw phy
iw dev
ckb01-diag
ckb01-art-backup /tmp/air5-art.bin
```

問題修復後は `/etc/init.d/ckb01-wifi restart` を実行して再試行できます。`ckb01-diag` はワイヤレス設定、PHY／チャネル／リージョン、ステーション接続、hostapd、remoteproc、ファームウェアログ、および BDF/caldata ダイジェストを収集します。完全な ART のエクスポートには引き続き独立したバックアップコマンドを使用します。

2026-10-20 実機テストサマリー：AX211 はデバイスから約 30 cm、2.4 GHz チャネル 1 / HE20、5 GHz チャネル 149 / HE80。5 GHz での 250 Mbps UDP 上り・下り各 3 ラウンドの対照テストにおいて、上り遅延 p99 中央値は 12.4 ms、下りは 11.3 ms、アイドル時は 5.8 ms、Wi-Fi ping のパケットロスは見られませんでした。完全な手法、各ラウンドのデータ、温度、およびデバイスの最終状態は作業ディレクトリ `research/CKB01_WIFI_20261020.md` および `raw/` を参照してください。当初予定していた追加 30 分間の soak テストはユーザー要望により中止され、`soak-*` サブディレクトリは中止前の部分サンプリングであるため完全な安定性結論とはみなしません。AX211 は 5 GHz チャネル 36 で 2 本の受信チェーン間に約 20 dB の差が見られましたが、チャネル 149 に切り替えた後の複数回測定では差が約 7–11 dB、合成 RSSI が約 -46 〜 -51 dBm、現在値は -50 dBm でした。チャネル 36 の方が RSSI は強いものの今回の同一負荷での p99 が悪かったため、149 の選択は信号強度の向上ではなく実測の遅延および再送性能に基づいています。この単一点の結果ではクライアントのアンテナ向き、近距離配置、またはデバイス側チェーン自体の要因を切り分けられないため、これを根拠に ART を書き換えることはできません。

今後もコールドブート後のキャリブレーション一貫性、複数の設置場所および端末でのリンク性能の確認が必要です。ユーザーは `ckb01-art-backup` で ART をエクスポートできますが、エクスポート内容はデバイスローカルのみにとどめて適切に保管してください。

## ビルド検査

固定ソースは引き続き `JuliusBairaktaris/openwrt-ppe-nss@a0d3cabc052f9c3c19a0abe2b2633195f703bccc` です。パッチは `0001` ボード型番、`0002` ワイヤレスの順序で適用され、CI は解決されたワイヤレス／MHI パッケージ選択をチェックします。`ckb01-fit.py --wireless` は実際に組み込まれた initramfs に対してワイヤレスモジュール、ファームウェア、ヘルパー、起動リンク、および厳密な BDF ダイジェストを検証し、さらに DT の variant、memory mode、512MB 予約領域をチェックします。FIT ハッシュ、CPIO 埋め込み、および `0x41000000` カーネルから `0x44000000` FIT バッファまでの境界チェックを保持しています。成果物には出典記録と本説明書が含まれ、実機ステータスは一律で「検証待ち」とマークされます。

参考：

- [Linux ath11k ボード名とバリアント一致処理](https://github.com/torvalds/linux/blob/v6.18/drivers/net/wireless/ath/ath11k/core.c)
- [Linux ath11k BDF/caldata ロード処理](https://github.com/torvalds/linux/blob/v6.18/drivers/net/wireless/ath/ath11k/qmi.c)
- [Qualcomm ath11k-bdencoder 固定バージョン](https://github.com/qca/qca-swiss-army-knife/blob/6209ad4248f73a3d4ba6a9647ce062a1f8aecde2/tools/scripts/ath11k/ath11k-bdencoder)
- [実機記事](https://memo205.hatenablog.jp/entry/2025/07/31/234645)
