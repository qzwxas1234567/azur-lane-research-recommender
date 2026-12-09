# 科研推薦器

繁體中文桌面程式。輸入第 9 期科研進度、目標及權重後，產生優先級表與可貼入 AzurLaneAutoScript（ALAS）的自訂科研過濾器。

## 開啟程式

需要 Python 3.10 以上與 Tkinter，無須安裝其他 Python 套件。首次使用可執行 `python -m tkinter` 確認 Tkinter 能開啟視窗。

在 Windows 雙擊「啟動.cmd」，也可以在專案資料夾執行以下指令。

    python app.py

可用以下指令在終端機驗證目前設定並印出過濾器。

    python app.py --check

## 使用方式

1. 填入各艦的開發等級、現有藍圖和目標總張數。本級進度每 10 點折算為 1 張，可與背包藍圖合計。
2. 填入 Ta 152 的持有裝備數、現有圖紙和希望持有的總件數。每件需要 50 張。
3. 設定截止日及資源偏好，點「產生推薦」。在「達標預估」查看各目標缺口、所需日均，以及估計的日期。
4. 在「優先級與過濾器」按「複製」，貼到 ALAS 的「科研過濾器 → 自訂」。調整 ALAS 本身的物資、魔方與部件選項，使它們符合你在推薦器使用的限制。

「刷新前接受名次」控制 reset 放在第幾條規則後。用完刷新後，ALAS 會依後面的順位繼續選。保底選「最短」或「最省」可跨期。ALAS 本身仍會依設定做強制選取。

## 參數預設

| 原表欄位 | 參數 | 預設 |
| --- | --- | ---: |
| E5 | 省物資傾向 | 0 |
| E6 | 省魔方傾向 | 0 |
| E7 | 缺心智傾向 | 0 |
| E8 | 低頻上線傾向 | 0 |
| E9 | 每張彩船圖紙等值的金船圖紙 | 1E+16 |
| E10 | 每張彩裝圖紙等值的彩船圖紙 | 100 |
| E11 | 刷新前接受名次 | 14 |

這些欄位都可調整。程式自動校正原表的性價比參考值。預設啟用「依剩餘目標調整順位」，各目標的收益再乘上剩餘張數占目標的比例。關掉這個選項可比較固定權重的排序。截止日用於計算所需日均和期限判定。

## 資料與模型

- data/projects.json 收錄 ALAS 的 65 筆第 9 期項目，包括代碼、時數、消耗、條件和可能產出。[ALAS 項目資料](https://github.com/LmeSzinc/AzurLaneAutoScript/blob/master/module/research/project_data.py)
- data/legacy.json 整理原科研推薦 Excel 的 29 類刷出權重、每小時產出、加權參數和刷新規則。這些是第 5 期的參考值。日均和日期是模型估算。
- data/development.json 收錄金船、彩船各開發等級的累積需求。[開發船塢](https://wiki.biligame.com/blhx/开发船坞#蓝图需求)
- 第 9 期定向項目按艦名列出，非定向船圖按稀有度平均分配。各艦定向的刷出權重以同稀有度平均分配。模型以固定分布估算，實際科研中，同一艦達標後的出現率會變動。ALAS 會略過 B 類資料收集和 T 類委託，所以兩類只留在參考資料中。[ALAS 自訂過濾器語法](https://github.com/LmeSzinc/AzurLaneAutoScript/wiki/filter_string_cn)

每次產生推薦會把進度與偏好儲存在 `.local/profile.json`。`.gitignore` 排除本機進度、原始 Excel 工作簿及預設檔名的匯出檔。若改用其他檔名匯出，請將檔案放到專案外或 `.local`。

程式的共用資料以 JSON 儲存在 `data/`。計算、過濾規則與匯出格式位於 `research.py`，操作介面位於 `app.py`。

## 用 Git 保留變更

修改後先查看變更，選擇要提交的檔案，再檢查暫存區。以下以編輯 `research.py` 為例，設定 GitHub 遠端後可用 `git push` 同步本機提交。

    git status --short
    git diff
    git add research.py
    git diff --cached
    git commit -m "說明這次修改"
    git push
    git log --oneline -5

## 驗證

    python -m unittest discover -s tests -v

測試覆蓋舊表日均回歸值、進度缺口、權重與資源限制，以及輸出的 ALAS 過濾規則。
