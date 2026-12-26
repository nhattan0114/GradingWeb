-- Cơ sở dữ liệu chấm thi trắc nghiệm.
-- Mỗi giáo viên (auth.users) chỉ đọc/ghi được dữ liệu của chính mình (RLS theo owner_id).
-- KHÔNG lưu ảnh bài làm: chỉ lưu số liệu.

-- ---------------------------------------------------------------------------
-- 1. Cấu hình đề thi + đáp án hiện hành của từng giáo viên, theo khối
-- ---------------------------------------------------------------------------
create table public.exam_configs (
    owner_id    uuid not null default auth.uid() references auth.users (id) on delete cascade,
    grade_level text not null check (grade_level in ('Khối 10', 'Khối 11', 'Khối 12')),
    config      jsonb not null,
    updated_at  timestamptz not null default now(),
    primary key (owner_id, grade_level)
);
comment on table public.exam_configs is 'Cấu hình đề và đáp án đang dùng, mỗi giáo viên một bộ cho mỗi khối';

-- ---------------------------------------------------------------------------
-- 2. Đợt chấm: cùng giáo viên + khối + môn + kỳ thi + năm học + nhãn + ngày chấm
-- ---------------------------------------------------------------------------
create table public.grading_batches (
    id              uuid primary key default gen_random_uuid(),
    owner_id        uuid not null default auth.uid() references auth.users (id) on delete cascade,
    grade_level     text not null,
    subject_name    text not null default '',
    exam_name       text not null default '',
    academic_year   text not null default '',
    school_name     text not null default '',
    label           text not null default '' check (length(label) <= 120),
    graded_on       date not null default (now() at time zone 'Asia/Ho_Chi_Minh')::date,
    config_snapshot jsonb not null,
    created_at      timestamptz not null default now(),
    unique (owner_id, grade_level, subject_name, exam_name, academic_year, label, graded_on),
    unique (id, owner_id)
);
comment on table public.grading_batches is 'Đợt chấm. config_snapshot là thang điểm và đáp án tại lần chấm gần nhất của đợt';
create index grading_batches_owner_date_idx on public.grading_batches (owner_id, graded_on desc);

-- ---------------------------------------------------------------------------
-- 3. Bài làm: mỗi phiếu một dòng
-- ---------------------------------------------------------------------------
create table public.graded_sheets (
    id                 uuid primary key,
    owner_id           uuid not null default auth.uid() references auth.users (id) on delete cascade,
    batch_id           uuid not null,
    grade_level        text not null,
    file_name          text not null default '',
    student_sbd        text not null default '',
    detected_sbd       text not null default '',
    exam_code          text not null default '',
    detected_exam_code text not null default '',
    score_part1        numeric(6, 2) not null default 0,
    score_part2        numeric(6, 2) not null default 0,
    score_part3        numeric(6, 2) not null default 0,
    total_score        numeric(6, 2) not null default 0,
    max_possible_score numeric(6, 2) not null default 0,
    status             text not null check (status in ('da_cham', 'sai_ma_de', 'loi_anh')),
    correct_count      int not null default 0,
    wrong_count        int not null default 0,
    blank_count        int not null default 0,
    incorrect_summary  jsonb not null default '[]',
    flagged_issues     jsonb not null default '[]',
    raw_answers        jsonb not null default '{}',
    graded_at          timestamptz not null default now(),
    updated_at         timestamptz not null default now(),
    removed_at         timestamptz,
    unique (id, owner_id),
    foreign key (batch_id, owner_id) references public.grading_batches (id, owner_id) on delete cascade
);
comment on column public.graded_sheets.student_sbd is 'SBD hiện tại (giáo viên có thể đã sửa); detected_sbd là SBD máy đọc được';
comment on column public.graded_sheets.wrong_count is 'Số câu không đúng hoàn toàn, gồm cả câu bỏ trống và câu Phần II chỉ đúng một phần';
comment on column public.graded_sheets.removed_at is 'Khác null: đã bỏ khỏi danh sách đang chấm nhưng vẫn tra cứu được ở Lịch sử';
create index graded_sheets_batch_idx on public.graded_sheets (batch_id, owner_id);
create index graded_sheets_owner_date_idx on public.graded_sheets (owner_id, graded_at desc);
create index graded_sheets_owner_sbd_idx on public.graded_sheets (owner_id, student_sbd);

-- ---------------------------------------------------------------------------
-- 4. Chi tiết từng câu: tô gì, đáp án gì, sai trường hợp nào
-- ---------------------------------------------------------------------------
create table public.sheet_answers (
    sheet_id          uuid not null,
    owner_id          uuid not null default auth.uid() references auth.users (id) on delete cascade,
    part              smallint not null check (part between 1 and 3),
    question_num      smallint not null check (question_num > 0),
    student_answer    jsonb,
    correct_answer    jsonb,
    is_correct        boolean not null,
    score             numeric(6, 3) not null default 0,
    max_score         numeric(6, 3) not null default 0,
    error_type        text check (error_type in
                        ('sai_dap_an', 'sai_mot_phan', 'bo_trong', 'to_dup', 'khong_hop_le', 'thieu_dap_an')),
    error_description text,
    flag              text,
    primary key (sheet_id, part, question_num),
    foreign key (sheet_id, owner_id) references public.graded_sheets (id, owner_id) on delete cascade,
    check (is_correct = (error_type is null))
);
create index sheet_answers_sheet_owner_idx on public.sheet_answers (sheet_id, owner_id);
create index sheet_answers_owner_idx on public.sheet_answers (owner_id);

-- ---------------------------------------------------------------------------
-- 5. Bảo mật: RLS, chỉ tài khoản đã đăng nhập, chỉ dữ liệu của mình
-- ---------------------------------------------------------------------------
alter table public.exam_configs enable row level security;
alter table public.grading_batches enable row level security;
alter table public.graded_sheets enable row level security;
alter table public.sheet_answers enable row level security;

create policy own_rows on public.exam_configs for all to authenticated
    using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));
create policy own_rows on public.grading_batches for all to authenticated
    using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));
create policy own_rows on public.graded_sheets for all to authenticated
    using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));
create policy own_rows on public.sheet_answers for all to authenticated
    using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));

revoke all on public.exam_configs, public.grading_batches, public.graded_sheets, public.sheet_answers from anon;
grant select, insert, update, delete
    on public.exam_configs, public.grading_batches, public.graded_sheets, public.sheet_answers to authenticated;

-- ---------------------------------------------------------------------------
-- 6. Lưu một bài (chấm mới hoặc chấm lại) trong MỘT giao dịch: đợt chấm + bài + từng câu
-- ---------------------------------------------------------------------------
create function public.save_graded_sheet(p_sheet jsonb, p_answers jsonb, p_batch jsonb default null)
returns uuid
language plpgsql
security invoker
set search_path = ''
as $$
declare
    v_batch uuid;
    v_id    uuid := (p_sheet ->> 'id')::uuid;
begin
    if p_batch is not null then
        insert into public.grading_batches as b
            (grade_level, subject_name, exam_name, academic_year, school_name, label, config_snapshot)
        values (
            p_batch ->> 'grade_level',
            coalesce(p_batch ->> 'subject_name', ''),
            coalesce(p_batch ->> 'exam_name', ''),
            coalesce(p_batch ->> 'academic_year', ''),
            coalesce(p_batch ->> 'school_name', ''),
            coalesce(p_batch ->> 'label', ''),
            p_batch -> 'config_snapshot')
        on conflict (owner_id, grade_level, subject_name, exam_name, academic_year, label, graded_on)
            do update set config_snapshot = excluded.config_snapshot, school_name = excluded.school_name
        returning b.id into v_batch;
    else
        select s.batch_id into v_batch from public.graded_sheets s where s.id = v_id;
        if v_batch is null then
            raise exception 'Không tìm thấy bài thi' using errcode = 'P0002';
        end if;
    end if;

    insert into public.graded_sheets as s
        (id, batch_id, grade_level, file_name, student_sbd, detected_sbd, exam_code, detected_exam_code,
         score_part1, score_part2, score_part3, total_score, max_possible_score, status,
         correct_count, wrong_count, blank_count, incorrect_summary, flagged_issues, raw_answers)
    select v_id, v_batch, r.grade_level, r.file_name, r.student_sbd, r.detected_sbd, r.exam_code, r.detected_exam_code,
           r.score_part1, r.score_part2, r.score_part3, r.total_score, r.max_possible_score, r.status,
           r.correct_count, r.wrong_count, r.blank_count, r.incorrect_summary, r.flagged_issues, r.raw_answers
    from jsonb_populate_record(null::public.graded_sheets, p_sheet) r
    on conflict (id) do update set
        grade_level = excluded.grade_level,
        student_sbd = excluded.student_sbd,
        exam_code = excluded.exam_code,
        score_part1 = excluded.score_part1,
        score_part2 = excluded.score_part2,
        score_part3 = excluded.score_part3,
        total_score = excluded.total_score,
        max_possible_score = excluded.max_possible_score,
        status = excluded.status,
        correct_count = excluded.correct_count,
        wrong_count = excluded.wrong_count,
        blank_count = excluded.blank_count,
        incorrect_summary = excluded.incorrect_summary,
        flagged_issues = excluded.flagged_issues,
        raw_answers = excluded.raw_answers,
        updated_at = now();

    delete from public.sheet_answers a where a.sheet_id = v_id;
    insert into public.sheet_answers
        (sheet_id, part, question_num, student_answer, correct_answer, is_correct,
         score, max_score, error_type, error_description, flag)
    select v_id, a.part, a.question_num, a.student_answer, a.correct_answer, a.is_correct,
           a.score, a.max_score, a.error_type, a.error_description, a.flag
    from jsonb_populate_recordset(null::public.sheet_answers, p_answers) a;

    return v_batch;
end;
$$;

revoke all on function public.save_graded_sheet(jsonb, jsonb, jsonb) from public, anon;
grant execute on function public.save_graded_sheet(jsonb, jsonb, jsonb) to authenticated;

-- Đổi tên mã đề: cập nhật đáp án và các bài đang chấm cùng lúc
create function public.rename_exam_code(p_grade text, p_old text, p_new text, p_config jsonb)
returns int
language plpgsql
security invoker
set search_path = ''
as $$
declare
    v_count int;
begin
    insert into public.exam_configs (grade_level, config) values (p_grade, p_config)
    on conflict (owner_id, grade_level) do update set config = excluded.config, updated_at = now();

    update public.graded_sheets set exam_code = p_new, updated_at = now()
    where grade_level = p_grade and exam_code = p_old and removed_at is null;
    get diagnostics v_count = row_count;
    return v_count;
end;
$$;

revoke all on function public.rename_exam_code(text, text, text, jsonb) from public, anon;
grant execute on function public.rename_exam_code(text, text, text, jsonb) to authenticated;

-- ---------------------------------------------------------------------------
-- 7. View tra cứu nhanh trong Supabase (Table Editor / SQL): mọi câu sai kèm SBD và đợt chấm
-- ---------------------------------------------------------------------------
create view public.v_cau_sai with (security_invoker = true) as
select s.student_sbd, b.grade_level, b.subject_name, b.exam_name, b.label, b.graded_on,
       s.exam_code, s.total_score, a.part, a.question_num, a.student_answer, a.correct_answer,
       a.score, a.max_score, a.error_type, a.error_description, s.file_name, s.id as sheet_id
from public.sheet_answers a
join public.graded_sheets s on s.id = a.sheet_id
join public.grading_batches b on b.id = s.batch_id
where not a.is_correct;

revoke all on public.v_cau_sai from anon;
grant select on public.v_cau_sai to authenticated;
