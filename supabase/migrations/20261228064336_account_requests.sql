-- Yêu cầu cấp tài khoản gửi từ form công khai, chờ quản trị viên duyệt qua Telegram.
-- Chỉ Edge Function account-requests (khoá secret) đọc/ghi được: không có policy và không cấp quyền cho ai khác.
create table public.account_requests (
    id         uuid primary key default gen_random_uuid(),
    full_name  text not null check (length(full_name) between 1 and 100),
    school     text not null check (length(school) between 1 and 150),
    email      text not null check (email = lower(email) and length(email) <= 254),
    phone      text not null default '' check (length(phone) <= 30),
    message    text not null default '' check (length(message) <= 500),
    status     text not null default 'pending' check (status in ('pending', 'processing', 'approved', 'rejected')),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);
comment on table public.account_requests is 'Yêu cầu cấp tài khoản, duyệt qua Telegram';

-- Mỗi email chỉ có một yêu cầu đang chờ
create unique index account_requests_open_email_idx on public.account_requests (email)
    where status in ('pending', 'processing');
create index account_requests_created_idx on public.account_requests (created_at);

alter table public.account_requests enable row level security;
revoke all on public.account_requests from public, anon, authenticated;
grant select, insert, update, delete on public.account_requests to service_role;
