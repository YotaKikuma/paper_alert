# 論文アラート — Nishino Lab

![Python](https://img.shields.io/badge/Python-3.11-blue?logo=python)
![OpenAI](https://img.shields.io/badge/OpenAI-GPT--4o--mini-412991?logo=openai)
![Supabase](https://img.shields.io/badge/Supabase-PostgreSQL-green?logo=supabase)
![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-自動実行-2088FF?logo=github-actions)

東京理科大学・西野研究室向けの論文アラート自動投稿システム。
毎朝PubMedから最新論文を自動取得し、AIが関連度を判定。高関連度の論文をMicrosoft Teamsに自動投稿します。

**WebUI：** https://paper-alert-ui.vercel.app

---

## スクリーンショット

### Microsoft Teamsへの自動投稿
![Teams投稿](screenshots/screenshot-teams.png)

### GitHub Actions 自動実行履歴
![GitHub Actions](screenshots/screenshot-actions.png)

---

## システム概要

```
PubMed API
    │
    │ 毎朝JST 7時頃（Google Apps Script → GitHub Actions）
    ▼
10テーマの最新論文を自動取得（各クエリ最大5件）
    │
    ▼
OpenAI GPT-4o-mini
    │ 関連度判定（high / medium / low）
    │ 日本語要約・タイトル翻訳
    ▼
Supabase（PostgreSQL）
    │ 重複チェック・全カラム保存
    ├─────────────────────────┐
    ▼                         ▼
Microsoft Teams           WebUI
（high論文のみ・最大5件）  （全論文を閲覧・分析）
```

---

## 使用技術

| カテゴリ | 技術 |
|---|---|
| 言語 | Python 3.11 |
| AI判定・要約 | OpenAI GPT-4o-mini |
| 論文取得 | PubMed API（ESearch / EFetch） |
| データベース | Supabase（PostgreSQL） |
| 通知 | Microsoft Teams（Adaptive Card形式） |
| 自動実行 | Google Apps Script + GitHub Actions |
| WebUI | Next.js + Vercel（別リポジトリ） |

---

## 機能一覧

- PubMedから10テーマの最新論文を自動取得
- OpenAI（GPT-4o-mini）による関連度判定（high / medium / low）
- 日本語タイトル翻訳・5文程度の日本語要約生成
- Supabaseへの全情報保存（重複投稿防止）
- high判定論文のみTeamsにAdaptive Card形式で自動投稿
- 各クエリから均等に1件ずつ・ランダム順で最大5件投稿
- WebUIへのリンクをTeamsカードに埋め込み

---

## セットアップ

### 1. リポジトリのクローン

```bash
git clone https://github.com/YotaKikuma/paper_alert.git
cd paper_alert
```

### 2. パッケージのインストール

```bash
pip install -r requirements.txt
```

### 3. 環境変数の設定

`.env` をルート直下に作成：

```
OPENAI_API_KEY=your_openai_api_key
SUPABASE_URL=your_supabase_url
SUPABASE_KEY=your_supabase_key
TEAMS_WEBHOOK_URL=your_teams_webhook_url
```

### 4. 実行

```bash
python main.py
```

---

## 自動実行の仕組み

毎朝JST 7時頃にGoogle Apps Script（GAS）がGitHub APIを叩き、`repository_dispatch` イベントでGitHub Actionsを起動します。

```
Google Apps Script
    │ 毎朝JST 7時頃に自動実行
    │ GitHub API（repository_dispatch）
    ▼
GitHub Actions
    │
    ▼
main.py 実行
```

GitHub Secretsに以下を登録してください：

| Secret名 | 内容 |
|---|---|
| `OPENAI_API_KEY` | OpenAI APIキー |
| `SUPABASE_URL` | SupabaseプロジェクトURL |
| `SUPABASE_KEY` | Supabase anon key |
| `TEAMS_WEBHOOK_URL` | Teams Webhook URL |

---

## プロジェクト構成

```
paper_alert/
├── main.py                          # メイン処理
├── requirements.txt                 # 依存パッケージ
├── .env                             # 環境変数（gitignore済み）
├── .github/
│   └── workflows/
│       └── daily.yml                # GitHub Actions設定
└── screenshots/
    ├── screenshot-teams.png         # Teams投稿サンプル
    └── screenshot-actions.png      # 自動実行履歴
```

---

## 関連リポジトリ

- **paper-alert-ui**：論文閲覧WebUI（Next.js + Vercel）
  - https://github.com/YotaKikuma/paper-alert-ui

---

*東京理科大学 西野研究室*