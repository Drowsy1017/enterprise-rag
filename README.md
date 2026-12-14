# 企業 RAG 知識庫

以 FastAPI 提供 JSON API，Ollama 在本機建立向量與生成回答，Qdrant 保存向量、原文片段與來源。支援繁體中文純文字，PDF、Office 或掃描文件需先抽取文字。此版本採單機部署。

## Lesson 1 · 瀏覽器示範

服務啟動後，開啟 [知識庫問答](http://127.0.0.1:8080/)，貼入 .env 的 RAG_CLIENTS 中 writer 的 key 值，按「測試連線」。保留預填範例，依序按「匯入知識庫」、「只搜尋原文」、「送出提問」。比對回答中的期限和引用片段，最後按文件旁的「刪除」清理示範資料。重新整理會清除頁面上的金鑰和匯入紀錄，已寫入的文件仍保留。

FastAPI 直接提供 rag/demo.html，瀏覽器透過同源 fetch 呼叫現有 API。相較於另架 React 開發伺服器，此單頁不需要 Node 或跨來源設定。若日後需要複雜的多頁狀態管理，可再考慮元件框架。頁面以 textContent 呈現文件與回答，避免將輸入當成 HTML 執行。若回傳片段共 n 個字元，建立及保存這些文字的時間和空間都是 O(n)。

面試練習：當「只搜尋原文」能找出正確期限，但「送出提問」答錯時，你會如何定位問題？

## Windows 快速啟動

先啟動 Docker Desktop 的 Linux 容器引擎。使用 Python 3.11，第一次建立虛擬環境後再安裝依賴。

```powershell
py -3.11 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements-dev.txt
& $python manage.py init
docker compose up -d --build
& $python manage.py pull
& $python manage.py smoke
```

已有 .venv 時可從設定 $python 開始。init 只在 .env 不存在時建立隨機 demo 寫入金鑰。pull 將 bge-m3 與 qwen2.5:1.5b 下載到模型卷。smoke 使用第一把 writer 金鑰，檢查模型與向量庫、匯入隨機資料、驗證搜尋與問答來源，再刪除並檢查結果。只在測試租戶執行。這項測試檢查回答是否包含預期的天藍色，無法代表整體回答正確率。

開啟 [Swagger UI](http://127.0.0.1:8080/docs)，按 Authorize 填入 .env 中的 key。也可以在專案根目錄用 Python 操作。

```python
import httpx
from rag.config import Settings

key = Settings().clients[0].key.get_secret_value()
with httpx.Client(base_url="http://127.0.0.1:8080", headers={"X-API-Key": key}, timeout=180) as api:
    doc = api.post("/v1/documents", json={"title":"差旅規範","text":"差旅費需於返程後十日內申請。"}).raise_for_status().json()
    print(doc)
    query = {"question":"返程後多久要申請差旅費？","top_k":3}
    print(api.post("/v1/ask", json=query).raise_for_status().json())
```

| 路徑 | 權限 | 用途 |
| --- | --- | --- |
| GET /health/live | 公開 | 檢查 API 程序 |
| GET /health/ready | reader 或 writer | 確認模型存在、實際嵌入並檢查或初始化集合 |
| POST /v1/documents | writer | title 最多 200 字，text 最多 50,000 字，回傳 document_id 與 chunks |
| POST /v1/search | reader 或 writer | question 最多 500 字，top_k 為 1 至 8，預設 4 |
| POST /v1/ask | reader 或 writer | 同搜尋輸入，回傳 answer 與 sources |
| DELETE /v1/documents/{document_id} | writer | 僅刪除所屬租戶的片段，無匹配也回傳 204 |

同租戶、同標題與內文在去除首尾空白後產生固定 ID。重送會覆寫相同片段。改稿會產生新 ID，請保存回傳的 ID，確認新版可查後再刪除舊版。sources 依相似度排序，回答中的 [1] 指第一筆來源。index 從 0 起算。引用由模型產生，重要結論請對照原文。無命中時直接回覆查無資料。模型僅輸出引用編號時，系統會明確標示並展示最相關片段的原文。

## 設定與維運

- .env 的 RAG_CLIENTS 是單行 JSON 陣列，每項包含 tenant、role 與 key。role 可為 reader 或 writer。每把金鑰須唯一且至少 32 個可見 ASCII 字元，建議以 secrets.token_hex(32) 產生。不同部門如需隔離，請使用不同 tenant。同租戶內的所有文件彼此可見。
- RAG_EMBED_MODEL 預設 bge-m3。init 選用較小的 RAG_CHAT_MODEL=qwen2.5:1.5b 方便本機驗證，未指定時程式使用 qwen2.5:7b。修改後執行 docker compose up -d 和模型下載步驟。
- RAG_CHUNK_SIZE 預設 600 字，RAG_OVERLAP 預設 80 字，步長至少 100。RAG_MIN_SCORE 預設 0.45，應以真實問題集調校。RAG_TIMEOUT 預設 120 秒，適用於 Ollama HTTP 各階段。
- RAG_COLLECTION 預設 knowledge_v1，集合名稱附加嵌入模型名稱與切片參數摘要。變更任一項後請從原始資料重新匯入，還原設定可切回舊集合。同名模型若更新權重或切片程式改版，請手動更換集合前綴。刪除只影響當前集合，留存管理需涵蓋舊集合與備份。
- Docker 僅綁定本機 8080，兩個後端僅在 Compose 網路內提供服務。獨立執行 API 時可設定 RAG_QDRANT_URL、RAG_QDRANT_KEY、RAG_OLLAMA_URL，再執行 python -m uvicorn rag.main:app --port 8080 --no-access-log。
- 401 表示金鑰無效，403 表示權限不足，422 表示輸入有誤。503 時執行 docker compose ps、docker compose logs --tail 50 api 和 docker compose exec ollama ollama list，核對模型、連線與向量維度。以 X-Request-ID 對照 API 日誌。
- docker compose down 會停止服務並保留資料卷。上線前請配置 TLS、入口限流與請求大小限制、機密管理、儲存加密、備份還原演練與監控。單機版未提供高可用、企業 SSO 或文件級 ACL。

## 測試

```powershell
& $python -m pytest -q
& $python -m ruff check rag tests manage.py
& $python -m ruff format --check rag tests manage.py
```

離線測試使用 Qdrant 記憶體模式與模擬 Ollama HTTP 回應，不需要 Docker。開發規範見 [AGENTS.md](AGENTS.md)。
