# CKB01 セルラー管理と DIAG EFS

## 確定済みの通信経路

- PCIe0 は既存の SoC GICv2m を使用して MSI を受信します（ソース修正コミット `afc8fcf3`）。同一カーネルでの DWC/GICv2m 切り戻し試験により、これにより OEM IPA 完了割り込みが復旧することが証明されています。詳細は [MSI 実験](CKB01_MHI_GICV2M_20261023.md) を参照してください。ソフトウェアによるイベント消費はデフォルトで無効です。
- `ckb01-modem` は QMI14 / QRTR 経由でモデムに問い合わせ、`ckb01-oem` は IP_SW0 コマンド／ファイルプロキシ経由で SDX55 Linux を操作します。DIAG はこれらのエントリポイントとは独立しています。
- `ckb01-modem discover` に `diag` フィールドを追加し、CKB01 に一致する PCI 親デバイスから `qcdm` ポートを検出します（`wwan0` 固定ではありません）。DIAG が欠落していても従来の管理検出は失敗しません。

## デフォルトの起動時 PCIe DIAG 有効化

`ckb01-oem-tools` は `S97ckb01-diag-route` をインストールします。サービスは IPQ 上で非同期実行され、30 秒ごとにモデムへの接続を試行します：

1. `oppo,ckb01` および `17cb:0306 / 17cb:010c` に対応するデバイスを確認します。
2. 既存のコマンドプロキシを通じて、モデム側が root / ARMv7 / SDXPRAIRIE であることを確認します。
3. SDX55 の `/tmp` にルーティング制御スクリプトを配置し、純正 `test_diag` の検証済み SHA256 を照合します。
4. 純正 `/usr/bin/test_diag -p 7` を起動し、`/dev/diag` セッションを維持します（これは純正 `pcie-diag` スクリプトの仕組みです）。
5. IPQ から実際の DIAG ノードへ EFS HELLO を実行し、成功した後に `/tmp/ckb01-diag-efs.status` へ `ready` 状態を書き込みます。

ノードの発見のみ、またはプロセスの存在のみでは成功とマークしません。失敗時は有線および Wi-Fi 管理を維持したままログを出力してリトライし、MHI reset、NV 書き込み、PDC 切り替えは行いません。

モデムの `/data/debug_transport.conf`、起動サービス、GPIO、およびベースバンドは元のまま維持されます。ルーティングプロセス終了後、カーネルは純正のデフォルトルーティングへ戻ります（本機にて デフォルト USB -> 一時 PCIe -> USB を検証済み）。プロセス終了や管理リンク障害時の復旧結果は実機クエリで確認し、ローカルのステータスファイルで検証を代替しません。

### コマンド

```sh
ckb01-modem status
ckb01-modem --device qrtr probe --transport-only
ckb01-oem exec 'id; ls -la /data /usr/lib/oppo'

ckb01-diag-efs status
ckb01-diag-efs hello
ckb01-diag-efs ls /
ckb01-diag-efs ls /policyman
ckb01-diag-efs ls /nv/item_files
ckb01-diag-efs stat /policyman/hardware_band_filtering.xml
ckb01-diag-efs pull /policyman/hardware_band_filtering.xml /tmp/hardware_band_filtering.xml
```

`pull` のローカル保存先は未存在でなければならず、リーダーは既存の最終ファイルや `.partial` を上書きしません。`backup PATH LOCAL` はアクセス可能な論理 EFS ファイルツリーをエクスポートするものであり、NAND 生イメージやアトミックなスナップショットとして扱うことはできません。保護パスの拒否はエラーとして記録されます。

```sh
# 現在の起動サイクルで無効化；バックグラウンドリトライとサービス restart でもこの状態を保持
ckb01-diag-efs disable

# 明示的に再有効化
ckb01-diag-efs enable

# 次回以降の起動時にも自動有効化しない
/etc/init.d/ckb01-diag-route disable
/etc/init.d/ckb01-diag-route stop

# デフォルトの起動時動作に戻す；今回すでに手動で disable していた場合は別途 enable を実行
/etc/init.d/ckb01-diag-route enable
/etc/init.d/ckb01-diag-route start
ckb01-diag-efs enable
```

ローカルロックにより本ツールの読み取り、起動／停止、およびバックグラウンド HELLO を直列化します。重複して enable した場合は同一のモデム側 PID を再利用します。PID の再利用によって別プロセスを誤殺しないよう、PID、起動時刻、コマンドラインを同時に照合します。純正プロセスのコマンドラインには末尾の NUL がない場合があり、実機で検証済みかつリグレッションテストでカバーされています。モデム側プログラムのダイジェストが一致しない場合、または本ツール管理外の既存の `test_diag` が存在する場合は引き継ぎを拒否します。

停止には管理プロキシが到達可能である必要があります。サービス停止時はまず停止マーカーを設定し、実行中のバックグラウンドステップがロックを解放するまで最大 30 秒待機してからモデム側のプロセスを停止します。疎通不能またはロック待機タイムアウトの場合、停止処理は「未確認」と報告し、モデムをリセットしてエラーを隠蔽することはしません。他のプログラムで同じ DIAG ノードを並列に直接読み取ると本ツールのロックをバイパスするため、事前に既存セッションを協調して閉じる必要があります。

## パッケージと検証

- `/usr/sbin/ckb01-diag-efs`：ホスト側の有効化／無効化、クエリ、および EFS クライアント。
- `/usr/libexec/ckb01-diag-reader`：OpenWrt ターゲット向けにコンパイルされた C リーダー。HDLC CRC、応答照合、ディレクトリおよびファイル読み取りチェックをサポートします。プロトコル実装は本プロジェクト既存の `tools/diag_efs_read.c` に由来し、`qcdm-efs2` コミット `309997a175f895f44908b6d2878c9c4813044f89` を参照しています。
- `/usr/lib/ckb01-oem/diag-route-control.sh`：モデムの RAM へ送信するルーティングプロセスコントローラ。
- `/etc/init.d/ckb01-diag-route`：procd サービス。シャットダウン時にネットワーク切断前へモデム側プロセスの停止を試行します。

リーダーは DIAG バージョン、HELLO、STAT、READLINK、OPENDIR/READDIR/CLOSEDIR、読み取り専用の OPEN/READ/CLOSE のみを実装しています。EFS/NV 書き込み、再起動、または EDL 操作は実装していません。

FIT verify は実際のインストールパスをチェックし、スクリプト内容を比較し、fixture も同期更新されます。検証は引き続き advisory（警告のみ）であり、元の ITB、利用可能な IMG、およびログのアップロードには影響しません。従来の `ckb01-diag` はローカルの DIAG 状態を収集するのみであり、これによってルーティングを有効化したり管理ネットワークインターフェースを変更したりすることはありません。

## 2026-10-23 実機テスト

シリアルコンソール、ソフトウェア消費、MHI reset を使用せず、SSH `root@192.168.5.1` 経由で完了：

- セルラーマネージャの 10 種類のクエリに成功：DMS バージョン／バンド、UIM、NAS 優先設定／登録／RF／システム／信号、PDC 現在の設定および一覧。
- 純正プロキシは SDX55 uid0 / ARMv7 / 4.14.206-perf を返し、Linux ファイルの一覧取得が可能。
- モデムローカル `/dev/diag`：EFS HELLO、ルートディレクトリ 35 エントリ、39 フレーム、CRC エラー 0。
- IPQ MHI DIAG：PCIe ルーティング有効化後にルート 35 エントリ、policyman 8 エントリ、nv/item_files 15 エントリを一覧取得、CRC エラー 0。DIAG RX ER3 割り込みが 0 から 39 に増加。
- 741 バイトの `hardware_band_filtering.xml` を実際に読み取り、SHA256：`8213e7d173cebf44feda35da3d251b06c66743366a59092a2d7e759a2a260f00`。
- 一時的な純正ルーティングプロセスを終了すると、MHI EFS HELLO はタイムアウトに戻り、ルーティング条件が証明された。永続設定のダイジェストは変化なし。
- 新しくパッケージングされたスクリプトは現在のシステム上で enable、重複 enable、ls、disable、および procd 動作を検証済み。新しい完全イメージでのコールドブート受け入れ検証は引き続き必要。

完全な生の現場データはローカルプロジェクト `research/ckb01-control-diag-20261023/` に保存されています。セルラー通信の成功はネットワーク登録成功を意味するものではありません。今回のテストでは SBM/CU、SIM ロック、バンド、ダイヤル設定を変更しておらず、n78 やセルラー通信を合格とはしていません。

以前、モデムの診断用 debugfs ファイル群を読み取っている間に純正コマンド／ファイルサービスの停止が発生しました。具体的原因は未証明であり、コールドブート後に復旧しました。新サービスではこのファイル群を読み取りません。

コミット前にさらに以下を検証：手動 disable 後の restart でも無効状態が維持されること；明示的な enable 後に復旧すること；重複 enable で同一 PID が使用されること；無効化後に `_step` が再起動しないこと；procd サービスが稼働中であり、S97/K10 リンクが存在すること；新クライアントで読み取った 741 バイトのファイルが前述のダイジェストと一致すること。モデムの永続設定ダイジェストは `aa58088040b7de83054e3dcc50b4770fa4bd3af58dafc44835d812acab910edc` を維持。実機のサービスは再有効化済み。コミット前の自動テスト 101 項目すべてに合格（停止時に既存のバックグラウンドステップがロックを保持しているケース、コントローラアップグレード、手動無効化、PID 再利用、HDLC HELLO、実際のインストールパスをカバー）。新しいフルイメージの再ビルドおよびコールドブート受け入れ検証は未実施。
