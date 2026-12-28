// Kiểm thử Edge Function account-requests với Supabase/Telegram/Turnstile giả lập, không cần mạng.
// Chạy: node --test tests/test_account_requests.mjs   (Node 22.18 trở lên)
import assert from "node:assert/strict";
import { test } from "node:test";
import { createHandler } from "../supabase/functions/account-requests/handler.ts";

const ADMIN = "111";
const FORM = { full_name: "Nguyễn  Văn A", school: "THPT B", email: "A@Example.test", phone: "", message: "Xin chào\nadmin", captcha: "dung" };
console.error = () => {};

function setup(over = {}, config = {}) {
  const state = { rows: [], calls: [], inviteCode: "", telegramOk: true, recent: 0, ...over };
  const reply = (status, body) => new Response(JSON.stringify(body), { status });
  const fetcher = async (url, init) => {
    const u = new URL(url), body = init.body ? JSON.parse(init.body) : undefined;
    state.calls.push({ url, method: init.method, headers: init.headers, body });
    if (u.host === "challenges.cloudflare.com") return reply(200, { success: body.response === "dung" });
    if (u.host === "api.telegram.org") return reply(state.telegramOk ? 200 : 500, { ok: state.telegramOk });
    if (u.pathname === "/auth/v1/invite") return state.inviteCode ? reply(422, { error_code: state.inviteCode }) : reply(200, { id: "u" });
    if (u.pathname === "/auth/v1/recover") return reply(200, {});
    const id = u.searchParams.get("id")?.slice(3);
    if (init.method === "GET") return reply(200, Array(state.recent).fill({ id: "x" }));
    if (init.method === "POST") {
      if (state.rows.some((r) => r.email === body.email && r.status === "pending")) return reply(409, { code: "23505" });
      const row = { ...body, id: crypto.randomUUID(), status: "pending" };
      state.rows.push(row);
      return reply(201, [row]);
    }
    if (init.method === "DELETE") { state.rows = state.rows.filter((r) => r.id !== id); return reply(200, []); }
    const row = state.rows.find((r) => r.id === id && (!u.searchParams.has("or") || r.status === "pending"));
    if (row) Object.assign(row, body);
    return reply(200, row ? [{ ...row }] : []);
  };
  const handler = createHandler({ supabaseUrl: "https://db.test", secretKey: "sb_secret_x", botToken: "T", adminId: ADMIN, turnstileSecret: "s", ...config }, fetcher);
  const post = (path, body, headers = {}) => handler(new Request(`https://db.test/functions/v1/account-requests/${path}`, { method: "POST", headers, body: JSON.stringify(body) }));
  const to = (part) => state.calls.filter((c) => c.url.includes(part));
  const secret = async () => {
    await handler(new Request("https://db.test/functions/v1/account-requests/setup"));
    return to("setWebhook").at(-1).body.secret_token;
  };
  const press = async (data, from = ADMIN) => post("telegram",
    { callback_query: { id: "q", from: { id: Number(from) }, data, message: { message_id: 5, chat: { id: 111 } } } },
    { "x-telegram-bot-api-secret-token": await secret() });
  return { state, post, press, to, secret };
}

test("yêu cầu hợp lệ được lưu và báo quản trị viên", async () => {
  const t = setup();
  assert.equal((await t.post("request", FORM)).status, 200);
  assert.equal(t.state.rows[0].email, "a@example.test");
  assert.equal(t.state.rows[0].message, "Xin chào admin");
  const msg = t.to("sendMessage")[0].body;
  assert.equal(msg.chat_id, ADMIN);
  assert.match(msg.text, /Nguyễn Văn A/);
  assert.equal(msg.reply_markup.inline_keyboard[0][0].callback_data, `ok:${t.state.rows[0].id}`);
  // gửi trùng: trả lời như cũ nhưng không nhắn lần hai
  assert.equal((await t.post("request", FORM)).status, 200);
  assert.equal(t.to("sendMessage").length, 1);
});

test("chặn CAPTCHA sai, dữ liệu sai, quá nhiều yêu cầu, thiếu cấu hình", async () => {
  const t = setup();
  assert.equal((await (await t.post("request", { ...FORM, captcha: "sai" })).json()).code, "captcha_failed");
  assert.equal((await t.post("request", { ...FORM, email: "khong-phai-email" })).status, 400);
  assert.equal((await t.post("request", { ...FORM, message: "x".repeat(501) })).status, 400);
  assert.equal(t.state.rows.length, 0);
  assert.equal((await setup({ recent: 20 }).post("request", FORM)).status, 429);
  assert.equal((await setup({}, { turnstileSecret: "" }).post("request", FORM)).status, 503);
});

test("Telegram lỗi thì không giữ yêu cầu, để gửi lại được", async () => {
  const t = setup({ telegramOk: false });
  assert.equal((await t.post("request", FORM)).status, 503);
  assert.equal(t.state.rows.length, 0);
});

test("bấm Duyệt gửi lời mời đúng một lần, khoá chỉ nằm ở header apikey", async () => {
  const t = setup();
  await t.post("request", FORM);
  const id = t.state.rows[0].id;
  await t.press(`ok:${id}`);
  await t.press(`ok:${id}`);
  const invites = t.to("/auth/v1/invite");
  assert.equal(invites.length, 1);
  assert.equal(invites[0].body.email, "a@example.test");
  assert.equal(invites[0].headers.apikey, "sb_secret_x");
  assert.equal(invites[0].headers.Authorization, undefined);
  assert.equal(t.state.rows[0].status, "approved");
  assert.match(t.to("editMessageText")[0].body.text, /Đã tạo tài khoản/);
});

test("bấm Từ chối không tạo tài khoản, không gửi email", async () => {
  const t = setup();
  await t.post("request", FORM);
  await t.press(`no:${t.state.rows[0].id}`);
  assert.equal(t.state.rows[0].status, "rejected");
  assert.equal(t.to("/auth/v1/").length, 0);
});

test("gửi email lỗi thì báo và cho duyệt lại; email đã có tài khoản thì kết thúc", async () => {
  const t = setup({ inviteCode: "over_email_send_rate_limit" });
  await t.post("request", FORM);
  const row = t.state.rows[0];
  await t.press(`ok:${row.id}`);
  assert.equal(row.status, "pending");
  assert.match(t.to("sendMessage").at(-1).body.text, /over_email_send_rate_limit/);
  assert.equal(t.to("editMessageText").length, 0);
  t.state.inviteCode = "email_exists";
  await t.press(`ok:${row.id}`);
  assert.equal(row.status, "approved");
});

test("người khác không duyệt được", async () => {
  const t = setup();
  await t.post("request", FORM);
  const id = t.state.rows[0].id;
  await t.press(`ok:${id}`, "222");
  const forged = await t.post("telegram", { callback_query: { id: "q", from: { id: 111 }, data: `ok:${id}` } });
  assert.equal(forged.status, 401);
  assert.equal(t.state.rows[0].status, "pending");
  assert.equal(t.to("/auth/v1/invite").length, 0);
});

test("chưa có TELEGRAM_ADMIN_ID: bot trả lời ID, không ai duyệt được", async () => {
  const t = setup({}, { adminId: "" });
  const headers = { "x-telegram-bot-api-secret-token": await t.secret() };
  await t.post("telegram", { message: { from: { id: 333 } } }, headers);
  assert.match(t.to("sendMessage")[0].body.text, /333/);
  await t.press(`ok:${crypto.randomUUID()}`, "333");
  assert.equal(t.to("/rest/v1/").length, 0);
});

test("quên mật khẩu cần CAPTCHA", async () => {
  const t = setup();
  assert.equal((await t.post("forgot", { email: "a@example.test", captcha: "sai" })).status, 400);
  assert.equal(t.to("recover").length, 0);
  assert.equal((await t.post("forgot", { email: "a@example.test", captcha: "dung" })).status, 200);
  assert.equal(t.to("recover").length, 1);
});
