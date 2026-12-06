# CKB01 SDX55：14 スロットメインライン MHI 版

2026-10-22。固定 OpenWrt `a0d3cabc052f9c3c19a0abe2b2633195f703bccc`、Linux 6.18.55。
本ラウンドの完了条件は Actions がビルドに入ることとし、**デバイスの書き込みおよび再起動は行わない**。以下のドライバ動作はソースコード検査およびビルド検査を実施済みであるが、新ファームウェアの実機通信および安定性については引き続き受け入れ検証待ちである。

## 受信・起動および障害処理

- `oppo,ckb01` + `17cb:0306 / 17cb:010c` のみが本設定を選択し、その他のデバイスは従来のマッチングを維持する。
- メインライン core イベントパーサ、`mhi_net`、WWAN QMI、QRTR、および `libqmi` を維持する。通常 RX は `client_managed=false` とし、QSDK NAPI コンシューマはロードしない。
- 純正 291 の 14 スロットを完全に保持する。8/12/13 は要素数ゼロの offload プレースホルダであり、メインラインはこれらに対する通常バッファおよび IRQ 要求をスキップする。4/6 は MSI5 を共有し、5/7 は MSI6 を共有する。既存の IRQ 割り当て、`IRQF_SHARED`、およびベクタ数の切り上げを維持する。
- リング 0 はメインラインの制御イベントパーサを使用する。ソフトウェアチャネルは 64 要素、IP_HW0 は UL512/DL1024、32 ビット DMA、60 秒制御タイムアウト、MRU16384 とする。
- `mhi_net` はインタフェース登録時に prepare せず、`ndo_open` 時に prepare して RX refill を開始する。stop 時は refill をキャンセルし、unprepare してフラグメントを解放し、失敗時ロールバックおよび `remove` と対にする。`IP_SW0` を先に開き、`IP_HW0` を後に開く。
- no-M3 に固定し、`MISSION_MODE` では runtime suspend を再許可しない。システム全体の suspend/hibernate は `EBUSY` を返す。
- 起動時に実際の EE、MHI 状態、および READY を記録する。`AMSS` が観測されており、上流の正規 READY ハンドシェイクを保持する。`SBL`/`EDL`/`RDDM` などは通常起動として扱わず、SBL のダウンロードや状態の偽装も行わない。**SBL 専用の READY エントリが必要であることを示す実測証拠がまだないため、本版ではこの例外を有効化しない**。SSR GPIO は操作しない。
- ヘルスチェック、PCI recovery、AER、reset コールバック、runtime resume 障害は同一の初回障害処理へ集約する。core `SYS_ERR` および SoC reset 要求も制限する。初回障害では PCI コンフィグのリードバック、キャッシュされた EE/PM、リングポインタ、および各リング最大 4 件の生イベントを保存した上で以降の doorbell を阻止し、SoC/PCI ファンクションリセットを自動要求しない。外部からの強制 PCI リセットはドライバが阻止できる範囲外である。
- 障害スナップショットでは BAR を読み取らず、リンク断後の診断でアクセス不能な MMIO へ再アクセスすることを避ける。通常停止／シャットダウン時には引き続きリソースを回収する。復旧に debugfs reset を使用せず、ログを保存してコールドブートする。この制限はモジュール自身のウォッチドッグ無効化を意味しない。管理リンク失敗時は、純正ハートビートが回復するか別途確認する必要がある。

| チャネル | イベントリング |
| --- | --- |
| DIAG4/5 | 1/3 |
| QMI14/15 | 1/2 |
| QMI1 16/17 | 3/3 |
| IPCR20/21 | 2/2 |
| IP_SW0 46/47 | 4/5 |
| IP_HW0 100/101 | 6/7 |

## ソフトウェア先行の 120 秒ウィンドウ

`discover.ok` は正当なボード種別、PCI、およびソフトウェアインタフェースの列挙のみを示し、`data_present` は `IP_HW0` の出現有無を単独で記録する。いずれも通信がすでに成立していることを意味しない。

起動ヘルパーは以下を並列かつ個別の時間制限付きで実行する：

1. `IP_SW0` に `169.254.10.1/24` を設定し、管理 ping および `ckb01-oem exec 'uname -r'` を実行。
2. QMI14 `probe --transport-only` で DMS revision および UIM を照会。
3. QRTR 動的サービス検出により、同一の読み取り専用照会を独立して実行。

SIM エラーは生の応答を保持するが、DMS 成功を覆い隠さない。3 経路すべてが通過した場合のみ `/tmp/ckb01-modem-ready.json` を公開し、データインタフェース出現後に `netifd` がこれを開く。完全な worker（ネットワークインタフェース open を含む）は `timeout` プロセスグループ内で実行され、監視プロセスは期限付きのポーリングのみを行い、ready 公開前に残り時間を再確認する。期限到来時はプローブプロセスグループを終了する。タイムアウト時は各経路の JSON、stderr、完了済みタスクの rc、管理 ping、および RPC 結果を保持し、有線／Wi-Fi 管理を維持し、rescan や reset は行わない。`netifd` もこのゲートを確認し、早期の `ifup` による順序バイパスを防ぐ。重複起動時に重複セッションを作成しない。

2026-10-20 の実機測定では endpoint `type3/interface4` であった。ダイヤル前に QMI14 経由で再度 WDA GET を行い、raw-IP、QoS ヘッダなし、双方向アグリゲーションなしを要求する。一致しない場合は停止し、フォーマット総当たり試行は行わない。APN `3gnet`、セルラー metric 10、有線 WAN metric 20、および既存の LAN/Wi-Fi を維持する。自動 MBN 切替、SIM ロック解除、NV 変更は行わない。

診断：`ckb01-diag` は独立したトランスポートプローブ、管理記録、host contexts（debugfs 利用可能時）、PCI 属性、ログ、およびインタフェースカウンタを収集する。`ckb01-modem probe` の完全照会は引き続き手動呼び出し可能である。

## 出典

- 実機 291 FIT から抽出した DTB：SHA256 `11055f414882a74df936cc9559b6d6414bfe182c7b282fa95ed15369fa4f41d6`。MHI サブツリーは純正 live DTB の 43 ノードと一致する。全 14 スロットの要素数、moderation、MSI、doorbell、hardware/offload はすべてこの DTB に由来する。
- [QSDK5.4 QTI コントローラ](https://github.com/felix-fly/qsdk-12/blob/01a4f08eea799d81f1af9c1eceb9a1e4c20d9f51/qca/src/linux-5.4/drivers/bus/mhi/controllers/mhi_qti.c)：共有 MSI、PM、および起動機構の参照元；ローカル SHA256 `1300842bedb7c0315e9a4000bfc3b401b1d01f33502b9ceda450ee65cf7f337f`。
- [QSDK5.4 ネットワーククライアント](https://github.com/felix-fly/qsdk-12/blob/01a4f08eea799d81f1af9c1eceb9a1e4c20d9f51/qca/src/linux-5.4/drivers/bus/mhi/clients/netdev.c)：インタフェース open/stop および RX バッファライフサイクルの参照元；ローカル SHA256 `97d8bf86842c76c1c5c8354c840473adedefcd21a7f9eccd128346fa2f7bdadd`。メインライン既存の refill を採用し、別個のパーサや NAPI は複製していない。
- endpoint 生応答およびツール要約：[endpoint-evidence.json](../../packages/ckb01-modem/files/endpoint-evidence.json)。これらは既存の純正証拠であり、本版 OpenWrt における通信成功の証明ではない。

## 検査および受け入れ記録

- 実機純正読み取り専用対照：4.4.60、`AMSS`/`M0`、M3 カウント 0；管理 ping は 2 回成功。書き込み、再起動、モジュール設定変更は未実施。
- ローカル：OEM チャネル／14 スロット設定検査、部分列挙、独立プローブ、SIM エラー分離、重複初期化、`netifd` ゲート、WDA フォーマット拒否、および実 FIT 内容フィクスチャ；Linux 6.18.55 の MHI core/PCI、`mhi_net`、WWAN オブジェクトの ARM64 clang コンパイル完了。
- Actions は既存のダウンロード、host tools、外部ツールチェーン、および ccache を使用して変更済みカーネルおよびファームウェアを実際に再ビルドする。FIT 検査では実際に埋め込まれたツール、依存関係、スクリプト、および endpoint 証拠を確認し、verify 失敗時は警告のみとして生 ITB、利用可能な rootfs/IMG、およびログをアップロードする。コンパイル失敗は別途報告される。
- **実機受け入れ待ち**：同一ビルドでのコールドブート 3 回、ウォームブート 3 回、3 経路制御応答、`IP_HW0` 送受信、30 分稼働、ならびに SIM 許可後のセルラーアドレス／DNS／HTTPS／クライアント接続。有線およびデュアルバンド AP も併せて記録する。列挙、制御、セルラー登録、LTE、n78 は個別に判定し、SIM ロックやカバレッジ不足をドライバの結論として代用しない。
