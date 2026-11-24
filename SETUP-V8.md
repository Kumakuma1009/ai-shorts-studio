# V8 本番導入チェックリスト

このファイルを旧READMEより優先してください。実際のクラウド接続は未検証です。初期状態は生成・定期実行・外部APIすべて停止。YouTubeへのクラウド投稿はまだ無効です。

## 1. GitHub
1. https://github.com/new で専用の非公開リポジトリを作成。ZIPを展開し、studio-v8の中身（隠しフォルダ .github を含む）をリポジトリのルートへ追加する。ブラウザで隠しファイルを選択できない場合はGitクライアントが必要。
2. BillingでActionsの無料枠、超過課金の停止設定を確認。予算通知だけでは停止にならない場合がある。停止を確認できなければ実行しない。
3. mainからstudio-stateブランチを作成。ActionsのGITHUB_TOKENに当該ブランチへの書き込みを許可。専用リポジトリ以外では使用しない。
4. Settings > Secrets and variables > Actions > Variables に STUDIO_STATE_ENABLED=true、STUDIO_ACTIONS_ENABLED=true、STUDIO_SCHEDULE_ENABLED=false を設定。
5. Actions > Integrated render (persistent history) > Run workflow。成功後ArtifactsからMP4を取得し、studio-state/historyにSQLiteファイルが保存されたことを確認。2回目も実行して履歴が増えることを確認。消費時間とストレージを確認する。

## 2. 本物のAI画像と企画（任意）
- https://aistudio.google.com/ で無料枠対象のモデルを確認し、APIキーを発行。GitHub Actions Secretsに GEMINI_API_KEY、Variablesに GEMINI_MODEL（モデルID）、GEMINI_FREE_CONFIRMED=1 を設定。無料のみで利用できることを先に確認する。
- https://dash.cloudflare.com/ でWorkers AIの無料プランと超過時の動作を確認。最小権限トークンを発行し、Secretsに CF_ACCOUNT_ID、CF_API_TOKEN、Variablesに CF_WORKERS_FREE_CONFIRMED=1 を設定。
- いずれも確認できない場合、確認変数を0にして利用しない。確認フラグは請求の自動検証ではない。手動実行しmanifest.jsonの実際の提供元を確認。FLUX失敗時はローカル描画に戻る。

## 3. iPhone管理画面
READMEのV4にあるWrangler設定を使用。GitHubの対象リポジトリ限定PAT（ActionsとVariablesの読み書き）と長いランダムな管理者パスワードをCloudflareのSecretsに設定。dashboard/wrangler.toml の GITHUB_REPO を自分のリポジトリへ変更し、無料プランを確認してデプロイ。WranglerにはNode.jsが動く環境が必要。Safariで発行URLを開きadminで認証しホーム画面へ追加。V8では統合ワークフローを操作する。手動実行の成功と予算確認後のみ定期実行を有効にする。停止は開始済みジョブに適用されない。

## 4. YouTube非公開テスト（別途Python実行環境が必要）
https://console.cloud.google.com/ でYouTube Data API v3を有効化し、デスクトップOAuthクライアントを作成。本人が認証して youtube.upload と youtube.readonly のスコープを取得し、認証済みユーザーJSONをローカル環境変数 YOUTUBE_OAUTH_JSON に設定。READMEのV3を参照。pip install -r requirements-upload.txt の後、python publish.py <生成物ディレクトリ> --ledger <永続DB> で通信なしのプレビューを確認。明示的に YOUTUBE_UPLOAD_ENABLED=true と --execute を指定した場合のみ実投稿。YouTube Studioで非公開状態を確認する。認証JSONをチャットやGitに置かない。クラウド自動投稿はクラッシュ時の台帳永続化を検証するまで無効。

## 5. 残る作業
OAuth取得支援、クラウド投稿の永続台帳、Analytics実接続、収益の管理画面表示、実環境でのコスト検証。無料運営や収益化を保証するものではない。
