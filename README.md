# 科研推薦器

繁體中文桌面程式。輸入第 9 期科研進度、目標及權重後，產生優先級表與可貼入 AzurLaneAutoScript（ALAS）的自訂科研過濾器。

## 開啟程式

Windows 可直接雙擊 `科研推薦器.exe`。執行檔內含 Python、介面和科研資料。進度儲存在 EXE 同層的 `.local/profile.json`，與同一資料夾內的原始碼版本共用。移動 EXE 時，可把 `.local/profile.json` 一起複製到新位置的 `.local` 資料夾。

從原始碼執行需要 Python 3.10 以上、Tkinter 與 Pillow。先在專案資料夾安裝依賴。安裝完成後，Windows 可雙擊 `啟動.cmd` 或執行 `python app.py`。

    python -m pip install -r requirements.txt
    python app.py

可用以下指令在終端機驗證目前設定並印出過濾器。

    python app.py --check

## 重新打包 EXE

在 Windows 的 Python 環境安裝依賴與 PyInstaller，然後在專案資料夾執行打包指令。完成後，專案根目錄會產生 `科研推薦器.exe`。

    python -m pip install -r requirements.txt
    python -m pip install pyinstaller==6.22.3
    python build_exe.py

圖示和港景背景位於 `assets/`。Git 追蹤原始碼、資源和打包腳本，EXE 成品可在 GitHub Releases 下載。

## 使用方式

1. 填入各艦的開發等級、現有藍圖和目標總張數。本級進度每 10 點折算為 1 張，可與背包藍圖合計。
2. 填入 Ta 152 的持有裝備數、現有圖紙和希望持有的總件數。每件需要 50 張。
3. 設定截止日及資源偏好，點「產生推薦」。在「達標預估」查看各目標缺口、所需日均，以及估計的日期。
4. 在「優先級與過濾器」按「複製」，貼到 ALAS 的「科研過濾器 → 自訂」。調整 ALAS 本身的物資、魔方與部件選項，使它們符合你在推薦器使用的限制。

「刷新前接受名次」控制 reset 放在第幾條規則後。用完刷新後，ALAS 會依後面的順位繼續選。保底選「最短」或「最省」可跨期。ALAS 本身仍會依設定做強制選取。

## 科研權重與限制

| 參數 | 範圍 | 預設 | 調大後的效果 |
| --- | --- | ---: | --- |
| 省物資傾向 | 0 以上 | 0 | 花費物資越多的項目扣分越重。 |
| 省魔方傾向 | 0 以上 | 0 | 花費魔方越多的項目扣分越重。 |
| 缺心智傾向 | 0 以上 | 0 | 越重視心智單元的產出。 |
| 低頻上線傾向 | 0～100 | 0 | 越重視少開幾次科研，通常更偏向長項目。 |
| 彩船／金船藍圖比 | 0 以上 | 1E+16 | 每張彩船藍圖等值的金船張數，越大越偏向彩船。 |
| 彩裝／彩船圖紙比 | 0 以上 | 100 | 每張彩裝圖紙等值的彩船張數，越大越偏向彩裝。 |
| 刷新前接受名次 | 1 以上的整數 | 14 | 刷新前願意接受的順位越多，最多到全部項目。 |
| 最長科研時數 | 0 小時以上，0 為不限 | 12 | 正值越大，能納入越長的項目。 |

下方五個選項預設勾選，按「產生推薦」後生效。

- **允許消耗物資**。取消勾選會排除須支付物資的項目。
- **允許消耗魔方**。取消勾選會排除須消耗魔方的項目。
- **允許消耗強化部件**。取消勾選會排除須交付強化部件的項目。
- **允許拆解裝備**。取消勾選會排除須拆解裝備的「試驗品募集」。
- **依剩餘目標調整順位**。勾選後，各艘船及彩裝的圖紙收益會乘上各自的剩餘張數比例。達標後，該圖紙的排序權重降至 0。取消勾選時使用固定的圖紙權重。

程式自動校正原表的性價比參考值。截止日用於計算所需日均和期限判定。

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
