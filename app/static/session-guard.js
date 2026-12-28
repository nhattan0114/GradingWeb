// Bản web: đóng hết các tab của trang là phải đăng nhập lại. Mở thêm tab khi còn tab khác thì vẫn dùng tiếp.
// Bản chạy trên máy không có cookie gw_web nên tệp này không làm gì.
(async () => {
    if (!/(^|; )gw_web=1/.test(document.cookie) || !navigator.locks) return;
    const NAME = "gw-open", root = document.documentElement;
    // Tab nào đang mở cũng giữ khoá này; đóng tab thì trình duyệt tự nhả
    const hold = () => { navigator.locks.request(NAME, { mode: "shared" }, () => new Promise(() => {})); };

    if (sessionStorage.getItem("gw_tab")) return hold(); // tab vừa đăng nhập, tải lại hoặc chuyển trang

    root.style.visibility = "hidden";
    const { held } = await navigator.locks.query();
    if (held.some((lock) => lock.name === NAME)) {
        sessionStorage.setItem("gw_tab", "1");
        hold();
        root.style.visibility = "";
        return;
    }
    try { await fetch("/api/auth/logout", { method: "POST" }); } catch (err) { /* mất mạng: vẫn về trang đăng nhập */ }
    window.location.replace("/cloud-login.html");
})();
