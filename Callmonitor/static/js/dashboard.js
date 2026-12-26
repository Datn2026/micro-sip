
const API = {
    health: "/api/health",
    active: "/api/calls/active",
    history: "/api/calls/history",
    liveQos: "/api/qos/live",
    reports: "/api/qos/reports",
    samples: "/api/qos/samples"
};

const $ = (id) => document.getElementById(id);

function escapeHTML(value) {
    return String(value ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#039;");
}

function formatDate(value) {
    if (!value) return "—";

    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "—";

    return date.toLocaleString("vi-VN", {
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit"
    });
}

function formatDuration(seconds) {
    if (seconds === null || seconds === undefined || !Number.isFinite(Number(seconds))) {
        return "—";
    }

    const total = Math.max(0, Math.floor(Number(seconds)));
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const secs = total % 60;

    if (hours > 0) {
        return `${hours}h ${minutes}m ${secs}s`;
    }

    return `${minutes}m ${secs}s`;
}

function formatNumber(value, digits = 2) {
    const number = Number(value);
    return Number.isFinite(number) ? number.toFixed(digits) : "—";
}

function resultBadge(result) {
    const value = String(result || "UNKNOWN").toUpperCase();

    if (value === "ANSWERED") {
        return '<span class="badge badge-success">ANSWERED</span>';
    }

    if (value === "BUSY") {
        return '<span class="badge badge-warning">BUSY</span>';
    }

    if (value === "NOANSWER" || value === "NO_ANSWER") {
        return '<span class="badge badge-danger">NO ANSWER</span>';
    }

    return `<span class="badge badge-neutral">${escapeHTML(value)}</span>`;
}

function metricClass(value, warning, critical) {
    const number = Number(value);

    if (!Number.isFinite(number)) return "";
    if (number >= critical) return "metric-bad";
    if (number >= warning) return "metric-warn";

    return "metric-good";
}

async function fetchJSON(url) {
    const response = await fetch(url, { cache: "no-store" });

    if (!response.ok) {
        throw new Error(`HTTP ${response.status} - ${url}`);
    }

    return response.json();
}

// --------------------------------------------------
// NAVIGATION
// --------------------------------------------------

function showPage(pageId) {
    document.querySelectorAll(".page-section").forEach(section => {
        section.classList.toggle("active", section.id === pageId);
    });

    document.querySelectorAll(".nav-link").forEach(button => {
        button.classList.toggle("active", button.dataset.target === pageId);
    });

    const titles = {
        overview: ["Tổng quan hệ thống", "OVERVIEW"],
        live: ["Giám sát cuộc gọi trực tiếp", "LIVE MONITORING"],
        history: ["Lịch sử cuộc gọi", "CALL HISTORY"],
        reports: ["Báo cáo chất lượng QoS", "QOS REPORTS"]
    };

    const title = titles[pageId] || titles.overview;

    $("page-title").textContent = title[0];
    $("breadcrumb-page").textContent = title[1];
}

document.querySelectorAll("[data-target]").forEach(button => {
    button.addEventListener("click", () => {
        showPage(button.dataset.target);
    });
});

// --------------------------------------------------
// SYSTEM HEALTH
// --------------------------------------------------

async function updateHealth() {
    try {
        const data = await fetchJSON(API.health);
        const online = data.status === "ok";

        $("sidebar-status").textContent = online ? "System Online" : "System Error";
        $("sidebar-status-dot").classList.toggle("offline", !online);

    } catch (error) {
        $("sidebar-status").textContent = "API Offline";
        $("sidebar-status-dot").classList.add("offline");
        console.error("Health error:", error);
    }
}

// --------------------------------------------------
// ACTIVE CALLS
// --------------------------------------------------

async function updateActiveCalls() {
    try {
        const data = await fetchJSON(API.active);
        const calls = Array.isArray(data.calls) ? data.calls : [];

        $("active-calls").textContent = calls.length;
        $("live-active-count").textContent = calls.length;

        if (calls.length === 0) {
            const empty = '<tr><td colspan="5" class="empty">Không có cuộc gọi đang diễn ra.</td></tr>';
            $("overview-active-body").innerHTML = empty;
            $("live-calls-body").innerHTML = empty;
            return;
        }

        const rows = calls.map(call => {
            const channels = Object.values(call.channels || {});
            const channelNames = channels
                .map(item => item.channel)
                .filter(Boolean)
                .join("<br>");

            return `
                <tr>
                    <td>${escapeHTML(call.call_id)}</td>
                    <td>${escapeHTML(call.caller || "Không xác định")}</td>
                    <td>${escapeHTML(call.callee || "Không xác định")}</td>
                    <td><span class="badge badge-success">${escapeHTML(call.status || "ACTIVE")}</span></td>
                    <td>${escapeHTML(call.bridge_id || "—")}</td>
                </tr>
            `;
        }).join("");

        $("overview-active-body").innerHTML = rows;

        $("live-calls-body").innerHTML = calls.map(call => {
            const channels = Object.values(call.channels || {});
            const channelNames = channels
                .map(item => escapeHTML(item.channel || ""))
                .filter(Boolean)
                .join("<br>");

            return `
                <tr>
                    <td>${escapeHTML(call.call_id)}</td>
                    <td>${escapeHTML(call.caller || "Không xác định")}</td>
                    <td>${escapeHTML(call.callee || "Không xác định")}</td>
                    <td><span class="badge badge-success">${escapeHTML(call.status || "ACTIVE")}</span></td>
                    <td>${channelNames || "—"}</td>
                </tr>
            `;
        }).join("");

    } catch (error) {
        console.error("Active calls error:", error);
    }
}

// --------------------------------------------------
// CALL HISTORY
// --------------------------------------------------

async function updateHistory() {
    try {
        const extension = $("filter-extension").value.trim();
        const result = $("filter-result").value;

        const params = new URLSearchParams({ limit: "500" });

        if (extension) params.set("extension", extension);
        if (result) params.set("result", result);

        const data = await fetchJSON(`${API.history}?${params}`);
        const calls = Array.isArray(data.calls) ? data.calls : [];

        $("total-calls").textContent = data.total ?? calls.length;
        $("answered-calls").textContent = calls.filter(
            call => String(call.result).toUpperCase() === "ANSWERED"
        ).length;

        $("history-count").textContent =
            `Hiển thị ${calls.length} / ${data.total ?? calls.length} cuộc gọi`;

        if (calls.length === 0) {
            const empty = '<tr><td colspan="7" class="empty">Không tìm thấy cuộc gọi phù hợp.</td></tr>';
            $("history-body").innerHTML = empty;
            $("overview-history-body").innerHTML =
                '<tr><td colspan="5" class="empty">Chưa có dữ liệu cuộc gọi.</td></tr>';
            return;
        }

        $("history-body").innerHTML = calls.map(call => `
            <tr>
                <td>${escapeHTML(formatDate(call.start_time))}</td>
                <td>${escapeHTML(call.caller || "Không xác định")}</td>
                <td>${escapeHTML(call.callee || "Không xác định")}</td>
                <td>${escapeHTML(formatDuration(call.duration_sec))}</td>
                <td>${escapeHTML(formatDuration(call.setup_time_sec))}</td>
                <td>${resultBadge(call.result)}</td>
                <td>${escapeHTML(call.call_id)}</td>
            </tr>
        `).join("");

        $("overview-history-body").innerHTML = calls.slice(0, 5).map(call => `
            <tr>
                <td>${escapeHTML(formatDate(call.start_time))}</td>
                <td>${escapeHTML(call.caller || "Không xác định")}</td>
                <td>${escapeHTML(call.callee || "Không xác định")}</td>
                <td>${escapeHTML(formatDuration(call.duration_sec))}</td>
                <td>${resultBadge(call.result)}</td>
            </tr>
        `).join("");

    } catch (error) {
        console.error("History error:", error);
        $("history-count").textContent = "Không thể tải lịch sử cuộc gọi.";
    }
}

// --------------------------------------------------
// LIVE QOS
// --------------------------------------------------

async function updateLiveQos() {
    try {
        const data = await fetchJSON(API.liveQos);
        const samples = Array.isArray(data.samples) ? data.samples : [];

        $("live-channel-count").textContent = data.channel_count ?? samples.length;

        if (samples.length === 0) {
            $("live-qos-body").innerHTML =
                '<tr><td colspan="8" class="empty">Chưa có dữ liệu QoS. Hãy thực hiện một cuộc gọi để kiểm tra.</td></tr>';
            return;
        }

        $("live-qos-body").innerHTML = samples.map(sample => `
            <tr>
                <td>${escapeHTML(sample.channel)}</td>
                <td>${escapeHTML(sample.codec || "—")}</td>
                <td class="${metricClass(sample.receive_jitter_ms, 20, 50)}">${formatNumber(sample.receive_jitter_ms, 1)} ms</td>
                <td class="${metricClass(sample.transmit_jitter_ms, 20, 50)}">${formatNumber(sample.transmit_jitter_ms, 1)} ms</td>
                <td>${formatNumber(sample.rtt_ms, 1)} ms</td>
                <td>${formatNumber(sample.receive_loss_pct, 3)}%</td>
                <td>${formatNumber(sample.transmit_loss_pct, 3)}%</td>
                <td>${escapeHTML(sample.uptime || "—")}</td>
            </tr>
        `).join("");

    } catch (error) {
        console.error("Live QoS error:", error);
    }
}

// --------------------------------------------------
// QOS METRIC CARD STYLES
// --------------------------------------------------

(function addQualityCardStyles() {
    if (document.getElementById("quality-card-styles")) return;

    const style = document.createElement("style");
    style.id = "quality-card-styles";
    style.textContent = `
        .metric-box {
            border: 1px solid transparent;
            transition: background 0.2s ease, border-color 0.2s ease;
        }

        .metric-box.metric-quality-good {
            background: rgba(34, 197, 94, 0.09);
            border-color: rgba(34, 197, 94, 0.35);
        }

        .metric-box.metric-quality-acceptable {
            background: rgba(234, 179, 8, 0.09);
            border-color: rgba(234, 179, 8, 0.4);
        }

        .metric-box.metric-quality-poor {
            background: rgba(249, 115, 22, 0.10);
            border-color: rgba(249, 115, 22, 0.45);
        }

        .metric-box.metric-quality-very-poor {
            background: rgba(239, 68, 68, 0.12);
            border-color: rgba(239, 68, 68, 0.5);
        }

        .metric-box.metric-quality-missing {
            background: rgba(148, 163, 184, 0.07);
            border-color: rgba(148, 163, 184, 0.25);
        }

        .metric-quality-label {
            display: inline-block;
            width: fit-content;
            margin-top: 7px;
            padding: 3px 8px;
            border-radius: 5px;
            font-size: 11px;
            font-weight: 700;
        }

        .metric-quality-good .metric-quality-label {
            color: #4ade80;
            background: rgba(34, 197, 94, 0.16);
        }

        .metric-quality-acceptable .metric-quality-label {
            color: #facc15;
            background: rgba(234, 179, 8, 0.16);
        }

        .metric-quality-poor .metric-quality-label {
            color: #fb923c;
            background: rgba(249, 115, 22, 0.17);
        }

        .metric-quality-very-poor .metric-quality-label {
            color: #f87171;
            background: rgba(239, 68, 68, 0.18);
        }

        .metric-quality-missing .metric-quality-label {
            color: #94a3b8;
            background: rgba(148, 163, 184, 0.13);
        }

        .report-title .quality-badge {
            margin-top: 7px;
        }
    `;

    document.head.appendChild(style);
})();

// --------------------------------------------------
// QOS REPORTS
// --------------------------------------------------

let allReports = [];

function getQualityCardClass(quality) {
    if (!quality || quality === QUALITY_LEVELS.INSUFFICIENT_DATA) {
        return "metric-quality-missing";
    }

    if (quality.severity === 0) return "metric-quality-good";
    if (quality.severity === 1) return "metric-quality-acceptable";
    if (quality.severity === 2) return "metric-quality-poor";

    return "metric-quality-very-poor";
}

function metricQualityLabel(quality) {
    const label = quality ? quality.label : "Thiếu dữ liệu";

    return `
        <small class="metric-quality-label">
            ${escapeHTML(label)}
        </small>
    `;
}

function reportMetric(title, metric, unit = "ms", digits = 2, quality = null) {
    const qualityClass = getQualityCardClass(quality);

    if (!metric) {
        return `
            <div class="metric-box ${qualityClass}">
                <span>${title}</span>
                <strong>—</strong>
                ${metricQualityLabel(quality)}
            </div>
        `;
    }

    return `
        <div class="metric-box ${qualityClass}">
            <span>${title}</span>
            <strong>${formatNumber(metric.average, digits)} ${unit}</strong>
            ${metricQualityLabel(quality)}
            <small>Min ${formatNumber(metric.minimum, digits)} · Max ${formatNumber(metric.maximum, digits)}</small>
            <small>P95: ${formatNumber(metric.p95, digits)} ${unit}</small>
        </div>
    `;
}

function reportLoss(title, metric, quality = null) {
    const qualityClass = getQualityCardClass(quality);

    if (!metric) {
        return `
            <div class="metric-box ${qualityClass}">
                <span>${title}</span>
                <strong>—</strong>
                ${metricQualityLabel(quality)}
            </div>
        `;
    }

    return `
        <div class="metric-box ${qualityClass}">
            <span>${title}</span>
            <strong>${formatNumber(metric.overall_loss_rate_pct, 4)}%</strong>
            ${metricQualityLabel(quality)}
            <small>${metric.total_lost ?? 0} gói mất / ${metric.total_packets ?? 0} gói</small>
            <small>${metric.valid_intervals ?? 0} khoảng hợp lệ</small>
        </div>
    `;
}

// --------------------------------------------------
// AUTOMATIC QUALITY ASSESSMENT
// --------------------------------------------------

// Ngưỡng tham khảo vận hành.
// Jitter sử dụng P95; packet loss sử dụng tỷ lệ mất gói tổng thể.
// RTT là độ trễ khứ hồi, không phải độ trễ một chiều.

const QUALITY_LEVELS = {
    GOOD: { label: "Tốt", severity: 0 },
    ACCEPTABLE: { label: "Chấp nhận được", severity: 1 },
    POOR: { label: "Kém", severity: 2 },
    VERY_POOR: { label: "Rất kém", severity: 3 },
    INSUFFICIENT_DATA: { label: "Thiếu dữ liệu", severity: -1 }
};

function assessMetric(value, thresholds) {
    if (value === null || value === undefined || value === "") {
        return null;
    }

    const number = Number(value);

    if (!Number.isFinite(number)) {
        return null;
    }

    if (number <= thresholds.good) return QUALITY_LEVELS.GOOD;
    if (number <= thresholds.acceptable) return QUALITY_LEVELS.ACCEPTABLE;
    if (number <= thresholds.poor) return QUALITY_LEVELS.POOR;

    return QUALITY_LEVELS.VERY_POOR;
}

function getWorstQuality(results) {
    const available = results.filter(Boolean);

    if (
        available.length === 0 ||
        available.some(item => item.severity === -1)
    ) {
        return QUALITY_LEVELS.INSUFFICIENT_DATA;
    }

    return available.reduce((worst, current) => {
        return current.severity > worst.severity ? current : worst;
    });
}

function qualityBadge(quality) {
    let colorClass = "badge-neutral";

    if (quality.severity === 0) {
        colorClass = "badge-success";
    } else if (quality.severity === 1) {
        colorClass = "badge-warning";
    } else if (quality.severity >= 2) {
        colorClass = "badge-danger";
    }

    return `<span class="badge ${colorClass}">${escapeHTML(quality.label)}</span>`;
}

function assessChannel(channel) {
    const rxJitter = assessMetric(
        channel.receive_jitter?.p95,
        { good: 20, acceptable: 30, poor: 50 }
    );

    const txJitter = assessMetric(
        channel.transmit_jitter?.p95,
        { good: 20, acceptable: 30, poor: 50 }
    );

    const rxLoss = assessMetric(
        channel.receive_packet_loss?.overall_loss_rate_pct,
        { good: 1, acceptable: 2, poor: 3 }
    );

    const txLoss = assessMetric(
        channel.transmit_packet_loss?.overall_loss_rate_pct,
        { good: 1, acceptable: 2, poor: 3 }
    );

    const rtt = assessMetric(
        channel.rtt?.p95,
        { good: 150, acceptable: 300, poor: 400 }
    );

    return {
        overall: getWorstQuality([
            rxJitter,
            txJitter,
            rxLoss,
            txLoss,
            rtt
        ]),
        rxJitter,
        txJitter,
        rxLoss,
        txLoss,
        rtt
    };
}

function assessCall(report) {
    const channels = Array.isArray(report.channels) ? report.channels : [];

    const channelAssessments = channels.map(channel => {
        return assessChannel(channel);
    });

    return getWorstQuality(
        channelAssessments.map(item => item.overall)
    );
}

// --------------------------------------------------
// QOS TIME-SERIES CHARTS
// --------------------------------------------------


function chartLine(samples, field, maxValue, width, height, startTime, endTime) {
    const valid = samples
        .map(sample => ({
            time: Date.parse(sample.timestamp),
            value: Number(sample[field])
        }))
        .filter(item =>
            Number.isFinite(item.time) &&
            Number.isFinite(item.value) &&
            item.value >= 0 &&
            (field !== "rtt_ms" || item.value > 0)
        );

    if (valid.length < 2) return "";

    const left = 8;
    const right = width - 8;
    const top = 8;
    const bottom = height - 22;

    const timeRange = endTime - startTime;

    return valid.map(item => {
        const x = timeRange > 0
            ? left + (
                (item.time - startTime) / timeRange
            ) * (right - left)
            : left;

        const y = bottom - (
            Math.min(item.value, maxValue) / maxValue
        ) * (bottom - top);

        return `${x.toFixed(1)},${y.toFixed(1)}`;
    }).join(" ");
}


function renderChannelChart(channel, samples) {
    const width = 500;
    const height = 210;

    const left = 48;
    const right = 492;
    const top = 12;
    const bottom = 170;

    if (!samples || samples.length < 2) {
        return `
            <div class="qos-chart-card">
                <h4>${escapeHTML(channel.channel)}</h4>
                <div class="qos-chart-empty">
                    Chưa đủ dữ liệu mẫu để vẽ biểu đồ.
                </div>
            </div>
        `;
    }

    const sortedSamples = [...samples].sort(
        (a, b) =>
            Date.parse(a.timestamp) - Date.parse(b.timestamp)
    );

    const firstTime = sortedSamples[0].timestamp;
    const lastTime = sortedSamples[sortedSamples.length - 1].timestamp;

    const startTime = Date.parse(firstTime);
    const endTime = Date.parse(lastTime);

    const values = sortedSamples.flatMap(sample => [
        Number(sample.rtt_ms),
        Number(sample.receive_jitter_ms),
        Number(sample.transmit_jitter_ms)
    ]).filter(value => Number.isFinite(value) && value > 0);

    const maxDataValue = Math.max(...values, 0);

    // Làm tròn thang đo lên mức dễ đọc.
    const maxValue = Math.max(
        10,
        Math.ceil(maxDataValue * 1.15 / 10) * 10
    );

    const tickCount = 5;
    const tickStep = maxValue / tickCount;

    const gridLines = Array.from(
        { length: tickCount + 1 },
        (_, i) => {
            const value = maxValue - i * tickStep;
            const y = top + i * (bottom - top) / tickCount;

            return `
                <line x1="${left}" y1="${y}"
                    x2="${right}" y2="${y}"
                    class="chart-grid"/>

                <text x="${left - 7}" y="${y + 4}"
                    text-anchor="end"
                    class="chart-label">
                    ${formatNumber(value, 0)}
                </text>
            `;
        }
    ).join("");

    const rtt = chartLine(
        sortedSamples, "rtt_ms",
        maxValue, right - left, bottom - top, startTime, endTime
    );

    const rx = chartLine(
        sortedSamples, "receive_jitter_ms",
        maxValue, right - left, bottom - top, startTime, endTime
    );

    const tx = chartLine(
        sortedSamples, "transmit_jitter_ms",
        maxValue, right - left, bottom - top, startTime, endTime
    );

    // Bổ sung khoảng dịch chuyển cho tọa độ SVG.
    const shiftPoints = points => {
        if (!points) return "";

        return points.split(" ").map(point => {
            const [x, y] = point.split(",");
            return `${(Number(x) + left).toFixed(1)},${(Number(y) + top).toFixed(1)}`;
        }).join(" ");
    };

    return `
        <div class="qos-chart-card">
            <h4>${escapeHTML(channel.channel)}</h4>

            <div class="qos-chart-legend">
                <span><i class="legend-rtt"></i> RTT</span>
                <span><i class="legend-rx"></i> RX Jitter</span>
                <span><i class="legend-tx"></i> TX Jitter</span>
            </div>

            <div class="qos-chart-scroll">
                <svg
                    class="qos-chart"
                    viewBox="0 0 ${width} ${height}"
                    role="img"
                    aria-label="Biểu đồ RTT và Jitter theo thời gian"
                >
                    ${gridLines}

                    <line x1="${left}" y1="${top}"
                        x2="${left}" y2="${bottom}"
                        class="chart-axis"/>

                    <line x1="${left}" y1="${bottom}"
                        x2="${right}" y2="${bottom}"
                        class="chart-axis"/>

                    <polyline points="${shiftPoints(rtt)}"
                        class="chart-line chart-line-rtt"/>

                    <polyline points="${shiftPoints(rx)}"
                        class="chart-line chart-line-rx"/>

                    <polyline points="${shiftPoints(tx)}"
                        class="chart-line chart-line-tx"/>

                    <text x="${left}" y="190"
                        class="chart-label">
                        ${escapeHTML(formatDate(firstTime))}
                    </text>

                    <text x="${right}" y="190"
                        text-anchor="end"
                        class="chart-label">
                        ${escapeHTML(formatDate(lastTime))}
                    </text>

                    <text x="12" y="90"
                        text-anchor="middle"
                        class="chart-label"
                        transform="rotate(-90 12 90)">
                        Giá trị (ms)
                    </text>
                </svg>
            </div>

            <p class="qos-chart-count">
                ${sortedSamples.length} mẫu dữ liệu
            </p>
        </div>
    `;
}


// --------------------------------------------------
// REPORT RENDERING
// --------------------------------------------------

function renderReports(reports, samplesByChannel = {}) {
    if (!reports.length) {
        $("reports-container").innerHTML =
            '<div class="empty-panel">Chưa có báo cáo QoS phù hợp.</div>';
        return;
    }

    $("reports-container").innerHTML = reports.map(report => {
        const channels = Array.isArray(report.channels)
            ? report.channels : [];

        const sampleCount = channels.reduce(
            (sum, channel) => sum + (Number(channel.sample_count) || 0),
            0
        );

	const callQuality = 
	    report.call_quality || 
	    report.quality_status || 
	    "INSUFFICIENT";

	const reportSamples = samplesByChannel[
    	    String(report.call_id || "")
	] || {};

	const charts = channels.map(channel => {
    	    const samples = reportSamples[channel.channel] || [];
    	    return renderChannelChart(channel, samples);
	}).join("");


        return `
            <article class="report-card">
                <div class="report-title">
                    <div>
                        <h3>Call ID: ${escapeHTML(report.call_id)}</h3>

                        <div class="quality-badge">
                            ${qualityBadge(callQuality)}
                        </div>

                        <small>
                            ${report.channel_count ?? channels.length} channels ·
                            ${sampleCount} samples
                        </small>

                        <small>
                            Caller: ${escapeHTML(report.caller || "—")} ·
                            Callee: ${escapeHTML(report.callee || "—")}
                        </small>

                        <small>
                            Bắt đầu: ${escapeHTML(formatDate(report.start_time))} ·
                            Kết thúc: ${escapeHTML(formatDate(report.end_time))}
                        </small>
                    </div>

                    <span class="tag tag-blue">ANALYZED</span>
                </div>

                ${channels.length > 0 ? `
                    <div class="qos-chart-grid">
                        ${charts}
                    </div>
                ` : ""}

                ${channels.map(channel => {
                    const quality = assessChannel(channel);

                    return `
                        <div class="report-channel">
                            <h4>
                                ${escapeHTML(channel.channel)} ·
                                ${escapeHTML(channel.codec || "Unknown codec")}
                            </h4>

                            <div class="metric-grid">
                                ${reportMetric(
                                    "RX JITTER AVG",
                                    channel.receive_jitter,
                                    "ms",
                                    2,
                                    quality.rxJitter
                                )}

                                ${reportMetric(
                                    "TX JITTER AVG",
                                    channel.transmit_jitter,
                                    "ms",
                                    2,
                                    quality.txJitter
                                )}

                                ${reportMetric(
                                    "RTT AVG",
                                    channel.rtt,
                                    "ms",
                                    2,
                                    quality.rtt
                                )}

                                ${reportLoss(
                                    "RX PACKET LOSS",
                                    channel.receive_packet_loss,
                                    quality.rxLoss
                                )}

                                ${reportLoss(
                                    "TX PACKET LOSS",
                                    channel.transmit_packet_loss,
                                    quality.txLoss
                                )}
                            </div>

                            <p class="report-samples">
                                Số mẫu: ${channel.sample_count ?? 0}
                            </p>
                        </div>
                    `;
                }).join("")}
            </article>
        `;
    }).join("");
}

// --------------------------------------------------
// REPORT FILTER AND SORT
// --------------------------------------------------


async function renderFilteredReports() {
    const callId = $("report-call-select").value;

    const filtered = callId
        ? allReports.filter(report => String(report.call_id) === callId)
        : allReports;

    const samplesByReport = {};

    // Cache dữ liệu mẫu để mỗi cuộc gọi chỉ được tải một lần.
    const samplesCache = {};

    try {
        // Tải mẫu cho các cuộc gọi đang được hiển thị.
        await Promise.all(
            filtered.map(async report => {
                const id = String(report.call_id || "");

                if (!id) return;

                if (!samplesCache[id]) {
                    samplesCache[id] = fetchJSON(
                        `${API.samples}?call_id=${encodeURIComponent(id)}`
                    );
                }

                const data = await samplesCache[id];
                const grouped = {};

                (data.samples || []).forEach(sample => {
                    const channel = String(sample.channel || "");

                    if (!grouped[channel]) {
                        grouped[channel] = [];
                    }

                    grouped[channel].push(sample);
                });

                samplesByReport[id] = grouped;
            })
        );

        // Render từng báo cáo với dữ liệu đúng call_id.
        renderReports(filtered, samplesByReport);

    } catch (error) {
        console.error("QoS samples error:", error);

        renderReports(filtered, {});
    }
}


async function updateReports() {
    try {
        const sortOrder =
            $("report-sort-select")?.value || "newest";

        const data = await fetchJSON(
            `${API.reports}?sort=${encodeURIComponent(sortOrder)}`
        );

        allReports = Array.isArray(data.reports)
            ? data.reports : [];

        const select = $("report-call-select");
        const previousValue = select.value;

        select.innerHTML =
            '<option value="">Tất cả cuộc gọi có báo cáo</option>';

        allReports.forEach(report => {
            const option = document.createElement("option");

            option.value = report.call_id;
            option.textContent = report.call_id;

            select.appendChild(option);
        });

        if (allReports.some(
            report => report.call_id === previousValue
        )) {
            select.value = previousValue;
        }

        await renderFilteredReports();

        $("qos-reports").textContent = allReports.length;

    } catch (error) {
        console.error("Reports error:", error);

        $("reports-container").innerHTML =
            '<div class="empty-panel">Không thể tải báo cáo QoS. Hãy kiểm tra API.</div>';
    }
}

// --------------------------------------------------
// FILTER EVENTS
// --------------------------------------------------

$("apply-filter").addEventListener("click", updateHistory);

$("reset-filter").addEventListener("click", () => {
    $("filter-extension").value = "";
    $("filter-result").value = "";
    updateHistory();
});

$("apply-report-filter").addEventListener("click", renderFilteredReports);

$("report-sort-select").addEventListener("change", updateReports);

// --------------------------------------------------
// CLOCK AND AUTO REFRESH
// --------------------------------------------------

function updateClock() {
    $("current-time").textContent = new Date().toLocaleTimeString("vi-VN");
}

function updateLastUpdated() {
    $("last-updated").textContent =
        "Cập nhật lần cuối: " + new Date().toLocaleTimeString("vi-VN");
}

async function refreshLiveData() {
    await Promise.all([
        updateHealth(),
        updateActiveCalls(),
        updateLiveQos()
    ]);

    updateLastUpdated();
}

async function refreshHistoryData() {
    await Promise.all([
        updateHistory(),
        updateReports()
    ]);
}

async function initializeDashboard() {
    updateClock();

    await refreshLiveData();
    await refreshHistoryData();

    setInterval(updateClock, 1000);
    setInterval(refreshLiveData, 2000);
    setInterval(refreshHistoryData, 10000);
}

initializeDashboard();
