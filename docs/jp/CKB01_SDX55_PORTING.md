# CKB01 SDX55 / China Unicom (中国聯通) 対応

## 現在の状態

これはドライバおよびダイヤルアップの候補版です。ビルド、OpenWrt 制御リンク、LTE データ、n78 データの 4 項目の受け入れ検査はそれぞれ個別に記録します。ビルド成功や CU XML に n78 が含まれていることをもって、実機でのネットワーク登録（レジストレーション）の証拠とみなすことはできません。

- 固定 OpenWrt：`a0d3cabc052f9c3c19a0abe2b2633195f703bccc`。
- ボード型番 `oppo,ckb01` + PCI `17cb:0306/17cb:010c` の場合にのみ `ckb01-sdx55` を選択します。
- DIAG 4/5、QMI 14/15、QMI1 16/17、IPCR 20/21、IP_SW0 46/47、IP_HW0 100/101。
- 純正 291 の 14 スロットイベントレイアウトを使用し、通常 RX はメインライン core で消費し、引き続き `mhi_net` を使用します。ソフトウェア 64 要素、HW UL 512 / DL 1024、32 ビット DMA、制御タイムアウト 60 秒。no-M3 固定、CKB01 の自動リカバリ／リセット禁止。ホストからのベースバンド／SBL ダウンロードは行わず、能動的に EDL へ移行しません。設定、根拠、受け入れ境界については [CKB01_MHI_MAINLINE.md](CKB01_MHI_MAINLINE.md) を参照してください。
- PCI 親デバイスとチャネルごとにインターフェースを検出し、120 秒の非同期待機を行います。IP_SW0 の管理アドレスは 169.254.10.1/24、モデム側は 169.254.10.2 です。
- LAN1 は有線 WAN（metric 20）、LAN2 および Wi-Fi は LAN（192.168.5.1）です。セルラーは metric 10、APN `3gnet`、認証なしです。
- 先行ダイヤルを防ぐため `network.cellular.auto=0` とし、管理 ping/RPC、QMI14 DMS、QRTR DMS の独立プローブ 3 系統すべてが通過した後に明示的に `ifup` を実行します。それまで IP_HW0 は DOWN かつ未 prepare の状態を維持します。

## クエリとデータ

```
ckb01-modem discover
ckb01-modem status
ckb01-modem probe > /tmp/baseline.json
ckb01-modem probe --transport-only
# QRTR 動的検出ノード（クロスチェックまたは純正デバッグ環境向け）：
ckb01-modem --device qrtr probe
```

デフォルトの制御チャネルは 14/15 で、`qmi-proxy` 経由で調停されます。WDS は netifd のフォアグラウンド子プロセスが保持し、診断には独立したクライアントを使用し、書き込み操作には排他ロックを使用します。生の応答、libqmi デコード結果、および具体的なエラーは `/tmp/ckb01-modem.jsonl` に保存されます。特定のメッセージが非対応であっても、モデム全体の故障を意味するものではありません。`ckb01-diag` と合わせて収集されます。

本機では純正 `MHI_UCI_EP_LOOKUP` と QMI14 WDA GET による相互確認で **PCIe endpoint type=3/interface=4** を検証済みであり、生の応答記録はパッケージとともに `/usr/share/ckb01-modem/endpoint-evidence.json` へインストールされます。デフォルト設定：

```
uci set network.cellular.endpoint='4'
uci commit network
ifup cellular
```

`ckb01_qmi` はまず 3 系統の通過記録を確認します。セッションプロセスは QMI14 経由で endpoint 指定付きの WDA GET を実行し、raw-IP、QoS ヘッダなし、双方向アグリゲーションなしのみを受け入れます。他の形式の試行は行わず、読み戻し結果が一致しない場合はデータインターフェースを DOWN のまま維持します。IPv4/IPv6 は独立した WDS クライアントを使用し、クライアントとデータ handle は同一プロセスが保持して、終了時に Stop Network を行って CID を解放し IP_HW0 を閉じます。IPv6 失敗時は、明確な IP ファミリ非対応または 3GPP IPv4-only 応答の場合にのみ IPv4 へのフォールバックを許可します。その他のエラーはログを残してバックオフリトライし、MHI reset はトリガしません。起動ヘルパーは自動 MBN 切り替え、SIM ロック解除の試行、NV の変更を行いません。

## LuCI と中国本土ソフトウェアミラー

OpenWrt 公式の `luci-proto-modemmanager`、`modemmanager`、および `modemmanager-rpcd` を採用しており、「ステータス → セルラーネットワーク」からモデムを確認し、「ネットワーク → インターフェース」で ModemManager プロトコルを選択して APN、認証、4G/5G モードを設定できます。既存の `cellular` インターフェースは引き続き適合済みの `ckb01_qmi` を使用します。公式プラグインをインストールしたことは、ModemManager のデータパスが本機で検証済みであることを意味せず、2 つのバックエンドから同時にデータ接続を開始することはできません。

2026-12-02 時点で、デバイス側には公式の `luci-proto-modemmanager` 26.335.43354~8a3611e、および `modemmanager`/`modemmanager-rpcd` 1.24.0-r16 がインストール済みです。公式署名付きインデックスからオリジナルパッケージをインストールしており、独自のカスタム LuCI ページは使用していません。ModemManager の generic プラグインは `wwan0qmi0` 経由でモデムを認識し、`mhi_hwip0` と関連付けました。ベースバンドバージョン、SBM 設定、SIM、および LTE/NR バンドの読み取りに成功しています。ログイン後のステータスページは HTTP 200 を返し、ページが使用するモデム一覧、モデム詳細、SIM、位置情報の各 CGI クエリはすべて JSON を返します。この記録には ModemManager によるダイヤルアップや再起動の受け入れ検証は含まれません。

デバイスの `/etc/apk/repositories.d/customfeeds.list` には USTC（中国科学技術大学）OpenWrt ミラーが固定設定されており、`qualcommax/ipq807x` および `aarch64_cortex-a53` の `base`、`luci`、`packages`、`routing`、`telephony`、`video` インデックスをカバーしています。自動生成される公式の `distfeeds.list` はフォールバックとして保持されます。カスタム CKB01 パッケージはイメージに内蔵されており、公開ミラーには依存しません。

## CU 切り替えと復旧

本機での純正クエリ結果（2026-10-20）：

- MPSS.HI.2.0.3-00217-SDX55_CPEALL_PACK-1.576560.2.578897.2、2023-03-31。
- 現在の SBM：`bff8740b8ba4a579e5c21499b9e4f88d0773cd6f`、Commercial-SBM、0x0a011c0b。
- プリインストール CU：`3b6df21a5b1e34bf2b66357780ba035bd65d1ea3`、OpenMkt-Commercial-CU、0x0a011502、26180 バイト。
- SBM 時、DMS は LTE B1/B8/B41/B42、NR n3/n77 のみを報告し、NAS は LTE only・手動ネットワーク選択です。SIM は認識され USIM ready ですが、これ自体はネットワーク登録／通信成功の証明ではありません。
- CU XML には n41/n78 が含まれていますが、実際に利用可能かどうかは切り替え後のクエリと実機テストが必要です。

まず USB メモリを `/mnt/usb` にマウントし、本機の MBN バックアップとその SHA256 を USB メモリへ保存します。参照ダイジェストはツールに記録されており、以前この実機から読み取り専用で抽出したものです。データ通信を停止した後、以下を実行します：

```
ifdown cellular
CKB01_BACKUP_DIR=/mnt/usb/air5-backup/cu ckb01-modem profile cu
```

ツールはまず CU ID／説明／バージョン／サイズを照合し、active/pending、NAS 優先設定、DMS バージョンと機能、および参照 MBN ダイジェストを保存します（元のバックアップは上書きしません）。PDC の選択および有効化は、いずれも CID、メッセージ、および token が一致する indication を待機し、active ID を読み戻して確認します。応答成功のみでは有効化成功とみなしません。通信が途絶えたり indication が欠落した場合は、先に完全な電源断からのコールドブートを行ってから状態を読み取ってください。MHI debugfs reset は実行しないでください。

```
ifdown cellular
CKB01_BACKUP_DIR=/mnt/usb/air5-backup/cu ckb01-modem profile restore
```

保存された元の PDC ID と NAS 優先設定を復元し、読み戻して確認します。純正 IPQ システムでは、同梱のスタンドアロン ARM 復旧ツール（USB 内の `ckb01-oem-recover-aarch64-linux-gnu`（IPQ 用）または `ckb01-oem-recover-arm-linux-gnueabi`（モデム用）および `original-profile.json`）を使用できます。ツールはバックアップ内の元の PDC ID のみを復元可能で、NV やベースバンドの書き込みは行いません。使用法：`./ckb01-oem-recover-aarch64-linux-gnu /mnt/usb/air5-backup/cu/original-profile.json`。QRTR サービスが利用可能である必要があります。NAS 優先設定の復元は完全版 OpenWrt ツールで行われ、スタンドアロンツールは PDC の復元と active ID の照合のみを行います。

## n78 と受け入れ検証

CU が正常に動作した後に、まず DMS/NAS/UIM/PDC を記録します。DMS が n78 を報告する場合にのみ、以下を実行します：

```
ckb01-n78-test 300 > /mnt/usb/air5-backup/cu/n78-test.log 2>&1
```

一時的に NR SA/NSA を n78 に制限し、NSA アンカー用に LTE を維持します。テスト終了時に元のバンドマスクと LTE/NR 自動選択を復元します。実際の NR サービングセル／バンドと同一セッションでのトラフィックを同時に記録する必要があります。LTE へのフォールバックは個別にマークしてください。

実機チェックリスト：コールドブート 3 回、ウォームリブート 3 回、管理 ping および読み取り専用クエリ、セルラー IP／DNS／HTTPS、Wi-Fi クライアント経由のセルラーインターネット接続、有線バックアップ、最低 30 分の通信接続およびリセット／MHI／AP／ポート検査。カバレッジまたは証拠が不足している項目は「受け入れ待ち」として記録します。

## 純正モデムコマンドと ADB 管理

イメージにはデフォルトで隔離された純正コマンド／ファイルプロキシクライアントおよび依存関係が含まれています。`ckb01-oem exec 'id; uname -a'` でモデムコマンドを実行し、`ckb01-adb shell` でオンデマンドにモデム RAM 上の TCP ADB を有効化し、`ckb01-adb disable` で元の adbd サービスと GPIO92 を復元します。この経路は IP_SW0 管理ネットワークに依存し、DIAG やセルラーのダイヤルアップには依存しません。完全な操作手順、復旧、および受け入れ境界については [CKB01_OEM_MANAGEMENT.md](CKB01_OEM_MANAGEMENT.md) を参照してください。

## ビルド

ローカルパッケージは `libqmi`、`libqrtr-glib`、`libjson-c`、および完全な QMI メッセージセットを使用します。ダウンロードキャッシュと ccache キャッシュを引き続き使用しますが、ドライバの変更時にはカーネルの再ビルドが必要です。FIT 検証では、実際に initramfs に組み込まれたツール、プロトコル、モジュール、依存関係、さらに既存のハッシュとメモリ境界をチェックします。すべての検証失敗は警告のみにとどめ、元の ITB、利用可能な IMG、およびログのアップロードを継続します。実際のコンパイルエラーのみ個別に失敗とします。
