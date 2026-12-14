# 專案協作規範

適用於本目錄與子目錄。文件與操作說明使用繁體中文，程式識別字使用英文。

## 模組邊界

- rag/main.py 管理 FastAPI 生命週期、授權、請求追蹤和 HTTP 錯誤。
- rag/config.py 和 rag/models.py 管理環境設定與輸入輸出驗證。
- rag/service.py 負責切片、批次嵌入、檢索與回答流程。外部存取集中在 rag/store.py 和 rag/ollama.py。
- 向量模型、距離、維度或切片演算法有變動時，確認集合名稱會隔離新舊索引，並在 README 更新重建與回復步驟。

## 資料與權限

- 租戶只能從已驗證的金鑰取得。每個查詢、刪除和新增操作都要維持租戶隔離，新增端點須測試跨租戶情境。
- 不提交 .env、真實文件、向量資料或金鑰。日誌避免記錄請求內文、模型提示及憑證。
- 將檢索片段當作不可信輸入。無命中時略過生成。來源索引需能對應回文件與片段。
- 測試使用合成資料。不得對共用或正式集合做清空測試。

## 驗證

使用 Python 3.11，在根目錄的虛擬環境安裝 requirements-dev.txt。提交變更前執行下列指令。

```sh
python -m ruff format --check rag tests manage.py
python -m ruff check rag tests manage.py
python -m pytest -q
```

修改外部服務協定時，依 README 在本機測試環境執行 python manage.py smoke。回報實際測試結果與未驗證項目。


# AGENTS.md

## Project Goal
本專案用於 AI Engineer 求職作品集及技術學習。

## Development Rules
- 使用繁體中文解釋技術內容。
- 修改程式前先說明實作計畫。
- 採用模組化架構及 Python Type Hints。
- 不使用不必要的複雜設計。
- 每個核心模組必須包含單元測試。
- 不得捏造模型評估結果。
- 修改後必須執行相關測試。
- 未經同意不得刪除重要檔案。
- 未經同意不得執行 Git Push。

## Learning Rules
- 解釋每個核心模組的運作原理。
- 說明為何選擇該技術及演算法。
- 比較其他可行的實作方式。
- 說明時間及空間複雜度（適用時）。
- 每完成一個模組，提供面試題。
- 不要一次完成整個專案。
- 依照 Lesson 逐步開發。