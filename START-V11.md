# V11: Kling 2.5 Turbo Pro
V10を残したまま追加。手動起動のみ。自動投稿・有料再試行なし。

- plan: APIなし、企画JSONのみ。
- offline-test: テストパターンで実際のFFmpeg処理を検証。fal消費ゼロ（GitHub Actionsの利用枠は消費）。
- kling + eco: 5秒生成、0.5倍速、60fps動き補間、1080×1920、10秒。参考$0.35。
- kling + native: 10秒生成、60fps動き補間、1080×1920、10秒。参考$0.70。
- 有料はconfirmed=trueとmax_usdの明示入力が必須。ライブ価格が上限超過・不明なら停止。実請求のハード上限ではない。
- FAL_KEYは既存のGitHub Secrets。キーをログに出さない。
- source.mp4（生成元）、short.mp4（編集後）、review.jpg、plan.json、manifest.json、job.jsonを成果物に保存。
- 生成・編集失敗時もジョブを再投入しない。ジョブIDをfalダッシュボードで確認する。
- 補間は720×1280で行って1080×1920に拡大するためネイティブ1080pではない。60fpsは推定フレームで、関節・毛並み・高速動作の破綻を目視確認する。
- BGMは既存の合成音源。ダンスと完全同期する保証はない。キャラクター固定や参照動画転写は未実装。
- STUDIO_ACTIONS_ENABLED=true、STUDIO_STATE_ENABLED!=true が必要。GitHub Actions利用枠を確認してから実行する。

実行: https://github.com/Kumakuma1009/ai-shorts-studio/actions/workflows/v11.yml
最初は provider=plan / mode=eco / confirmed=false / max_usd=0。
次に必要に応じて offline-test。実際のKling生成は予算を承認してから1回だけ。
