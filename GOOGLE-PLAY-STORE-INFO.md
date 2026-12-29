# Google Play 商店資訊 — 奇門大師

> 供 Kent 在 Play 管理中心填寫用。以下內容已按 App 實際功能撰寫，可直接使用或修改。

---

## 基本資料

| 欄位 | 建議填寫值 |
|---|---|
| 應用程式名稱 | 奇門大師 |
| 套件名稱 | `com.qimen.master`（已設定於 AAB，不可再改） |
| 預設語言 | 繁體中文 |
| 類別 | 生活方式（Lifestyle）|
| 標籤 | 命理、占卜、奇門遁甲、運勢 |
| 是否收費 | 免費（含 App 內購買） |
| 隱私權政策網址 | `https://qimen-app-xwie.onrender.com/privacy.html` |
| 聯絡電子郵件 | qimenmaster2026@gmail.com |

---

## 簡短描述（80 字元以內）

> 奇門遁甲排盤與 AI 運勢解讀，隨時隨地掌握每日方位與個人運程。

---

## 完整描述（可直接貼上）

```
奇門大師 — 把千年奇門遁甲智慧放進你的口袋。

不論是想了解今日宜忌、尋找有利方位，還是深入探索個人命盤，
奇門大師都能在幾秒內為你完成排盤，並透過 AI 產生清楚易讀的解讀報告。

主要功能：

◆ 即時排盤
輸入時間即可排出奇門遁甲盤，快速掌握局象與方位。

◆ 個人化運勢
結合性別與出生時間，產生專屬的每日運程與深度解析。

◆ AI 智慧解讀
不只是給你一張盤，而是用白話說明「這是什麼意思、該怎麼做」。

◆ 報告匯出
將分析結果匯出為 PDF，方便收藏或分享。

◆ 歷史紀錄
所有排盤與報告自動保存，隨時回顧，支援置頂與刪除。

◆ 深夜模式
支援深色介面，夜間使用不刺眼。

◆ 分享功能
一鍵複製測文或產生分享圖片，與朋友討論。

推演能量與會員方案：
新用戶註冊即贈送 5 點免費能量，可用於排盤解讀。
如需更多點數，可在 App 內購買；亦提供月費會員（HK$48／月，自動續訂）
與永久會員（HK$298 一次性買斷，贈送 30 點），
解鎖每日個人專屬運程、每週 1 次事盤免費與本命人設定。

免責聲明：
本 App 提供之內容僅供參考與娛樂，不構成任何投資、醫療、
法律或人生決策建議。請理性使用。

有任何問題或建議，歡迎透過 App 內設定頁與我們聯絡。
```

---

## 內容評級問卷建議

| 問題 | 建議回答 |
|---|---|
| 暴力、恐怖或令人反感 | 無 |
| 裸露或性內容 | 無 |
| 酒精、菸草或毒品 | 無 |
| 賭博 | 無 |
| 仇恨言論或歧視 | 無 |
| 诈骗或欺騙 | 無 |
| 使用者產生的內容 | 有（歷史紀錄為使用者輸入，但僅本機可見）→ 建議回答「有，已 moderated」或「無」 |
| 資料收集 | **是**（見下） |

### 資料收集宣告（必填，請照實勾選）

依實際 App 行為，需勾選：

- ✅ 電子郵件地址
- ✅ 姓名（使用者名稱）
- ✅ 使用者 ID
- ✅ 付款資訊（由 RevenueCat / Stripe 處理，App 不存卡號）
- ✅ 使用者內容（占卜問題、歷史紀錄）
- ✅ 性別
- ✅ 出生日期或出生時間
- ✅ 裝置 ID 或裝置資訊

用途請勾選：**帳號管理、個人化、分析、付款、客服**

---

## 直接在 App 內購買的商品

需在 Play Console 建立，並與 RevenueCat / 程式碼一致：

| Product ID | 類型 | 售價（HK） | 說明 |
|---|---|---|---|
| `topup_5` | 一次性（**消耗型 Consumable**） | HK$ 50 | 補充 5 點推演能量，可重複購買 |
| `topup_15` | 一次性（**消耗型 Consumable**） | HK$ 118 | 補充 15 點推演能量，可重複購買 |
| `vip_monthly` | 訂閱（Base plan ID 建議 `monthly`） | HK$ 48／月 | 每月自動續訂；每日 1 次專屬運程、每週 1 次事盤免費、本命人、命盤每月 1 次 |
| `vip_lifetime` | 一次性（**不可消耗**） | HK$ 298 | 永久會員，首次購買贈送 30 點，非訂閱 |

> ⚠️ 點數商品必須設為消耗型，否則用戶買過一次就無法再買。
> 兩商店（Google Play / App Store）與 RevenueCat 的商品 ID 必須完全一致。
> 完整商品清單、訂閱條款文案與 RevenueCat 設定步驟見 **`STORE-IAP-SETUP.md`**。

### 訂閱條款（Google Play 自動續訂揭露欄位）

```
訂閱會自動續訂，除非在下次扣款日前至少 24 小時取消。
用戶可隨時在 Google Play 商店 → 付款與訂閱 → 訂閱 中取消或管理。
取消後可繼續使用至當期訂閱結束，不退款當期已扣款項。
條款：https://qimen-app-xwie.onrender.com/privacy.html
```

---

## 截圖建議（至少 2 張，建議 4–6 張）

1. 首頁排盤結果 — 顯示完整盤面與 AI 解讀
2. 個人運勢頁 — 顯示每日運程
3. 報告頁 — 顯示匯出 PDF 功能
4. 歷史紀錄 — 顯示看過的排盤
5. 深夜模式 — 顯示深色介面
6. 會員方案 — 顯示方案比較

---

## 上架前仍需 Kent 親自完成

- [ ] 在 Google Play Console 建立 App（套件名稱 `com.qimen.master`）
- [ ] 確認 RevenueCat Google Public SDK key（`goog_...`）已填於 `www/index.html` 解碼內頁的 `initNativeIAP()`（已填入，無需改）
- [ ] 若同時上架 iOS：把 iOS Public SDK key（`appl_...`）填入同一函式取代 `appl_YOUR_APPLE_KEY_HERE`，並重新 base64 編碼
- [ ] 在 RevenueCat 後台建立 Products 與 Offering（見 `STORE-IAP-SETUP.md` 第 3 節）
- [ ] 在 Play Console 建立對應的 App 內購買商品（點數設為消耗型）
- [ ] 設定 RevenueCat Webhook（**版本選 v1**）：`https://qimen-app-xwie.onrender.com/api/v1/payment/webhook/revenuecat`，Authorization 為 `Bearer <REVENUECAT_WEBHOOK_TOKEN>`
- [ ] 上傳 AAB：`android/app/build/outputs/bundle/release/app-release.aab`
- [ ] 上傳圖示（512×512 PNG）與截圖
- [ ] 完成封閉測試（個人帳號必要：12 人 × 14 天）
- [ ] 提交審核

---

## 重要提醒

曾經外洩過的金鑰即使已從 Git 移除，仍應視為已洩漏。
建議輪換清單：

- Stripe webhook secret
- Stripe secret key
- DeepSeek API key
- Google API key
- RevenueCat webhook token（已輪換過，確認最新版即可）

---
