# Island: 無人島「3日ぶりの食事どれがいい？」シリーズ
手動起動のみ。自動投稿なし。プロンプト定義は `prompts/island.json`、実行は `island.py`。

## 仕組み
- 全カット共通の固定プロンプト（`base_prompt`）を使い、差し替えるのは `{FOOD}` の1箇所だけ。背景（白い砂浜・左にヤシの木・ターコイズの海・真昼の晴天）、固定カメラ、一人称の箸の手は全カットで同一文面。
- カット1は text-to-video で生成し、完成動画の中間フレームを `frame_shot1.jpg` として保存。そのフレームをカット2〜5の開始画像（image-to-video）に使うことで、構図と背景を揃える。
- ただし実運用では、image-to-video が開始フレームの海鮮を保持してしまい、プロンプトの別の食べ物（カニ・フルーツ・寿司・ラーメン）が反映されなかった。そのため phase=`rest-t2v` を追加した：カット2〜5を**開始画像なしの text-to-video** で、まったく同じプロンプト（`base_prompt` の `{FOOD}` 差し替えのみ）で生成する。背景の一致は固定文面の `base_prompt` に委ねるので、カット間で背景・光が多少ズレる可能性がある（品質チェックで確認する）。
- 生成が失敗したカットだけ、同じプロンプトで最大3回まで再試行する。完成済みのカットは再生成しない。ただし「元のジョブを回収すべき」種類のエラー（ポーリング失敗など）では再投入せず停止する。
- 日本語テロップはAIに作らせない（文字が崩れるため）。後工程の編集で付ける。

## 使い方（推奨フロー）
1. まず無料確認：ワークフロー「AI Shorts Studio Island」で phase=shot1 / provider=plan / confirmed=false / max_usd=0。成果物 `island-draft` の plan.json に5カット分の最終プロンプトが出る。
2. カット1を生成：phase=shot1 / provider=kling / confirmed=true / max_usd=3（1ジョブあたりの上限。目安は下記）。成果物の `review_shot1.jpg` と `frame_shot1.jpg` を確認する（指の本数、穴・箸・食べ物の崩れ、食べ物がラベルと一致しているか）。
3. フレームを置く：良ければ `frame_shot1.jpg` をリポジトリの `inputs/island-frame.jpg` に置く。
4. 残りを生成：phase=rest / provider=kling / image_path=inputs/island-frame.jpg / confirmed=true / max_usd=3。カット2〜5が順に生成され、`shot2.mp4`〜`shot5.mp4` と各 `review_shotN.jpg` が成果物に入る。
   - image-to-video で食べ物が差し替わらない場合はこちら：phase=rest-t2v / provider=kling / confirmed=true / max_usd=3（image_path は不要・無視される）。カット2〜5を text-to-video で生成し、出力ファイル名は phase=rest と同じ。
5. 一気にやる場合：phase=all でも同じ流れを1回の実行で通せる（途中でフレーム確認ができないので、初回は分けた方が安全）。

ローカル実行も同じ：`python island.py --phase shot1 --provider plan` など。

## カット一覧（prompts/island.json）
1. 海鮮グリル（焼き魚とエビ）
2. ゆでたてのカニ丸ごと
3. 南国フルーツ盛り合わせ
4. 寿司の盛り合わせ
5. カップラーメン

シリーズを増やす時は、`prompts/island.json` の `shots` の food と label を差し替える（base_prompt は一言一句変えない）。

## コスト目安
- 1カット約 $0.35（eco＝5秒生成を10秒化、V12実績ベースの参考価格。実行前にライブ価格をチェックし、上限を超えたら停止する）。
- カット1のみ：約 $0.35。全5カット：約 $1.75。
- 再試行の上限まで行った最悪ケース：1カット最大3ジョブ＝約 $1.05、全5カットでは15ジョブ＝約 $5.25。
- 注意：`max_usd` は「1ジョブあたり」の上限（$3まで）で、合計予算ではない。合計は成果物の manifest.json に記録される。

## 音声（環境音のみ）
- このシリーズに自動で付く音楽（BGM）はない。付けるのは、ユーザーが用意した**環境音だけ**。
- 置き場所の例：リポジトリに `inputs/island-ambience.mp3` を置き、ワークフローの入力 `audio_path` にそのパスを入れる（対応形式：mp3 / wav / m4a / aac / ogg / flac、100MBまで）。空欄なら無音。
- 向いている素材：波の音、海風、鳥（カモメ）の声など、無人島の空気感に合うアンビエント。メロディのある曲は想定していない。
- 処理：各カットの長さ（10秒）に合わせてループまたはトリミングし、控えめな音量で敷いて、最後に約1.2秒のフェードアウトを付ける。カットごとに同じ処理が入るので、5本を繋いだ後に繋ぎ目が気になる場合は、編集工程で環境音を1本通して敷き直すと自然になる。
- フリー素材を探す時のキーワード例：`ocean waves ambience`、`seagull sounds`、`tropical beach ambience`、`island wind ambience`。使う前に各素材のライセンス（商用利用・クレジット表記）を必ず確認すること。音声素材をネットから勝手に取得する仕組みはない。

## 後工程（編集）
1. `shot1.mp4`〜`shot5.mp4` を番号順に繋ぐ。
2. 上部テロップ：「3日ぶりの食事どれがいい？」
3. 各カットの下部テロップ：①〜⑤の名前（label の通り）。
4. 最後に「コメントで番号教えて！」を入れる。

## 品質チェック（各カット）
- 手の指が崩れていない
- 穴の中の食べ物が、ラベルと一致している
- 背景・光がカット間で大きくズレていない
- 食べ物が主役として画面中央付近にある

## 注意
- 有料生成は confirmed=true と max_usd の明示が必須。FAL_KEY は既存の GitHub Secrets。キーをログに出さない。
- STUDIO_ACTIONS_ENABLED=true、STUDIO_STATE_ENABLED!=true が必要（V12と同じ）。
- 成果物（Artifacts）の保存は3日間。必要なファイルは早めにダウンロードすること。
- 補間は720×1280で行って1080×1920に拡大するためネイティブ1080pではない。60fpsは推定フレームで、指や箸の破綻は目視確認する。

実行: https://github.com/Kumakuma1009/ai-shorts-studio/actions/workflows/island.yml
