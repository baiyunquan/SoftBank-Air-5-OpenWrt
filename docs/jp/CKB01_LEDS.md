# CKB01 フロントパネル LED 制御

## 表示ルール

| LED | ルール |
|---|---|
| 3 段階青色信号ランプ | 登録済みかつ有効な LTE/NR RSRP がある場合のみ点灯。未登録、登録拒否、クエリ失敗、圏外、または無効な読み取り値の場合はすべて消灯 |
| 信号本数 | RSRP < −110 dBm：1 本；−110 〜 < −95：2 本；≥ −95：3 本 |
| 4G/5G | 利用可能なサービスなしは赤、LTE は緑、NR で有効な RSRP があり RF クエリが現在の NR インターフェースを報告する場合は青 |
| SIM | 本機の PCIe QMI ポートが見つかり、かつ今回のラウンドの DMS バージョン照会が成功した場合は緑、それ以外は赤。SIM ロック解除や登録状態では判定しない |
| Status | LAN インターフェース準備完了時は緑点灯、LAN 待機時は緑のゆっくり点滅 |
| Wi-Fi | 少なくとも 1 つの hostapd AP の状態が `ENABLED` の場合は緑点灯、それ以外は消灯 |
| Power | SDX55 純正の独立電源自己診断ポリシーを保持。現在モデムの通常動作時は緑点灯・赤消灯。セルラー登録およびホストネットワーク状態から独立 |

`ckb01-leds` は S98 の独立した procd サービスとして起動します。各ラウンドで古いサンプリング結果を消去し、PCIe 親デバイスから制御ポートを検出して、`qmi-proxy` 経由で読み取り専用の DMS/NAS GET を実行します。リクエストはインストール済みの GNU `timeout` により 5 秒に制限され、サンプリング完了後の間隔は 15 秒です。Wi-Fi/LAN は毎秒チェックします。状態変化時のみ LED 書き込みとログ記録を行い、LAN 待機時はゆっくり点滅を更新します。起動時に U-Boot が残した信号バーを直ちに消灯します。LED 制御は MHI、登録ポリシー、SIM/PIN、PDC、および NV を変更しません。

```sh
cat /tmp/ckb01-leds/status
logread -e ckb01-leds
/etc/init.d/ckb01-leds restart
```

## GPIO の出典と旧版 DT 互換性

プロジェクト既存の純正 `extracted_kernel/fdt.dts`、実機 `ipq-live.dts`、および復号済み `ledmng.json` を突き合わせて確認しました。純正 IPQ `gpio-led.ko` の `SetLedOn` 分岐は `gpiod_set_raw_value(..., 1)` を呼び出しており、以下の LED がすべて High アクティブ（高電位で点灯）であることが確認されています。

| 純正 ID | 実物 LED | IPQ TLMM GPIO | 新版 LED クラス名 |
|---|---|---|---|
| 0x100 | Wi-Fi 緑 | 3 | green:wlan |
| 0x200 / 0x201 | SIM 赤 / 緑 | 11 / 14 | red:sim / green:sim |
| 0x300 | Status 緑 | 16 | green:status |
| 0x400 / 0x401 / 0x501 | 4G/5G 赤 / 緑 / 青 | 42 / 43 / 18 | red:mobile / green:mobile / blue:mobile |
| 0x600 / 0x601 / 0x602 | 青色信号 1 / 2 / 3 | 0 / 19 / 20 | blue:signal1 / blue:signal2 / blue:signal3 |
| 0x603 | 信号 赤 | 51 | red:signal（本ポリシーでは消灯維持） |

Power は IPQ GPIO に属しません。純正 SDX55 DT では GPIO78 が緑 LED ID0、GPIO77 が赤 LED ID1 に対応しています。本ポリシーではモデムの `ledmng` をそのまま利用し、一時停止や置き換えは行いません。

初期の OpenWrt DT では誤って GPIO42/43 を `red:status`/`green:status` として宣言していました。パッチ `0009` により名称を修正し、実際の Status GPIO16 および残りのフロントパネル LED を `gpio-leds` に補完しました。起動済みの旧カーネルは再起動不要です。LED 制御は新しい `mobile` ノードの有無によってレイアウトを判別し、既存の 42/43 には従来の LED クラスを使用し、その他の検証済み LED GPIO は sysfs 経由で一時取得します。GPIO ベースアドレスは `1000000.pinctrl` に基づいて動的に検索され、任意のピン番号を渡すことはできません。正しい DT を含む次期カーネルでは LED クラスを直接使用します。

## 2026-12-02 デバイス検証

- SSH で USB 永続 ext4 ルートへデプロイし、procd サービスが稼働中かつ起動時自動実行を有効化済み。
- 新規の DMS クエリに成功、NAS は `not-registered-searching`：`communication=1 bars=0 mobile=red lan=1 wifi=1`。
- GPIO0/19/20 はすべて 0、GPIO42=1・43/18=0、SIM GPIO14=1・11=0、Status GPIO16=1、Wi-Fi GPIO3=1。
- 読み取り専用の純正 `led_dft 2 0/1` で Power 緑=1、赤=0 を読み戻し確認。
- 7 項目のポリシー回帰テストおよび 17 項目の FIT チェックに合格。既存の CKB01 DT 上で LED サブツリーを再コンパイルし、全 11 本のピンが一致することを確認。
- 完全な新版カーネルはまだビルド／起動しておらず、LTE/NR 登録済み状態での実物 LED 点灯および電源断再起動の受け入れ検証は、該当する現場条件での検証待ちです。
