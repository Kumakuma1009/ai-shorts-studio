# AI Shorts Studio

初回動作確認用の架空の駅の短編を生成します。1080×1920、30fps、18秒、H.264/AAC、英語焼き込み字幕、合成BGM。

## ローカル実行
Python 3.11以上、libx264・libass対応FFmpeg、ffprobe、DejaVu Sansが必要です。

```bash
sudo apt-get install ffmpeg fonts-dejavu-core python3-venv
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python studio.py --out out/first-short
```
出力は short.mp4 と manifest.json。再実行は新規出力先を指定。既定はオフラインのプログラム描画です。

## FLUX（任意、実接続未検証）
Workers Freeで有料超過が発生しない設定を利用者が確認し、環境変数 CF_ACCOUNT_ID、CF_API_TOKEN を設定してください。

```bash
CF_WORKERS_FREE_CONFIRMED=1 python studio.py --flux --out out/flux-short
```
確認フラグは契約状態を自動検証しません。最大3回の画像リクエストを試行し、APIエラー時はローカル素材に切り替えます。

## GitHub Actions（未実行）
課金超過がブロックされることを確認し、リポジトリ変数 STUDIO_ACTIONS_ENABLED=true を設定。Render first short を手動実行します。FLUXは呼びません。成果物保持期間は1日。

## 検証範囲
ChatGPT実行環境向けに受領コードを等価な構成に再記述。外部API、管理画面、YouTube投稿、分析、定期実行は未検証または未実装です。

## V2: 新規ストーリー

`python studio.py --new-story --out out/new-short` でオフラインの組み合わせ式企画生成を利用できます。`--seed 7` で再現できます。有限の組み合わせなので重複する可能性があります。FLUXを使用する場合は従来の無料プラン確認に加えて `--flux` を指定します。LLM企画生成と実API検証は未実装です。

## V3: 定期生成とYouTube非公開投稿

GitHub Actions の定期生成は毎日12:17と21:17（日本時間、遅延あり）。
既存の STUDIO_ACTIONS_ENABLED=true に加え STUDIO_SCHEDULE_ENABLED=true を設定した場合だけ動作します。無料枠を超える課金がない設定を先に確認してください。定期実行は動画生成のみで投稿しません。

投稿内容の確認（通信なし、動画の再検査あり）:

```bash
python publish.py out/first-short
```

実際の投稿は別途 Google Cloud の YouTube Data API v3 を有効にし、対象チャンネルの所有者が OAuth デスクトップアプリ認証を行い、youtube.upload と youtube.readonly のスコープを許可する必要があります。認証済みユーザー JSON（refresh_token, client_id, client_secret, token_uri 等）を YOUTUBE_OAUTH_JSON 環境変数に秘密情報として設定してください。APIキーでは投稿できません。

```bash
python -m pip install -r requirements-upload.txt
YOUTUBE_UPLOAD_ENABLED=true python publish.py out/first-short --execute
```

非公開のみ対応。SQLite 台帳を保持してください。失敗・中断後も同じ作品は自動再投稿しません。pending 状態は YouTube Studio で実際の投稿状況を確認し、手動で解決してください。公開予約、クラウドでの投稿、OAuth取得支援、永続クラウド台帳、AI画像実接続は未実装または未検証です。OAuth認証情報をチャットへ送信しないでください。

## V4: iPhone管理画面（Cloudflare Workers）

GitHubのリポジトリ変数と実行履歴を使うため、D1はまだ不要です。管理画面は生成許可、定期実行、手動生成、今後の生成停止、実行履歴を操作できます。投稿・収益分析は未接続です。

1. このプロジェクトを自分のGitHub非公開リポジトリへ追加し、Actionsの無料枠超過課金を止める設定を確認してください。
2. GitHubで対象リポジトリ限定のfine-grained PATを作り、Actions（read/write）、Variables（read/write）を許可してください。有効期限を設定してください。
3. `dashboard/wrangler.toml` の GITHUB_REPO と GITHUB_REF を実際の値に変更します。
4. `cd dashboard` の後、`npx wrangler login`、`npx wrangler secret put GITHUB_TOKEN`、`npx wrangler secret put ADMIN_PASSWORD`、`npx wrangler deploy` を実行します。ADMIN_PASSWORDは長いランダムなASCII文字列を使い、共有しないでください。Cloudflareの無料プランと料金設定は事前に確認してください。
5. 発行されたHTTPS URLをiPhoneのSafariで開き、ユーザー名 admin と設定したパスワードを入力します。Safariの共有メニューからホーム画面へ追加できます（オフラインPWAではありません）。
6. 初期状態では生成を停止したままにして、必要時に生成を許可してください。定期実行は別途ONにします。停止は既に実行中のジョブを中断しません。手動生成はGitHubの実行履歴から成果物を取得できます。

ブラウザにPATは渡しません。管理画面はHTTPSとBasic認証を利用し、同一オリジンの操作のみ受け付けます。公開URLの追加防御としてCloudflare Access等の導入を推奨します。無料枠残量は取得しないため、0円を保証するものではありません。

ローカル検証: `node dashboard/test.mjs`（GitHub通信をモック）。Cloudflareデプロイおよび実GitHub接続は未実施です。実環境での確認後に運用を開始してください。

## V5: Geminiと企画履歴

オフラインで重複チェック付き生成: `python studio.py --history out/story-history.sqlite3 --out out/v5-first`。
同じ履歴DBを次回も指定してください。字幕の正規化と類似度で重複を拒否します。生成失敗時も企画は予約済みとして残ります。オフラインの企画候補は有限です。

Geminiは任意です。Google AI Studioで対象モデルの無料利用条件を確認し、`GEMINI_FREE_CONFIRMED=1`、`GEMINI_MODEL`（利用可能なモデルID）、`GEMINI_API_KEY`を環境変数に設定した後、`python studio.py --gemini --history out/story-history.sqlite3 --out out/gemini-first` を実行します。FLUXも使う場合は従来の設定を確認して `--flux` を追加します。外部APIの実接続は未検証です。無料確認フラグは請求を検証するものではありません。

GitHub Actionsの既存ワークフローはオフライン生成のみです。履歴DBはローカルに永続化されますが、使い捨てのActions実行環境をまたぐ永続化は未実装です。YouTube Analyticsも未実装です。

## V6: 分析（読み取り専用・任意）
`python analytics.py` は外部通信なし。実接続には YouTube Analytics API と読み取り用 OAuth（yt-analytics.readonly）、requirements-upload.txt の依存関係、YOUTUBE_ANALYTICS_ENABLED=true と YOUTUBE_ANALYTICS_OAUTH_JSON が必要です。
`python analytics.py --execute --mapping genres.json` で直近28日（3日前まで）の最大200動画を取得し SQLite に保存します。genres.json は動画IDからジャンルへの JSON オブジェクトです。各ジャンル5本以上・各動画100再生以上・2ジャンル以上で平均視聴率を比較します。30%探索という提案を返しますが、企画への自動反映、D1永続化、管理画面連携、投稿時刻最適化、収益取得は未実装です。実API未検証。取得値はチャンネル全体の合計ではありません。

## V7 統合パイプライン

`python pipeline.py --state out/state --out out/run-001` は分析済みデータを読み、ジャンルを選択し、重複予約・レンダリング・投稿プレビューを順に実行します。次回は異なる出力先、同じ state を指定します。既定では外部通信なし。`--gemini`、`--flux`、`--refresh`、`--upload` は個別に明示し、既存の環境変数による許可も必要です。投稿は非公開のみです。クラウド定期実行は下記の永続化構成では生成のみを行います。アップロード台帳のクラッシュ耐性をクラウド上で検証するまではクラウド自動投稿を有効にしないでください。

### GitHub の履歴永続化（未デプロイ）

専用の非公開リポジトリを使用し、管理者が空の `studio-state` ブランチを作成し、Actions にそのブランチへの書き込みを許可してください。既存の render.yml は変更していません。追加の integrated.yml は手動実行専用で、`STUDIO_STATE_ENABLED=true` の場合に限り稼働します。履歴を同ブランチに保存します。履歴保存に失敗した場合は成果物を公開しません。外部AIやYouTubeには接続しません。既存の定期生成を停止してから移行してください。無料枠を確認し、試験が成功するまで定期運用は有効化しないでください。

## V8
導入手順は [SETUP-V8.md](SETUP-V8.md) を優先。統合ワークフローに定期実行と任意のAI接続を追加し、管理画面も統合版に変更。旧ワークフローの定期実行を削除。実環境未接続。
