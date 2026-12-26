// Trang Lịch sử (bản web): tra cứu bài đã chấm và xem sai câu nào, sai trường hợp gì.
// Mọi nội dung đưa vào trang bằng textContent nên không cần thoát HTML.
const $ = (id) => document.getElementById(id);
const PARTS = { 1: "I", 2: "II", 3: "III" };
const ERRORS = {
    sai_dap_an: "Sai đáp án",
    sai_mot_phan: "Sai một phần",
    bo_trong: "Bỏ trống",
    to_dup: "Tô đúp",
    khong_hop_le: "Tô không hợp lệ",
    thieu_dap_an: "Thiếu đáp án",
};
const STATUS = { da_cham: "Đã chấm", sai_ma_de: "Sai mã đề", loi_anh: "Lỗi ảnh" };

let offset = 0;
let openSheet = null;
let requestNo = 0;

async function api(url, options) {
    const res = await fetch(url, options);
    if (res.status === 401) {
        window.location.replace("/cloud-login.html");
        throw new Error("Phiên đăng nhập đã hết hạn");
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Máy chủ báo lỗi ${res.status}`);
    return data;
}

function row(cells) {
    const tr = document.createElement("tr");
    cells.forEach(({ text, num, node }) => {
        const td = document.createElement("td");
        if (num) td.className = "num";
        if (node) td.append(node);
        else td.textContent = text ?? "";
        tr.append(td);
    });
    return tr;
}

const formatDate = (iso) => iso.split("-").reverse().join("/");

function batchName(b) {
    return [b.subject_name, b.exam_name, b.label].filter(Boolean).join(" - ") || b.grade_level;
}

async function loadBatches() {
    const batches = await api("/api/history/batches");
    const select = $("batch");
    select.length = 1;
    batches.forEach((b) => {
        select.add(new Option(`${formatDate(b.graded_on)} - ${batchName(b)} (${b.sheet_count} bài)`, b.id));
    });
}

async function loadSheets() {
    const current = ++requestNo;
    const params = new URLSearchParams({ offset });
    const filters = { sbd: "sbd", batch_id: "batch", exam_code: "code", date_from: "from", date_to: "to" };
    for (const [name, id] of Object.entries(filters)) {
        const value = $(id).value.trim();
        if (value) params.set(name, value);
    }
    $("delete-batch").hidden = !$("batch").value;
    const data = await api(`/api/history/sheets?${params}`);
    if (current !== requestNo) return; // đã có lượt tìm mới hơn

    $("rows").replaceChildren(...data.items.map((s) => {
        const view = document.createElement("button");
        view.type = "button";
        view.textContent = "Xem chi tiết";
        view.onclick = () => run(() => showDetail(s.id));
        const graded = s.status === "da_cham";
        return row([
            { text: s.student_sbd || "Không đọc được" },
            { text: batchName(s.batch) },
            { text: formatDate(s.batch.graded_on) },
            { text: s.exam_code },
            { text: graded ? `${s.total_score.toFixed(2)}/${s.max_possible_score.toFixed(2)}` : "Chưa có", num: true },
            { text: graded ? s.correct_count : "", num: true },
            { text: graded ? s.wrong_count : "", num: true },
            { text: STATUS[s.status] + (s.removed_at ? " (đã bỏ khỏi danh sách)" : "") },
            { node: view },
        ]);
    }));
    const last = offset + data.items.length;
    $("summary").textContent = data.total
        ? `Bài ${offset + 1} đến ${last} trong ${data.total} bài`
        : "Không có bài nào khớp điều kiện tìm.";
    $("prev").disabled = offset === 0;
    $("next").disabled = last >= data.total;
    $("next").onclick = () => { offset += data.page_size; run(loadSheets); };
    $("prev").onclick = () => { offset = Math.max(0, offset - data.page_size); run(loadSheets); };
}

function formatAnswer(part, value) {
    if (part !== 2) return value || "Trống";
    const show = (v) => (v === true ? "Đ" : v === false ? "S" : "trống");
    return ["a", "b", "c", "d"].map((k) => `${k}: ${show((value || {})[k])}`).join(", ");
}

async function showDetail(id) {
    const s = await api(`/api/results/${id}`);
    openSheet = s;
    $("detail-title").textContent = `SBD ${s.student_sbd || "không đọc được"}`;
    const info = [
        ["Đợt chấm", `${batchName(s.batch)} (${s.grade_level}, năm học ${s.batch.academic_year})`],
        ["Chấm lúc", new Date(s.graded_at).toLocaleString("vi-VN")],
        ["Mã đề", s.exam_code + (s.detected_exam_code !== s.exam_code ? ` (máy đọc: ${s.detected_exam_code})` : "")],
        ["Điểm", `${s.total_score.toFixed(2)}/${s.max_possible_score.toFixed(2)} (Phần I ${s.score_part1.toFixed(2)}, Phần II ${s.score_part2.toFixed(2)}, Phần III ${s.score_part3.toFixed(2)})`],
        ["Số câu", `${s.correct_count} đúng, ${s.wrong_count} sai (trong đó ${s.blank_count} bỏ trống)`],
        ["Tên file ảnh", s.file_name],
    ];
    if (s.detected_sbd !== s.student_sbd) info.splice(1, 0, ["SBD máy đọc", s.detected_sbd]);
    if (s.flagged_issues.length) info.push(["Cảnh báo", s.flagged_issues.join("; ")]);
    $("detail-info").replaceChildren(...info.flatMap(([term, text]) => {
        const dt = document.createElement("dt");
        const dd = document.createElement("dd");
        dt.textContent = term;
        dd.textContent = text;
        return [dt, dd];
    }));
    $("detail-rows").replaceChildren(...s.detailed_results.map((q) => row([
        { text: PARTS[q.part] },
        { text: q.question_num },
        { text: formatAnswer(q.part, q.student_answer) },
        { text: formatAnswer(q.part, q.correct_answer) },
        { text: `${q.score.toFixed(2)}/${q.max_score.toFixed(2)}`, num: true },
        { text: q.is_correct ? "Đúng" : `${ERRORS[q.error_type]}. ${q.error_description}` },
    ])));
    $("restore").hidden = !s.removed_at;
    if (!$("detail").open) $("detail").showModal();
}

// Chạy một thao tác và báo lỗi ở dòng trạng thái
async function run(action) {
    try {
        await action();
    } catch (err) {
        $("summary").textContent = `Lỗi: ${err.message}`;
    }
}

async function refresh() {
    $("detail").close();
    await loadBatches();
    offset = 0;
    await loadSheets();
}

$("filters").addEventListener("submit", (e) => {
    e.preventDefault();
    offset = 0;
    run(loadSheets);
});
$("filters").addEventListener("reset", () => setTimeout(() => { offset = 0; run(loadSheets); }));
$("batch").onchange = () => { offset = 0; run(loadSheets); };
$("close-detail").onclick = () => $("detail").close();
$("restore").onclick = () => run(async () => {
    await api(`/api/history/sheets/${openSheet.id}/restore`, { method: "POST" });
    await refresh();
});
$("delete-sheet").onclick = () => run(async () => {
    if (!confirm("Xoá hẳn bài này khỏi cơ sở dữ liệu? Không thể khôi phục.")) return;
    await api(`/api/history/sheets/${openSheet.id}`, { method: "DELETE" });
    await refresh();
});
$("delete-batch").onclick = () => run(async () => {
    const name = $("batch").selectedOptions[0].text;
    if (!confirm(`Xoá hẳn đợt chấm "${name}" cùng mọi bài trong đợt? Không thể khôi phục.`)) return;
    await api(`/api/history/batches/${$("batch").value}`, { method: "DELETE" });
    await refresh();
});

run(async () => { await loadBatches(); await loadSheets(); });
