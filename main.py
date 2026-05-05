import sys
import os
import json
import xml.etree.ElementTree as ET

import requests
from dotenv import load_dotenv
from openai import OpenAI
from supabase import create_client, Client

# Windowsターミナルで特殊文字（ウムラウトなど）が化けないようUTF-8に統一
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ===== 環境変数の読み込み =====
# .envファイルから各サービスのキーとURLを取得する
load_dotenv()
OPENAI_API_KEY    = os.getenv("OPENAI_API_KEY")
TEAMS_WEBHOOK_URL = os.getenv("TEAMS_WEBHOOK_URL")
SUPABASE_URL      = os.getenv("SUPABASE_URL")
SUPABASE_KEY      = os.getenv("SUPABASE_KEY")

# ===== OpenAI APIクライアントの初期化 =====
openai_client = OpenAI(api_key=OPENAI_API_KEY)
OPENAI_MODEL  = "gpt-4o-mini"

# ===== Supabaseクライアントの初期化 =====
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

# ===== PubMed API の設定 =====
ESEARCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
EFETCH_URL  = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"

# 検索キーワードと取得件数
SEARCH_QUERY = "cryo-EM structure"
MAX_RESULTS  = 5


# ===== STEP1: PubMedから論文を取得する関数群 =====

def search_pubmed(query: str, max_results: int) -> list[str]:
    """PubMedで検索し、論文IDのリストを返す"""
    params = {
        "db":      "pubmed",
        "term":    query,
        "retmax":  max_results,
        "retmode": "json",
        "sort":    "pub+date",  # 新着順
    }
    response = requests.get(ESEARCH_URL, params=params)
    response.raise_for_status()

    # 取得したJSONからIDリストを抽出
    id_list = response.json()["esearchresult"]["idlist"]
    return id_list


def fetch_paper_details(id_list: list[str]) -> list[dict]:
    """論文IDのリストから、タイトル・著者・URL・アブストラクトを取得して返す"""
    # 複数IDをカンマ区切りで渡し、XML形式で一括取得
    params = {
        "db":      "pubmed",
        "id":      ",".join(id_list),
        "retmode": "xml",
        "rettype": "abstract",
    }
    response = requests.get(EFETCH_URL, params=params)
    response.raise_for_status()

    root = ET.fromstring(response.text)

    papers = []
    for article in root.findall(".//PubmedArticle"):
        # タイトルを取得
        title_el = article.find(".//ArticleTitle")
        title = "".join(title_el.itertext()) if title_el is not None else "タイトル不明"

        # 著者リストを取得（LastName + ForeName）
        authors = []
        for author in article.findall(".//Author"):
            last = author.findtext("LastName", default="")
            fore = author.findtext("ForeName", default="")
            if last:
                authors.append(f"{last} {fore}".strip())
        author_str = ", ".join(authors) if authors else "著者不明"

        # PMID を取得して PubMed URL を生成
        pmid_el = article.find(".//PMID")
        pmid    = pmid_el.text if pmid_el is not None else ""
        url     = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else "URL不明"

        # アブストラクトを取得（複数のAbstractTextタグを結合）
        abstract_parts = article.findall(".//AbstractText")
        abstract = " ".join("".join(part.itertext()) for part in abstract_parts).strip()
        if not abstract:
            abstract = "アブストラクトなし"

        # pmid はSupabaseでの重複チェックに使用するため戻り値に含める
        papers.append({
            "pmid":     pmid,
            "title":    title,
            "authors":  author_str,
            "url":      url,
            "abstract": abstract,
        })

    return papers


# ===== STEP2: OpenAI APIで要約・関連度判定を行う関数 =====

# システムプロンプト：役割とJSON出力の指示を固定する
SYSTEM_PROMPT = """あなたは構造生物学の論文を読む研究者アシスタントです。
与えられた論文情報をもとに、必ずJSON形式のみで回答してください。
説明文・前置き・コードブロックは一切出力しないでください。"""

def build_user_prompt(paper: dict) -> str:
    """ユーザーメッセージとして渡すプロンプトを構築する"""
    return f"""以下の論文を読み、指定のJSONキーで回答してください。

## 論文情報
タイトル: {paper['title']}
アブストラクト: {paper['abstract']}

## 出力するJSONのキーと内容
- title_ja  : タイトルの日本語訳
- summary_ja: アブストラクトの3行日本語要約（改行なしで1文に収める）
- relevance : "high" / "medium" / "low" のいずれか
- reason    : 関連度の判定理由（1文、日本語）

## 関連度の判定基準
- high  : 構造生物学・cryo-EM・タンパク質構造解析に直接関連する
- medium: 間接的に関連する（例：膜タンパク質・薬物設計など）
- low   : ほぼ関連しない
"""


def analyze_with_openai(paper: dict) -> dict:
    """OpenAI APIに論文を渡し、要約と関連度をJSON形式で取得する"""
    try:
        # chat.completions.create でJSON出力モードを指定して呼び出す
        # response_format={"type": "json_object"} により、必ずJSONが返ってくることが保証される
        response = openai_client.chat.completions.create(
            model=OPENAI_MODEL,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user",   "content": build_user_prompt(paper)},
            ],
        )

        # レスポンスのテキスト部分をJSONとしてパースする
        raw_text = response.choices[0].message.content
        result   = json.loads(raw_text)

        # 必要なキーが揃っているか確認し、なければデフォルト値を補完する
        result.setdefault("title_ja",   "（翻訳失敗）")
        result.setdefault("summary_ja", "（要約失敗）")
        result.setdefault("relevance",  "low")
        result.setdefault("reason",     "（理由取得失敗）")
        return result

    except json.JSONDecodeError as e:
        # json_object モードでも万一パースに失敗した場合のフォールバック
        print(f"  [警告] OpenAIの応答をJSONとして解析できませんでした: {e}")
        return {
            "title_ja":   "（解析失敗）",
            "summary_ja": "（解析失敗）",
            "relevance":  "low",
            "reason":     f"JSONパースエラー: {e}",
        }
    except Exception as e:
        # API呼び出し自体に失敗した場合（認証エラー・ネットワークエラーなど）
        print(f"  [エラー] OpenAI API呼び出しに失敗しました: {e}")
        return {
            "title_ja":   "（API呼び出し失敗）",
            "summary_ja": "（API呼び出し失敗）",
            "relevance":  "low",
            "reason":     f"APIエラー: {e}",
        }


# ===== 表示用の関数 =====

# 関連度に応じた表示ラベル
RELEVANCE_LABEL = {
    "high":   "★★★ 高",
    "medium": "★★☆ 中",
    "low":    "★☆☆ 低",
}

def display_papers(papers: list[dict]) -> None:
    """取得・解析した論文情報をターミナルに整形して表示する"""
    print(f"\n{'='*60}")
    print(f"  検索キーワード: {SEARCH_QUERY}  /  取得件数: {len(papers)}件")
    print(f"{'='*60}\n")

    for i, paper in enumerate(papers, start=1):
        ai = paper.get("ai", {})
        relevance_label = RELEVANCE_LABEL.get(ai.get("relevance", "low"), "不明")

        print(f"【{i}】{paper['title']}")
        print(f"  著者      : {paper['authors']}")
        print(f"  URL       : {paper['url']}")
        print(f"  日本語題名: {ai.get('title_ja', '―')}")
        print(f"  要約      : {ai.get('summary_ja', '―')}")
        print(f"  関連度    : {relevance_label}")
        print(f"  判定理由  : {ai.get('reason', '―')}")
        print()


# ===== STEP4: Supabaseによる重複チェック・保存関数 =====

def is_already_posted(pmid: str) -> bool:
    """指定のPMIDがSupabaseのpapersテーブルに存在するか確認する。存在すればTrue"""
    try:
        # pmid が一致するレコードを1件だけ取得して存在チェックする
        result = supabase.table("papers").select("pmid").eq("pmid", pmid).execute()
        return len(result.data) > 0
    except Exception as e:
        # Supabaseへの接続やクエリに失敗した場合はスキップ扱いにしない（安全側に倒す）
        print(f"  [エラー] Supabase照会に失敗しました (pmid={pmid}): {e}")
        return False


def save_to_supabase(pmid: str) -> bool:
    """Teams投稿が成功した論文のPMIDをSupabaseのpapersテーブルに保存する。成功時True"""
    try:
        # idとcreated_atはDB側で自動生成されるため、pmidのみ指定する
        supabase.table("papers").insert({"pmid": pmid}).execute()
        print(f"  [Supabase保存] pmid={pmid} を登録しました")
        return True
    except Exception as e:
        print(f"  [エラー] Supabaseへの保存に失敗しました (pmid={pmid}): {e}")
        return False


# ===== STEP3: Microsoft Teamsに論文を投稿する関数 =====

# Teams Webhookに送信するAdaptive Card形式のペイロードを組み立てる
def build_teams_payload(paper: dict) -> dict:
    """1論文分のTeams投稿ペイロード（Adaptive Card形式）を生成して返す"""
    ai = paper.get("ai", {})
    relevance_label = RELEVANCE_LABEL.get(ai.get("relevance", "low"), "不明")

    # 各TextBlockに実際の論文データを埋め込む
    # "wrap": true により長文でも途切れずに表示される
    body = [
        {
            "type": "TextBlock",
            "text": f"📄 {paper['title']}",
            "weight": "Bolder",
            "size": "Medium",
            "wrap": True,
        },
        {
            "type": "TextBlock",
            "text": f"🇯🇵 {ai.get('title_ja', '―')}",
            "wrap": True,
        },
        {
            "type": "TextBlock",
            "text": f"👤 {paper['authors']}",
            "wrap": True,
        },
        {
            "type": "TextBlock",
            "text": f"🔗 {paper['url']}",
            "wrap": True,
        },
        {
            "type": "TextBlock",
            "text": f"📝 {ai.get('summary_ja', '―')}",
            "wrap": True,
        },
        {
            "type": "TextBlock",
            "text": f"🔍 関連度：{relevance_label}",
            "wrap": True,
        },
        {
            "type": "TextBlock",
            "text": f"💡 {ai.get('reason', '―')}",
            "wrap": True,
        },
    ]

    # Teams ワークフロー（Power Automate）対応のAdaptive Card形式
    # {"text": "..."} では "Attachments is null" エラーになるため、この形式を使用する
    return {
        "type": "message",
        "attachments": [
            {
                "contentType": "application/vnd.microsoft.card.adaptive",
                "content": {
                    "type": "AdaptiveCard",
                    "version": "1.2",
                    "body": body,
                },
            }
        ],
    }


def post_to_teams(paper: dict) -> bool:
    """1論文分のメッセージをTeams Webhookにポストする。成功時True、失敗時Falseを返す"""
    # Webhook URLが設定されていない場合はスキップ
    if not TEAMS_WEBHOOK_URL:
        print("  [スキップ] TEAMS_WEBHOOK_URL が .env に設定されていません")
        return False

    # Adaptive Card形式のペイロードを生成する
    payload = build_teams_payload(paper)

    print(f"  Teamsへ送信中: {paper['title'][:45]}...")
    try:
        response = requests.post(
            TEAMS_WEBHOOK_URL,
            headers={"Content-Type": "application/json"},
            data=json.dumps(payload, ensure_ascii=False),
            timeout=10,
        )
        # HTTPステータスコードが4xx/5xxの場合は例外を発生させる
        response.raise_for_status()
        print(f"  [送信成功] ステータスコード: {response.status_code}")
        return True

    except requests.exceptions.HTTPError as e:
        # Webhookからエラーレスポンスが返ってきた場合
        print(f"  [送信失敗] HTTPエラー: {e}")
        return False
    except requests.exceptions.RequestException as e:
        # タイムアウトやネットワーク接続エラーなどの場合
        print(f"  [送信失敗] 接続エラー: {e}")
        return False


# ===== メイン処理 =====
if __name__ == "__main__":
    # --- STEP1: PubMedから論文を取得 ---
    print("PubMedから論文を取得中...")
    id_list = search_pubmed(SEARCH_QUERY, MAX_RESULTS)
    papers  = fetch_paper_details(id_list)
    print(f"  → {len(papers)}件取得完了\n")

    # --- STEP4（前半）: Supabaseで重複チェックし、未処理の論文だけを絞り込む ---
    print("Supabaseで重複チェック中...")
    new_papers = []
    for paper in papers:
        pmid = paper.get("pmid", "")
        if is_already_posted(pmid):
            print(f"  [スキップ] pmid={pmid} はすでに投稿済みです")
        else:
            new_papers.append(paper)
    print(f"  → 新規論文: {len(new_papers)}件 / 取得: {len(papers)}件\n")

    if not new_papers:
        print("新規論文はありませんでした。処理を終了します。")
    else:
        # --- STEP2: 新規論文のみ OpenAI APIで解析 ---
        print("OpenAI APIで要約・関連度を解析中...")
        for i, paper in enumerate(new_papers, start=1):
            print(f"  ({i}/{len(new_papers)}) {paper['title'][:50]}...")
            paper["ai"] = analyze_with_openai(paper)
        print("  → 解析完了\n")

        # --- 結果を表示 ---
        display_papers(new_papers)

        # --- STEP3 + STEP4（後半）: 関連度が high / medium の論文を Teams に投稿し、成功したら Supabase に保存 ---
        # "low" の論文はノイズになるため送信対象外とする
        target_papers = [p for p in new_papers if p.get("ai", {}).get("relevance") in ("high", "medium")]

        print(f"{'='*60}")
        print(f"Teams投稿対象: {len(target_papers)}件 / 新規: {len(new_papers)}件")
        print(f"{'='*60}\n")

        if not target_papers:
            print("投稿対象の論文がありませんでした。")
        else:
            success_count = 0
            for paper in target_papers:
                if post_to_teams(paper):
                    success_count += 1
                    # Teams投稿が成功した論文のみ Supabase に保存して二重投稿を防ぐ
                    save_to_supabase(paper.get("pmid", ""))
            print(f"\n投稿完了: {success_count}/{len(target_papers)}件 送信成功")
