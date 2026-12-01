# V12: Kling 2.5 Turbo Pro（V11の改良版）
V11を残したまま追加。手動起動のみ。自動投稿・有料再試行（再投入）なし。

V11からの変更点：
- 停止対策：falのステータス確認が一時的な接続エラーで失敗しても、間隔を広げながら最大5回連続まで自動で再確認する（ジョブの再投入はしない）。結果取得とダウンロードも数回まで再試行。ポーリング中は経過時間とステータスをログに出す。
- ワークフローの制限時間を90分→150分に延長（60分の有料待ち＋最大15分の編集＋QAが90分に収まらない可能性があったため）。
- 画像指定と内容の手入力に対応（下記）。

生成モード（V11と同じ）：
- plan: APIなし、企画JSONのみ。
- offline-test: テストパターンで実際のFFmpeg処理を検証。fal消費ゼロ（GitHub Actionsの利用枠は消費）。画像指定は使えない。
- kling + eco: 5秒生成、0.5倍速、60fps動き補間、1080×1920、10秒。参考$0.35。
- kling + native: 10秒生成、60fps動き補間、1080×1920、10秒。参考$0.70。
- 有料はconfirmed=trueとmax_usdの明示入力が必須。ライブ価格が上限超過・不明なら停止。実請求のハード上限ではない。
- FAL_KEYは既存のGitHub Secrets。キーをログに出さない。
- source.mp4（生成元）、short.mp4（編集後）、review.jpg、plan.json、manifest.json、job.jsonを成果物に保存。
- 生成・編集失敗時もジョブを再投入しない。ジョブIDをfalダッシュボードで確認する。止まった有料ジョブは provider=recover と request_id で回収できる（画像指定の有無は回収に影響しない）。

## 画像指定（新機能）
生成の起点になる画像を1枚指定できる。指定すると text-to-video ではなく image-to-video で生成する。
- ワークフローの入力 `image_url`：公開https URLをそのまま入力する。
- ワークフローの入力 `image_path`：このリポジトリ内に置いた画像ファイルのパス（例 `inputs/start.jpg`）。jpg/jpeg/png/webp、10MBまで。ファイルはデータURIとして送信され、plan.jsonにはファイル名とハッシュだけが記録される（画像データ自体は残らない）。
- 両方同時には指定できない。未指定なら従来どおりテキストのみで生成。
- ローカル実行では `python v12.py --image-url https://...` / `--image-path inputs/start.jpg`。
- 画像の権利（自分の素材か、利用許可があるか）は利用者が確認すること。

## 内容の手入力（新機能）
企画カタログの代わりに、自分で内容を決められる。優先順位は prompt > theme > カタログ。
- ワークフローの入力 `prompt`：生成プロンプト全文をそのまま使う（1〜2500文字）。細かく指定したい時用。ecoモードの「5秒で素早く演じる」注記も付かないので、5秒/10秒の尺に合う内容を自分で書くこと。
- ワークフローの入力 `theme`：テーマや台本の要旨を自由文で書く（1〜500文字）。9:16・カメラ・画質などの定型指示はV12が付ける。手軽に内容だけ決めたい時用。
- ワークフローの入力 `title`：theme/prompt使用時のタイトル（任意）。
- ローカル実行では `python v12.py --theme "..."` / `--prompt "..." --title "..."`。
- plan.json / manifest.json の `prompt_source` に catalog / theme / manual のどれで作ったか記録される。

## 注意（V11から継続）
- 補間は720×1280で行って1080×1920に拡大するためネイティブ1080pではない。60fpsは推定フレームで、関節・毛並み・高速動作の破綻を目視確認する。
- BGMは既存の合成音源。ダンスと完全同期する保証はない。キャラクター固定や参照動画転写は未実装（画像指定は「最初のフレームの指定」であり、キャラクター固定の保証ではない）。
- STUDIO_ACTIONS_ENABLED=true、STUDIO_STATE_ENABLED!=true が必要。GitHub Actions利用枠を確認してから実行する。

実行: https://github.com/Kumakuma1009/ai-shorts-studio/actions/workflows/v12.yml
最初は provider=plan / mode=eco / confirmed=false / max_usd=0。
次に必要に応じて offline-test。実際のKling生成は予算を承認してから1回だけ。
