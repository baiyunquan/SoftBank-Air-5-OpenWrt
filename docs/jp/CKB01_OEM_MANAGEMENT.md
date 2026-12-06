# CKB01：OpenWrt からの純正 SDX55 Linux 管理

この機能は `ckb01-oem-tools` により提供され、CKB01 イメージにデフォルトで組み込まれます。SDX55 は引き続き独自の純正 Linux を実行しています。OpenWrt に SSH ログインして得られるのは IPQ の root であり、以下のツールは MHI 管理ネットワーク経由でモデムの root にアクセスします。

## モデムコマンドとファイル転送

```sh
ckb01-oem status
ckb01-oem network
ckb01-oem exec 'id; uname -a; cat /sys/devices/soc0/machine'
ckb01-oem exec 'uname -a > /tmp/air5-module-info.txt'
ckb01-oem pull /tmp/air5-module-info.txt /tmp/air5-module-info.txt
ckb01-oem push /tmp/air5-module-info.txt /tmp/air5-module-info-copy.txt
```

`exec` は **1 つのシェルコマンド文字列**を受け取り、SDX55 の stdout、stderr、および終了コードを返します。コマンドはモデム側 root コンテキストで実行されます。ファイル操作の引数順は `pull リモート ローカル`、`push ローカル リモート` です。

純正互換インターフェースも保持しています：

```sh
oatprsync -e 169.254.10.2 'uname -a > /tmp/module.txt'
oatprsync -g 169.254.10.2 /tmp/module.txt /tmp/module.txt
```

オリジナルの `-e` はコマンド出力を直接取得しないため、日常的には `ckb01-oem exec` の使用を優先してください。プロキシコマンドは TCP21666/cmdagentd を、ファイル転送は TCP20208/oatprsyncd を使用します。

タイムアウトはプロキシ呼び出し 1 回につきデフォルト 30 秒で、明示的に調整できます：

```sh
CKB01_OEM_TIMEOUT=120 ckb01-oem exec '你的耗时命令'
```

転送タイムアウトや Ctrl-C を行ってもリモートコマンドの停止は保証されず、ツールはコマンドを自動再送しません。終了コードを取得できなかった場合は、モデム側の `/tmp/ckb01-oem.*` 証拠ファイルの場所を報告します。大きなファイルは `exec` 経由で別の一時出力を生成するのを避け、直接 `pull`/`push` を使用してください。

## ADB：有効化、シェル接続、復旧

```sh
ckb01-adb enable
ckb01-adb status
ckb01-adb shell
ckb01-adb shell 'id; uname -a'
ckb01-adb pull /tmp/air5-module-info.txt /tmp/adb-module-info.txt
ckb01-adb push /tmp/adb-module-info.txt /tmp/adb-module-info-copy.txt
ckb01-adb disable
```

`shell`/`pull`/`push` は必要に応じて自動的に `enable` を呼び出します。純正 adbd の TCP エンドポイントはモデム管理アドレス `169.254.10.2:5555` であり、OpenWrt 上の標準 adb クライアントが接続を担当します。モデムの Linux シェルを提供し、USB 列挙や DIAG ノードには依存しません。

`enable` の動作：

1. ボード型番と PCI 親デバイスから IP_SW0 を検出し、169.254.10.1/24 を設定します。QMI、IP_HW0、または SIM の通信成功を待つ必要はありません。
2. 純正コマンドプロキシ経由で SDXPRAIRIE/ARMv7/root の身元を照合します。
3. 制御スクリプトと ARMv7 プロパティライブラリをモデムの `/tmp/ckb01-adb` にアップロードします。アップロードには一時ファイル作成後の rename を使用し、adbd にマッピング中の共有ライブラリが切り詰められるのを防ぎます。
4. 初回有効化時に、元の adbd サービスが稼働中かどうかおよび GPIO92 の方向／値を記録し、元のサービスを一時停止して、`LD_PRELOAD` 付きで**未改変の純正** `/sbin/adbd` を起動します。
5. プロパティライブラリは `service.adb.tcp.port` にのみ 5555 を返し、その他の `property_get` は純正のデフォルト値動作を維持します。純正の `property_set` は空実装であるため、通常の `adb tcpip` では TCP を有効化できません。
6. 接続してモデムの id/uname を表示します。重複有効化では同一プロセスと初回スナップショットを再利用します。実行中の payload バージョンが新しいファイルと異なる場合は、先に `disable` してから再度 `enable` するよう求めます。

`disable` は本ツールの `LD_PRELOAD` マーカーを持ち、PID/exe が一致する一時 adbd のみを終了させ、その後スナップショットに従って元のサービスと GPIO92 を復元します。純正の `/etc/launch_adbd` 自身が GPIO92 を 1 にセットするため、サービス復元後に以前記録した GPIO 状態も復元します。GPIO104/105 の変更、USB composition の自動変更、systemd enable 状態の変更は行いません。

ADB はデフォルトで **OpenWrt 起動時に自動有効化されません**。モデムの再起動／電源断後は `/tmp` が消去され、純正の起動サービスが通常どおり動作します。必要に応じて再度 `enable` を実行してください。OpenWrt 単体の再起動でモデムが再起動していない場合、モデム上の初回スナップショットは引き続き利用可能です。

本機能は EDL、再起動、MHI reset、SIM ロック解除、NV やフラッシュの書き換えを自動実行しません。ユーザーが root shell で手動入力したコマンドは通常のシェルセマンティクスに従って実行されます。

## PC からの利用

対話型シェル：

```sh
ssh -t root@192.168.5.1 ckb01-adb shell
```

PC 上の ADB を使用したい場合は、まず OpenWrt で `enable` を実行してからトンネルを張ります：

```sh
ssh -N -L 127.0.0.1:15555:169.254.10.2:5555 root@192.168.5.1
# PC の別ターミナルにて
adb connect 127.0.0.1:15555
adb -s 127.0.0.1:15555 shell
```

## ランタイムライブラリ、由来、および再ビルド

- 純正 AArch64 クライアントと旧版の musl/OpenSSL/C++/RPC 依存ライブラリは `/usr/lib/ckb01-oem/runtime` に配置され、`/usr/bin/oatprsync` がこのプライベートローダを明示的に呼び出します。OpenWrt のグローバルライブラリは置き換えません。
- 依存閉包には純正 ELF のすべての `DT_NEEDED` 依存が含まれ、さらに `libconfigapi` が `dlopen` でロードする `libz.so` を追加しています。
- ART、SIM/NV、IMEI、パスワード、および各個体固有の設定ファイルは含まれません。
- OpenWrt ネイティブパッケージ依存：`ckb01-modem`、`adb`、`coreutils-timeout`、`jsonfilter`、`ip-full` およびビルドシステムが解決する依存関係。`coreutils-timeout` の実際のバイナリパスは `/usr/libexec/timeout-coreutils` です（[上流パッケージ定義](https://github.com/openwrt/packages/blob/master/utils/coreutils/Makefile) を参照）。
- 純正ランタイムライブラリの SHA256 マニフェストは `/usr/share/ckb01-oem/runtime-provenance.json` に、ARMv7 payload マニフェストは同ディレクトリの `adb-payload.json` にインストールされます。
- 本版の 13 個の純正ランタイムファイルは 2026-10-21 時点で実機 IPQ システム（Linux 4.4.60、2023-04-01 ファームウェア）から取得し、デバイス側 SHA256 を 1 ファイルずつ照合しました。古いローカルバックアップのライブラリとはバージョンに差異があるため、現在のクライアントと混在させていません。

ローカルの純正 IPQ バックアップから依存関係を収集し直す場合：

```sh
python3 scripts/ckb01-oem-bundle.py --source-root /path/to/extracted_root \
  --source-label '固件版本与提取日期'
```

ARMv7 プロパティライブラリを再コンパイルするにはホスト側に clang/lld が必要です：

```sh
sh packages/ckb01-oem-tools/payload/build.sh
```

成果物が変化した場合は、`payload/provenance.json` の SHA256 と size も同時に更新し、ハードウェア受け入れ状態を記録し直してください。ARMv7 ライブラリは SDX55 ロード専用であり、IPQ AArch64 ツールチェインで代替コンパイルすることはできません。パッケージでは純正ハッシュを保持するため自動 strip を無効にしており、AArch64 strip で ARMv7 payload を処理することも避けています。

## 状態確認とトラブルシューティング

```sh
ckb01-modem discover
ckb01-oem status
ckb01-adb status
ckb01-oem exec 'cat /tmp/ckb01-adb/adbd.log'
ckb01-diag /tmp/air5-diag.tar.gz
```

- `discovery` の `ok=false` は QMI／データインターフェースが未準備なだけの場合があります。management インターフェースが存在する限り、本ツールはモデム管理経路を確立できます。
- IP_SW0 が存在しない場合、ツールはエラーを出力して終了し、リセットをトリガしたり他のボード型番用パラメータを適用したりしません。
- プロキシサービスに到達できない場合は、まずログを保持して管理リンクを確認してください。モデムの自動再起動は行いません。
- 本ツール管理外かつ元の adbd サービスに属さない adbd プロセスを検出した場合、強制終了は行いません。
- リモート側の一時復旧スクリプトは純正 IPQ 環境から手動呼び出しが可能です：`oatprsync -e 169.254.10.2 '/bin/sh /tmp/ckb01-adb/control.sh stop'`。モデムが再起動して `/tmp` が消去された場合、そのスクリプトは存在しなくなり、純正サービスは通常起動によって復元されます。

`ckb01-diag` はローカルの管理検出および payload 情報のみを収集し、ADB を自動有効化することはありません。

## 既存の OpenWrt へのユーザー空間オーバーレイパッケージ導入

完全な新イメージではすべての依存関係が自動インストールされます。個別に生成した `ckb01-oem-management-overlay.tar.gz` を使用する場合、これには OEM ランタイム、制御スクリプト、および ARMv7 payload が含まれますが、**OpenWrt ネイティブの adb/timeout 等のパッケージは含まれません**。既存システムには `ckb01-modem` が既に含まれているはずであり、実行中のファームウェアに一致するパッケージソースから追加インストールしてください：

```sh
apk add adb coreutils-timeout jsonfilter ip-full
mkdir -p /tmp/ckb01-oem-install
tar -xzf /tmp/ckb01-oem-management-overlay.tar.gz -C /tmp/ckb01-oem-install
sh /tmp/ckb01-oem-install/install.sh
```

`opkg` を使用するファームウェアでは対応する `opkg install` を使用します。インストールスクリプトはまず CKB01 ボード型番、依存関係、およびアーカイブファイルのダイジェストを確認し、依存関係が不足している場合は終了して、不完全な環境へ中途半端にツールを書き込むことはしません。インストール自体によってモデムの ADB が有効化されることはありません。RAM ルートへのオーバーレイ導入はホスト再起動で失われますが、永続ルートまたは本パッケージを含む新ファームウェアではツールが保持されます。

ビルド PC でオーバーレイパッケージを生成する場合：

```sh
python3 scripts/ckb01-oem-bundle.py --overlay /path/to/ckb01-oem-management-overlay.tar.gz
```

## 受け入れ境界

プロパティライブラリは以前この実機の SDX55 上で TCP ADB ARMv7 root shell の取得に成功しており、この記録は payload の実現可能性を証明しています。新たに追加されたファームウェアパッケージ、コマンド出力ラッパー、および完全な有効化／復旧フローについては、本変更を含む新しい OpenWrt を実機で起動した後に受け入れ検証を行う必要があり、以前の一時的な実験結果をもって新版ファームウェアが合格済みであるとみなすことはできません。CI は実際の initramfs 内容と不変ランタイムハッシュをチェックし、失敗時は警告のみを出して元の ITB、利用可能な IMG、およびログのアップロードを継続します。

## PCIe DIAG と EFS

`ckb01-diag-efs` を新たに追加し、デフォルトで S97 サービスによりモデムの純正 PCIe ルーティングを有効化します。`status`、`enable`、`disable` および読み取り専用 EFS `ls/stat/pull/backup` をサポートします。具体的なコマンド、終了時の復旧、および実機テスト記録については [DIAG/EFS ドキュメント](CKB01_DIAG_EFS.md) を参照してください。従来の `ckb01-diag` は引き続き受動的な収集エントリポイントであり、これによって DIAG が有効化されることはありません。
