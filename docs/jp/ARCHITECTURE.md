# アーキテクチャ

## ワークフロー

| ワークフロー | ビルド対象 | リリース |
|---|---|---|
| `build.yml` | openwrt-ppe-nss の `ppe-nss`、6 グループ | `ppe-nss-*`（ビルドごとに新規作成） |
| `lint.yml` | なし | ワークフローやスクリプトの変更時に `actionlint`、`shellcheck`、`yamllint` を実行 |
| `custom.yml` | `[build]` Issue ごとに 1 イメージ（リリースの ImageBuilder からビルド） | `custom-<issue>-<run>` プレリリース（7 日後に削除） |
| `pages.yml` | なし | `gh-pages` 上のイメージピッカーを再公開 |

## build.yml パイプライン

```mermaid
flowchart LR
    check --> release --> build --> publish --> prune --> feed
    check --> stats
```

| ジョブ | スクリプト | 内容 |
|---|---|---|
| `check` | `scripts/check-updates.sh` | 両リポジトリの `ppe-nss` ref をコミットに解決します。スケジュール実行では、最新リリースに両方のコミットがすでに記録されている場合ビルドをスキップします。Push および手動実行では常にビルドします。 |
| `stats` | `scripts/download-stats.sh` | `stats` ブランチ上のダウンロード数バッジを更新します（削除済みのリリースも含む）。 |
| `release` | | ドラフトリリースを作成し、ソースコミットを含むリリースノートを記述します。 |
| `build` | `scripts/prepare-build.sh` | グループごとに 1 ジョブ。解決されたコミットでソースをチェックアウトし、feeds・パッチ・設定・オーバーレイをセットアップしてキャッシュを復元し、ビルドを実行します。sysupgrade イメージ、`sha256sums-<group>.txt`、`config-<group>.buildinfo`、スタンドアロン ImageBuilder `imagebuilder-<group>.tar.zst`、オーバーレイ `files-<group>.tar.gz` をドラフトへアップロードし、ターゲットパッケージ・`profiles.json`・マニフェストをワークフローアーティファクトとして保存します。 |
| `publish` | | すべてのジョブが成功した場合にドラフトを公開し、latest としてマークします。いずれかのジョブが失敗した場合、ドラフトを削除します。 |
| `prune` | `scripts/prune-releases.sh` | プレフィックスごとに最新の `KEEP` 件のリリースを保持します。 |
| `feed` | `scripts/publish-site.sh` | 各ビルドのターゲットパッケージ（カーネル、すべての kmod、すべての非共有パッケージ、署名済み `packages.adb`）を `gh-pages` の `<tag>/<group>/`（イメージ内の `997-kmod-feed` uci-defaults が参照）にプッシュし、存在しなくなったリリースのフィードを削除し、`releases.json` および `<tag>/boards.json` を含むイメージピッカー（`site/`）を生成します。 |

## イメージピッカー、カスタムイメージ、アップデート

`gh-pages` がイメージピッカーです。`releases.json` がリリース一覧を保持し、`<tag>/boards.json` がボードおよびグループごとの sysupgrade イメージ、チェックサム、イメージのパッケージ一覧を保持します。`site/` が変更されると `pages.yml` がピッカーを再公開します。

カスタムイメージは、ピッカーが入力する `custom-build.yml` フォームからの Issue です。`custom.yml` は `scripts/custom-request.py` でこれを検証し、そのリリースのオーバーレイファイルを使ってそのリリースの ImageBuilder 内で `make image` を実行し、イメージを `custom-<issue>` プレリリースに添付して Issue に返信し、Issue をクローズします。日次実行により、7 日より古いカスタムプレリリースは削除されます。

各イメージには `/etc/ppe-release`（タグ、グループ、サイト、リポジトリ）が含まれます。`ppe-update` は `releases.json` と `boards.json` を読み取り、自身のボードとグループに対応する最新イメージを書き込み（自動アップデートでは、公開から待機期間を経過した最新のものを選択）、再起動後に `/etc/apk/world` のうち新イメージに含まれないパッケージを再インストールします。書き込み前には、空の apk ルート内で新リリースのフィードに対してこれらのパッケージの依存関係を解決し、インストールできないものがある場合は停止します。再起動後も失敗するパッケージは `/etc/ppe-update/packages` および LuCI ページに一覧表示されたままになり、残りのパッケージはインストールされます。`/lib/upgrade/keep-apk-conffiles.sh` は、tailscale の状態ファイルなどパッケージが実行時に作成する設定ファイルを sysupgrade バックアップに追加します（通常は apk がチェックサムを記録したファイルのみがバックアップ対象になります）。

## 設計上の選択

- **All or nothing（すべて成功かすべて破棄か）。** 1 つのリリースにすべてのボードを含めます。1 つのグループだけが失敗した状態で部分的なリリースを公開すると「このボードはサポートされていない」と誤認されるため、1 つでもジョブが失敗した場合はドラフト全体を破棄します。
- **1 つのイメージに両方のファームウェア系列を同梱。** イメージには NSS ファームウェア 12.5 と 11.4 の両方が含まれ、デフォルトでは 12.5 で起動します。802.11s メッシュでは `nss-wifi.general.firmware` により 11.4 が選択されます。
- **RAM 容量によるグループ分け。** ath11k のメモリプロファイルはイメージ全体に対してビルド時に固定されるため、RAM 容量が同じボード同士でしかビルドを共有できません。
- **再現可能な入力。** `SOURCE_DATE_EPOCH` にはチェックアウトしたソースのコミット時刻を用い、`TZ=UTC`、`LC_ALL=C`、および固定の kbuild ユーザー・ホストを設定します。イメージはブランチ先端に追従するため、各ビルドでは 1 つのコミットに固定されますが、次のビルドでは新しいコミットへ進みます。
- **キャッシュ。** 検証済みのソースダウンロードと ccache は実行間で保持されます（[CUSTOMIZE.md](CUSTOMIZE.md#caches) を参照）。ビルドツリー自体はキャッシュされません。
- **インラインシェルではなくスクリプトを使用。** ロジックは `set -euo pipefail` と `scripts/lib/log.sh` を用いて `scripts/` 配下に配置し、ローカルでも実行およびチェックできるようにしています。

## テスト

`scripts/tests/prune-releases.test.sh` はリリースを削除する `prune-releases.sh` をカバーしています。`check-updates.sh` は判定結果を出力し、不正な入力では失敗します。残りは `make` を駆動する処理であり、lint ワークフローでカバーされています。
