# 奇門大師 — Google Play / Apple App Store 內購買上架對照表

> 適用版本：定價月費 HK$48、永久 HK$298（送 30 點）、點數 5 點 HK$50 / 15 點 HK$118
> 最後更新：2026-12-29
> 原則：**App 內只走官方 IAP（Play Billing / StoreKit，經 RevenueCat 統一）；Stripe 只留給瀏覽器網頁版。**

---

## 0. 現況：哪些已經做好了，哪些還要補

| 項目 | 狀態 | 位置 |
|---|---|---|
| App 原生付款分流 | ✅ 已就緒 | `www/index.html` 解碼內頁 `buyProduct()`：`window.Capacitor.isNativePlatform()` 時走 `Purchases.purchasePackage()` 並直接 `return`，不跳 Stripe |
| RevenueCat 後端 Webhook | ✅ 已就緒 | `routers/payment.py` `POST /api/v1/payment/webhook/revenuecat`（Bearer token 驗證、event id 冪等、永久會員送 30 點） |
| Android Public SDK Key | ✅ 已填入 | `goog_xMCMnTlaKLMhNdoYDNsMTZzsQvp`（解碼內頁 `initNativeIAP()`） |
| iOS Public SDK Key | ⏸ 暫緩 | `appl_YOUR_APPLE_KEY_HERE`（解碼內頁 `initNativeIAP()`）；Apple 開發者帳號開通後再補，不影響 Android |
| RevenueCat Android 插件 | ✅ 已安裝 | `@revenuecat/purchases-capacitor ^13.5.1`，已註冊於 `android/app/src/main/assets/capacitor.plugins.json` |
| Android 包名 | ✅ 已對齊 | `capacitor.config.json` 與 `android/app/build.gradle` 皆為 `com.qimen.master` |
| 恢復購買 | ✅ 已接 | `initNativeIAP()` 呼叫 `Purchases.syncPurchases()` |
| 訂閱取消時權益保留至期末 | ✅ 已修正 | `CANCELLATION` 不再立即降級，改由 `EXPIRATION` 降級 |
| 購買頁「自動續訂」提示 | ✅ 已補 | `topupModal` 四個按鈕下方，可用 `python tools/update_www_bundle.py` 維護 |

> ⚠️ `www/index.html` 是 **純 ASCII 外殼 + base64 內嵌頁面**，修改內頁後必須重新 base64 編碼寫回，不能只改純文字。

---

## 0.5 目前執行路線：先打通 Android（iOS 暫緩）

程式端已全部就緒，剩餘工作只在 **Google Play Console** 與 **RevenueCat 後台**，照這個順序做：

1. **Google Play Console**：建 4 個商品（第 1 節），點數設消耗型、月費 Base plan 用 `monthly`。
2. **RevenueCat**：目前已有 Android App（`Qimen App (Play Store)`，`goog_...`），只需補 Products、Offering、Entitlement `vip` 與 Webhook（第 3 節 Step 2–5，Webhook 選 **v1**）。
3. **沙盒驗證**：Play 封測人員加入自己的 Gmail → 裝測試版下單 → 到 Render Logs 確認 `收到 App 金流事件` 與點數／會員更新（第 3 節 Step 7）。
4. 日後開通 Apple 開發者帳號後，再回來做第 3 節 Step 1 / Step 6 的 iOS 部分。

---

## 1. 兩商店商品清單與售價（對照表）

四個商品 ID 在 **Google Play、App Store、RevenueCat、後端、前端全部保持一致**，這樣 `routers/payment.py` 不用再改。

| 前端 plan code | 顯示名稱 | 售價（HK） | 類型 | Google Play | App Store | RevenueCat Product Type | 後端權益 |
|---|---|---|---|---|---|---|---|
| `vip_monthly` | 月費會員 | **HK$ 48／月** | 自動續訂訂閱 | 訂閱，Base plan ID 建議 `monthly` | 自動續訂訂閱 | Subscription | `membership_type=monthly`；每日 1 次專屬運程、每週 1 次事盤免費（週一重置）、本命人、命盤每月 1 次 |
| `vip_lifetime` | 永久會員（一次性買斷） | **HK$ 298** | 一次性買斷 | 一次性商品（One-time product），**不設消耗** | **Non-Consumable**（切勿用「Lifetime Subscription」） | Non-Subscription / Non-Consumable | `membership_type=lifetime`；同月費權益＋首次購買送 **30 點** |
| `topup_5` | 基礎能量 5 點 | **HK$ 50** | 消耗型 | 一次性商品，**設為消耗型 Consumable** | Consumable | Non-Subscription / **Consumable** | `+5` 點（`_credit_amount_for_product`） |
| `topup_15` | 深度能量 15 點 | **HK$ 118** | 消耗型 | 一次性商品，**設為消耗型 Consumable** | Consumable | Non-Subscription / **Consumable** | `+15` 點（`_credit_amount_for_product`） |

### 關鍵對應細節

- **Google Play 訂閱 ID 會帶 base plan**：RevenueCat 收到的是 `vip_monthly:monthly`；`_membership_for_product()` 已用 `split(":")[0]` 處理，所以 Base plan ID 用 `monthly` 即可，不用改程式。
- **點數商品必須設為 Consumable**：若設成 Non-Consumable，用戶買過一次後就無法再次購買。 RevenueCat 在 `purchasePackage()` 會自動向商店送 consume 呼叫。
- **永久會員的 30 點只在 `INITIAL_PURCHASE` 發一次**：`RENEWAL` / `PRODUCT_CHANGE` 不重複送點，避免刷點。
- **Apple  price tier**：若香港區 App Store 無精確對應 HK$48 / HK$298 的既有價格階梯，選最接近檔位並同步修改前端文案，避免「頁面寫 48、商店扣 58」的爭議。
- **網頁 Stripe 的四個 Price ID 與商店售價各自獨立**：`STRIPE_PRICE_VIP` / `STRIPE_PRICE_LIFETIME` / `STRIPE_PRICE_5_CREDITS` / `STRIPE_PRICE_15_CREDITS`，改價時別漏掉。

### 佣金試算（供定價覆核）

| 商品 | 售價 | 15% 小企業方案實收 | 30% 標準費率實收 |
|---|---|---|---|
| 月費會員 | HK$ 48 | HK$ 40.80 | HK$ 33.60 |
| 永久會員 | HK$ 298 | HK$ 253.30 | HK$ 208.60 |
| 5 點 | HK$ 50 | HK$ 42.50 | HK$ 35.00 |
| 15 點 | HK$ 118 | HK$ 100.30 | HK$ 82.60 |

> 兩店的小企業方案門檻均為年營收低於 US$1M，符合可減至 15%。AI 推演有實際 API 成本，若日後改走 30%，建議先覆核單次推演成本再調價。

---

## 2. 訂閱條款文案（可直接複製貼上）

### A. 購買頁／商店商品說明（繁體中文）

```
【月費會員｜HK$48／月】
每月自動續訂，解鎖每日 1 次個人專屬運程、每週 1 次事盤免費（每週一重置）、
本命人設定與每月 1 次命盤免費。訂閱將於每個月同一日自動扣款，
除非您在到期前至少 24 小時取消。可隨時於 Google Play 或 App Store
的帳號訂閱設定中取消，取消後權益保留至當期結束。

【永久會員｜HK$298 一次性買斷】
一次性購買，非訂閱、不會自動扣款。永久享有月費會員所有權益，
並於首次購買時贈送 30 點推演能量。

【推演能量 5 點／HK$50、15 點／HK$118】
一次性購買的消耗型點數，不會自動續訂，點數僅供本 App 推演使用，
不可兌換現金或轉讓。
```

### B. 隱私權政策新增段落（已寫入 `www/privacy.html`）

> 見該檔「九、訂閱與 App 內購買」：包含自動續訂、取消方式、恢復購買、退款與條款連結。

### C. Google Play Console「訂閱條款／自動續訂揭露」欄位

```
訂閱會自動續訂，除非在下次扣款日前至少 24 小時取消。
用戶可隨時在 Google Play 商店 → 付款與訂閱 → 訂閱 中取消或管理。
取消後可繼續使用至當期訂閱結束，不退款當期已扣款項。
條款：https://qimen-app-xwie.onrender.com/privacy.html
```

### D. App Store Connect「自動續訂訂閱」說明 / 客服網址

```
Auto-renewable subscription: HK$48 per month, renews automatically
unless cancelled at least 24 hours before the end of the current period.
Manage or cancel in Settings > Apple Account > Subscriptions.
Terms & Privacy: https://qimen-app-xwie.onrender.com/privacy.html
Support: qimenmaster2026@gmail.com
```

> 若 App 同時支援繁體與簡體介面，App Store 的「本地化」可另加簡體中文版說明；商店條款本身以繁體為主即可。

---

## 3. RevenueCat 設定步驟（照順序做）

### Step 1｜建立 App 並綁定兩間商店

1. 登入 [RevenueCat Dashboard](https://app.revenuecat.com/) → **Projects → Apps → + New App**。
2. 建立 **Android App**：Bundle ID `com.qimen.master`，貼上 Google Play 的 Service Account JSON（在 Google Play Console → 設定 → 開發人員帳號 → Google Cloud 專案 → 建立服務帳號並授予「財務」/「訂閱」權限）。
3. 建立 **iOS App**：Bundle ID `com.qimen.master`（需與 Xcode 的 Bundle Identifier 一致），上傳 App Store Connect 的 `.p8` In-App Purchase Key（App Store Connect → 使用者與存取權 → 金鑰 → App Store Connect API）。
4. 兩個 App 放在**同一個 Project**，共用同一組 Entitlement 與 Offering，後端只需一套商品 ID。

### Step 2｜建立 Entitlement（權限標籤）

- **Project → Entitlements → + New**，建議名稱：`vip`、`pro`（或 `qimen_vip`）。
- 把 `vip_monthly` 與 `vip_lifetime` 都掛到同一個 entitlement。
- 點數商品（`topup_5`、`topup_15`）**不掛 entitlement**，純靠 webhook 加點。

### Step 3｜建立 Products

**Project → Products → + New Product**，逐筆建立：

| Product ID | Product Type | 對應商店 |
|---|---|---|
| `vip_monthly` | Subscription | Google Play 訂閱 (`vip_monthly`，base plan `monthly`) ＋ App Store 自動續訂訂閱 |
| `vip_lifetime` | Non-Subscription（Non-Consumable） | Google Play 一次性商品 ＋ App Store Non-Consumable |
| `topup_5` | Non-Subscription（**Consumable**） | Google Play 消耗型 ＋ App Store Consumable |
| `topup_15` | Non-Subscription（**Consumable**） | Google Play 消耗型 ＋ App Store Consumable |

> 在兩間商店後台建立的 Product ID 必須**完全等於**上表，大小寫一致。

### Step 4｜建立 Offering 與 Package

- **Project → Offerings → 建立 Offering**（例如 `default`），設為 **Current Offering**。
- 加入 4 個 Package，Package identifier 建議直接用 `vip_monthly` / `vip_lifetime` / `topup_5` / `topup_15`，各自對應 Step 3 的 Product。
- 前端 `findPurchasePackage(planType)` 會先以 package identifier、再以 product identifier 比對，四個 package 建好後購買流程會直接走 offering。

### Step 5｜設定 Webhook（關鍵：選 v1）

- **Project → Integrations → Webhooks → + New Webhook**
- URL：`https://qimen-app-xwie.onrender.com/api/v1/payment/webhook/revenuecat`
- **Webhook version：選 `v1`**（後端解析 `payload.event.type` / `app_user_id` / `product_id` 是 v1 格式；若選 v2 會解析不到）
- Authorization header：`Bearer <REVENUECAT_WEBHOOK_TOKEN>`，與 Render 環境變數 `REVENUECAT_WEBHOOK_TOKEN` 一致
- 勾選事件：`INITIAL_PURCHASE`、`RENEWAL`、`NON_RENEWING_PURCHASE`、`CANCELLATION`、`EXPIRATION`、`BILLING_ISSUE`、`PRODUCT_CHANGE`
- 存檔後按「Send test event」確認後端回 200，並在 Render log 看到「收到 App 金流事件」。

### Step 6｜填入 iOS Public SDK Key 並重新打包

1. RevenueCat → **iOS App → API Keys → Public SDK key**（`appl_...`）。
   > 若 API keys 頁只看得到 `test_...`（Test Store）或 `goog_...`（Play Store），代表 **尚未建立 iOS App**；請先回到 Step 1 建立 iOS App，系統才會自動產生 `appl_...` 的 Public SDK key（key 無法手動新增或改名）。
2. 解碼 `www/index.html` 的 base64 內頁，把 `initNativeIAP()` 中
   `await Purchases.configure({ apiKey: "appl_YOUR_APPLE_KEY_HERE" });`
   換成真實 key，再重新 base64 寫回外殼。
3. Android 的 `goog_xMCMnTlaKLMhNdoYDNsMTZzsQvp` 已填，不用動。
4. 執行 `npx cap copy android`（Android）與 `npx cap sync ios`（iOS）同步資源。

### Step 7｜SandBox 測試（兩邊都要跑）

| 測試項目 | 預期結果 |
|---|---|
| 安裝測試版、登入帳號 | `Purchases.logIn({ appUserID: 用戶 id })` 成功，後端 webhook 的 `app_user_id` 能對應到 `users.id` |
| 買 `vip_monthly` | 後端 `membership_type=monthly`、`subscription_status=active`；每日運程與每週事盤免費生效 |
| 買 `vip_lifetime` | `membership_type=lifetime` 且 `credits +30`（僅首次） |
| 買 `topup_5` / `topup_15` | 點數 +5 / +15，且**可重複購買** |
| 取消訂閱（尚未到期） | 收到 `CANCELLATION`，**權益保留至期末**；到期收到 `EXPIRATION` 才降為 free |
| 重裝 App / 換裝置登入 | `syncPurchases()` 恢復購買，權益不遺失 |
| 重複投遞同一 webhook | 回 `already_processed`，不重複加點 |

> Apple Sandbox 帳號在 App Store Connect → 測試人員；Google Play 封測人員在 Play Console → 封閉測試 → 測試人員。

### Step 8｜Render 環境變數覆核

| 變數 | 用途 | 狀態 |
|---|---|---|
| `REVENUECAT_WEBHOOK_TOKEN` | 驗證 webhook Bearer token，**必填** | 請確認與 Step 5 一致 |
| `STRIPE_SECRET_KEY` | 網頁版 Stripe，正式上架前換 `sk_live_` | 待確認 |
| `STRIPE_PRICE_*` | 網頁版 4 個 Price ID，售價需同步為 48 / 298 / 50 / 118 | 待確認 |
| `STRIPE_WEBHOOK_SECRET` | 網頁版 Stripe webhook | 待確認 |

---

## 4. 上架前檢查清單

### Android（現在進行）

- [x] `topupModal` 補上自動續訂提示（見第二節 A）
- [x] Android Package ID、RevenueCat 插件與 Public SDK key 皆已就緒
- [ ] Google Play Console 建立 4 個商品（ID 完全一致、點數設 Consumable、月費 Base plan `monthly`）
- [ ] 填好售價 HK$48 / HK$298 / HK$50 / HK$118，並貼上第二節條款文案
- [ ] 填好隱私權政策網址 `https://qimen-app-xwie.onrender.com/privacy.html` 與客服信箱 `qimenmaster2026@gmail.com`
- [ ] RevenueCat 建好 Entitlement `vip`、4 個 Product、4 個 Package
- [ ] RevenueCat Webhook 設為 **v1**、URL 與 Bearer token 正確、測試事件回 200
- [ ] 封測完整跑過第 3 節 Step 7 的 7 項測試
- [ ] 完成封閉測試（個人帳號需 12 人 × 14 天）
- [ ] 上傳 AAB 並提交審核

### iOS（開通 Apple 開發者帳號後再做）

- [ ] App Store Connect 建立 4 個商品（永久會員選 Non-Consumable，不用 Lifetime 訂閱）
- [ ] RevenueCat 建立 iOS App 並取得 `appl_...` Public SDK key
- [ ] `www/index.html` 換上真實 iOS key、重新 base64 編碼、`npx cap sync ios`
- [ ] 跑過 Sandbox 測試並確認訂閱條款、自動續訂、取消方式皆已揭露

---

## 5. 特別提醒

1. **App 內不可引導用戶去別處買更便宜的點數**：不要出現「網頁儲值比較划算」「前往官網購買」等字樣，避免違反兩店反引導條款。
2. **永久會員的命名**：商品 ID 保留 `vip_lifetime`（程式已綁定），但商店顯示名稱建議用「永久會員（一次性買斷）」， Apple 審核對「Lifetime 訂閱」較敏感。
3. **退款與點數**：若用戶退款後仍保留已發點數，可能產生濫用；兩店退款通知會由 RevenueCat 推 `CANCELLATION` / `EXPIRATION`，目前後端不自動扣回已發點數，封測階段可接受，正式營運後再視退款率補上。
