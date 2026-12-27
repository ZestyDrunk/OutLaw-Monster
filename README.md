# OutLaw モンスターMAP

OutLawStone（outlawstone.com）のゲームデータから生成した、モンスター出現マップ／種族データの非公式データベースです。

- 公開URL: https://zestydrunk.github.io/OutLaw-Monster/
- ブラウザだけで動作する静的サイト（GitHub Pages）
- 表示している数値は **ゲームデータの生値** です。レベル補正後のステータス計算などは行っていません。

## 主な機能

- **マップ一覧**: マップ名フィルター／レベル絞り込み（±50）／テイム対象のみ表示
- **マップビュー**: 地形画像＋マーカー（モンスター・NPC・ポータル・秘密ダンジョン入口・エリア名）、ズーム、地点ハイライト
- **モンスターカード**: 基礎ステータス、基礎値（DefaultHP/CP/EXP・攻撃力・防御力など）、マップ補正（HP補正・EXP補正・モンスター攻撃倍率・被ダメ倍率・表示倍率・レベル範囲）、魔法抵抗、状態異常抵抗、ドロップ、スキル、テイム情報
- **種族名検索**: 種族名・マップ表示名の部分一致。種族カードから出現マップへ移動可能
- **ミラー差分**: ミラー／超級／同一内容のマップをグループ化
  - ミラー同士の比較は **ミラー1（超級シリーズは超級-1）を基準** に行います。元の低レベルマップは別ページ扱いで、比較対象外です（元マップのページ下部にミラーへの案内を表示）
  - 差分がないミラーは基準ページにまとめ、他のミラー名だけを表示（個別ページなし）
  - 差分があるミラーは個別ページになり、ページ下部に比較表（Lv・補正値・リポップ・出現数など）やマップ配置の差分を表示
- **ミラーの画像共用**: ミラー／超級マップは専用の地形画像（TGA）を持たないため、元マップの地形画像を共用して表示（マップ枠に「画像は元マップと共用」と表示）。元マップにも画像がない場合はプレースホルダ面にマーカー位置のみ表示
- **URL連携**: `?map=<マップID>` でマップを直接開けます

## フォルダ構成

```
.
├─ index.html                       ビューア本体（CSS・JS内蔵）
├─ assets/                          サイトアイコン・QRコード
├─ data/                            生成データ（JS）
│  ├─ monster_data.js               maps / breeds
│  ├─ mirror_data.js                ミラーグループ・差分情報
│  ├─ monster_image_map.js          種族ID → モンスター画像
│  ├─ skill_data.js                 スキル名・SAD情報
│  └─ build_info.json               ビルド集計
├─ maps/                            マップ地形画像 PNG（長辺最大1024px）
├─ monsters/                        モンスター画像 PNG
├─ tools/                           生成スクリプト（ビルド用）
│  ├─ build_site.py                 一括ビルド
│  ├─ generate_monster_data.py      maplist + job2 + RMD → monster_data.js / mirror_data.js
│  ├─ mirror_analysis.py            ミラー・重複グループ解析
│  ├─ export_map_images.py          *.rmd.tga → maps/*.png
│  ├─ export_monster_images.py      SAD / PLT → monsters/*.png
│  ├─ generate_skill_data.py        skill2.dat + effect_data.dat → skill_data.js
│  ├─ rmd_parser.py                 RMD / job2 パーサ
│  ├─ body_sad_table.json           Body番号 → SADファイル名対応表
│  └─ requirements.txt
├─ raw/                             入力データ（Git管理外。Release asset から取得）
├─ .github/workflows/build.yml      GitHub Actions（ビルド→Pagesデプロイ）
├─ .gitignore
└─ README.md
```

## 収録データ（2026-12-27 時点のキャッシュ）

| 項目 | 件数 |
|---|---:|
| RMD ファイル | 898（maplist 599 ＋ 追加 299） |
| job2 種族レコード | 1,415 |
| モンスター出現マップ | 668（画像あり 607 ＝ 自前520 ＋ 元マップ共用87 ／ 画像なし 61） |
| 使用種族 | 867 |
| スポーン（グループ×種族） | 4,239 |
| 出現地点 | 59,050 |
| ミラー／重複グループ | 45（差分あり 2 ／ 同一 43） |
| マップ一覧の表示件数 | 547（内訳: 画像あり 506 ＝ 自前477＋共用29 ／ 画像なし 41） |

- ミラー系 40 グループ（ミラー／超級）。ミラー同士に差分があるのは 1 グループ（ヴァンパイア地下帝国B1 のミラー2・3：ポータル配置のみ差分）で、残りは同一内容です。
- 画像を共用しているのは 29 グループ（87 マップ）。残り 11 グループは元マップにも地形画像（TGA）がありません。

- maplist に無い追加マップ（イベント・インスタンス・ミラー等）も収録しています（拡張子 `.rmd` の一部は `map/expansion/` 配下）。
- 使用種族 867 件すべてにモンスター画像を生成できています。
- 追加マップの一部（55件）は job2 に対応する種族データがないモンスター参照を含むため、その分は出現データから除外しています。

## 入力データ（`raw/`）

OutLawStone の公開アセット（`https://outlawstone.com/data/...?rs-revision=...`）をローカルのブラウザキャッシュから取り出したものです。
生データはリポジトリに含めず、GitHub Release の asset（`raw-data` タグ / `outlaw_raw_data.zip`）として配布しています。

```
raw/
├─ maplist.dat                     マップスロット表（表示名）
├─ job2.dat                        種族データ（328バイト固定長）
├─ skill2.dat                      スキルデータ（0x82C × 2048）
├─ effect_data.dat                 エフェクトデータ（98バイト × 616）
├─ manifest.json                   取得元URL・リビジョン・sha256
├─ map/**/*.rmd                    マップデータ（898）
├─ map/**/*.rmd.tga                地形画像（640）
└─ monsters/*.sad / *.plt / *.sad.palette   モンスター素材
```

## ビルド

必要環境: Python 3.10 以上、Pillow（`pip install -r tools/requirements.txt`）

```bash
# 1. 生データを用意（Release asset を raw/ に展開）
gh release download raw-data --pattern outlaw_raw_data.zip
unzip outlaw_raw_data.zip   # raw/ が展開される

# 2. 一括ビルド（data/ maps/ monsters/ を再生成）
python tools/build_site.py --raw-dir raw --site-dir .
```

個別に実行する場合:

```bash
python tools/generate_monster_data.py --raw-dir raw --site-dir .
python tools/export_map_images.py     --raw-dir raw --site-dir .
python tools/export_monster_images.py --raw-dir raw --site-dir .
python tools/generate_skill_data.py   --raw-dir raw --site-dir .
```

### GitHub Actions

`.github/workflows/build.yml` が `main` への push（`index.html` / `assets` / `tools` / ワークフロー変更時）と手動実行（workflow_dispatch）で動作します。

1. Release `raw-data` の `outlaw_raw_data.zip` を取得して `raw/` に展開
2. `tools/build_site.py` で `data/` `maps/` `monsters/` を再生成
3. `index.html` + `assets` + 生成物を GitHub Pages にデプロイ

Actions はビルドとデプロイのみを行い、リポジトリへの自動コミットはしません（画像PNGのバイト列が実行環境の zlib により僅かに変わるため）。リポジトリ内の `data/` `maps/` `monsters/` はローカルビルド時点のスナップショットです。生データを更新した場合は、新しい `outlaw_raw_data.zip` を Release `raw-data` にアップロードし、ローカルでも再ビルド・コミットしたうえで Actions を手動実行してください。

## データ形式メモ

- **job2.dat**: 先頭 `u32 count` ＋ 328バイト × count。名前は CP932。`Body` / `Variation` / `Palette`（+0x24〜+0x28）からモンスター画像を決定。
- **RMD**: シナリオバージョン 4.4〜6.1 に対応。5.9 以降はチャンク単位の XOR 難読化（decode key 0 でも復号が必要）。文字列は CP932。
- **MapActorGroup**（+0x1A〜+0x28）: `correct_exp` / `correct_hp` / `correct_ap` / `correct_final_damage` / `scale_x` / `scale_y` / `max_level`。フラグは +0x28 の u32（bit0 無敵、bit1 Goldなし、bit2 ドロップなし、bit3 EXPなし、bit12 キーモンスター、bit21-25/27-29 各種無効、bit30 ボスMAP用、bit31 テイム不可）。
- **MapActorSingle**: `char_type == 2` がモンスター。座標は `x / (map.w * 64) * 100 %`, `y / (map.h * 32) * 100 %`。+0x0C がリポップ秒。
- **マップ側の種族参照**: グループ構造体 +0x02 の `base_job` を job2 インデックスとして使用（一部マップで charIndexes 側が不正値になるため）。
- **skill2.dat**: 先頭 0x10 バイト ＋ 0x82C バイト × 2048 レコード。レコードごとに独立して XOR 復号（decode key 2）。+0x16 がスキル名。
- **ミラー判定**: 表示名の「ミラーN」「超級-N」とファイル名の `_mN` 接尾辞からファミリーを構成し、ミラー1（超級-1）を基準にミラー同士を比較します。元の低レベルマップは `origin` として記録するだけで比較には含めません。残りの同一シグネチャ重複は「同一内容」グループとして代表マップと比較します。
- **ミラー画像の共用**: ミラー／超級マップ自身の TGA は存在しないため、同じ幅・高さの元マップの TGA から生成した PNG を `img` に設定し、`img_shared: true` / `img_from` を付けます（120 ミラー中 87 が対象）。

## 注意事項

- 本サイトは非公式のファンメイドデータベースです。ゲームの運営・開発元とは関係ありません。
- 数値・画像はすべてゲームデータに基づきますが、内容の正確性・完全性を保証するものではありません。
- データはキャッシュ時点のものであり、ゲームの更新により実際と異なる場合があります。
