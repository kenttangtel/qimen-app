/* 奇門大師 — 頁面載入器
 * index.html 只含 ASCII，真正的頁面 HTML 以 base64（UTF-8）放在 <script data-bundle-b64> 的屬性裡。
 * 這裡解碼後整份寫入文件；內嵌的 <script> 經 innerHTML 插入不會自動執行，
 * 因此再依序「換裝」成新建的 <script> 節點讓瀏覽器正常執行（等同原始 index.html 的載入順序）。
 * 這個檔案本身不需指定 charset：所有中文字串都走 base64 → TextDecoder('utf-8')。
 */
(function () {
    var me = document.currentScript;
    if (!me) {
        var all = document.getElementsByTagName('script');
        me = all[all.length - 1];
    }
    var b64 = me && me.getAttribute('data-bundle-b64');
    if (!b64) return;

    var bin;
    try {
        bin = atob(b64);
    } catch (e) {
        document.body.innerHTML = '<p style="padding:24px;font-family:sans-serif">載入失敗，請重新整理頁面。</p>';
        return;
    }
    var bytes = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    var html = new TextDecoder('utf-8').decode(bytes);

    document.open();
    document.write(html);
    document.close();

    // 讓插入的 script 節點真正執行（依文檔順序）
    var scripts = document.querySelectorAll('script');
    for (var s = 0; s < scripts.length; s++) {
        var old = scripts[s];
        if (old.src || old.__qimenRan || old.getAttribute('data-bundle-b64')) continue;
        old.__qimenRan = true;
        var fresh = document.createElement('script');
        fresh.text = old.textContent;
        old.parentNode.replaceChild(fresh, old);
    }
})();
