#!/usr/bin/env python3
"""更新 www/index.html 內嵌的 base64 頁面（iOS RevenueCat Key / 訂閱提示）。

用法：
  python tools/update_www_bundle.py --check
  python tools/update_www_bundle.py --ios-key appl_你的真實key
  python tools/update_www_bundle.py --ios-key appl_你的真實key --add-notice
  python tools/update_www_bundle.py --add-notice
"""
import argparse
import base64
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
INDEX = ROOT / "www" / "index.html"
B64_RE = re.compile(r'(data-bundle-b64=")([A-Za-z0-9+/=]+)(")')
IOS_PLACEHOLDER = 'apiKey: "appl_YOUR_APPLE_KEY_HERE"'

NOTICE_OLD = '''                </button>
            </div>
        </div>
    </div>
      
    <div id="authModal"'''
NOTICE_NEW = '''                </button>
                <div class="text-[0.65rem] text-slate-500 dark:text-slate-400 leading-relaxed text-center px-2 pt-1">月費會員每月自動續訂，可隨時於 Google Play / App Store 帳號設定取消；點數與永久會員為一次性購買。</div>
            </div>
        </div>
    </div>
      
    <div id="authModal"'''


def load():
    shell = INDEX.read_text(encoding="utf-8")
    m = B64_RE.search(shell)
    if not m:
        raise RuntimeError("找不到 data-bundle-b64，請確認 www/index.html 是 ASCII 外殼版本")
    page = base64.b64decode(m.group(2)).decode("utf-8")
    return shell, m, page


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ios-key", help="RevenueCat iOS Public SDK key（appl_ 開頭）")
    ap.add_argument("--add-notice", action="store_true", help="在購買彈窗加入自動續訂提示")
    ap.add_argument("--check", action="store_true", help="只檢查，不寫入")
    args = ap.parse_args()

    shell, m, page = load()
    print(f"原頁面長度：{len(page)} 字元")
    print(f"iOS key 狀態：{'仍是佔位符' if IOS_PLACEHOLDER in page else '已設定'}")
    print(f"自動續訂提示：{'已存在' if '月費會員每月自動續訂' in page else '尚未加入'}")
    print(f"繁簡切換鈕：{'存在' if 'headerLangSwitch' in page else '缺失（異常）'}")

    if args.check or not (args.ios_key or args.add_notice):
        return

    if args.ios_key:
        key = args.ios_key.strip()
        if not key.startswith("appl_"):
            raise SystemExit("錯誤：iOS Public SDK key 應以 appl_ 開頭（不是 goog_，也不是 Secret key）")
        if IOS_PLACEHOLDER not in page:
            raise SystemExit("錯誤：找不到 iOS key 佔位符，可能已替換過；請先確認內頁內容")
        page = page.replace(IOS_PLACEHOLDER, f'apiKey: "{key}"', 1)
        print(f"已替換 iOS key：appl_...{key[-6:]}")

    if args.add_notice:
        if "月費會員每月自動續訂" in page:
            print("自動續訂提示已存在，略過")
        elif page.count(NOTICE_OLD) != 1:
            raise SystemExit(f"錯誤：找不到唯一的插入點（符合數 {page.count(NOTICE_OLD)}），未寫入")
        else:
            page = page.replace(NOTICE_OLD, NOTICE_NEW, 1)
            print("已加入自動續訂提示")

    new_b64 = base64.b64encode(page.encode("utf-8")).decode("ascii")
    new_shell = shell[:m.start(2)] + new_b64 + shell[m.end(2):]
    if not new_shell.isascii():
        raise SystemExit("錯誤：外殼含非 ASCII 字元，未寫入")
    INDEX.write_text(new_shell, encoding="utf-8")

    # 回讀驗證
    _, _, verify = load()
    assert verify == page, "回讀驗證失敗"
    print(f"寫入完成：{INDEX}（新 base64 長度 {len(new_b64)}）")
    print("下一步：npx cap copy android（與 npx cap sync ios），再重新 build / commit")


if __name__ == "__main__":
    main()
