/**
 * Popup 控制面板交互逻辑
 * 负责：配置读写、启停控制、统计展示、状态实时更新
 */

document.addEventListener('DOMContentLoaded', init);

/* ================================================================
 * 元素缓存
 * ================================================================ */

const $ = (id) => document.getElementById(id);

const els = {};

function cacheElements() {
    els.keywords = $('keywords');
    els.locations = $('locations');
    els.minSalary = $('minSalary');
    els.maxSalary = $('maxSalary');
    els.coverLetter = $('coverLetter');
    els.hrFilter = $('hrFilter');
    els.excludeOutsource = $('excludeOutsource');
    els.minDelay = $('minDelay');
    els.maxDelay = $('maxDelay');
    els.maxApps = $('maxApps');
    els.charCount = $('charCount');
    els.statSuccess = $('statSuccess');
    els.statSkipped = $('statSkipped');
    els.statFailed = $('statFailed');
    els.statusBar = $('statusBar');
    els.statusText = $('statusText');
    els.btnStart = $('btnStart');
    els.btnPause = $('btnPause');
    els.btnResume = $('btnResume');
    els.btnStop = $('btnStop');
    els.btnSave = $('btnSave');
}

/* ================================================================
 * 初始化
 * ================================================================ */

async function init() {
    cacheElements();
    await loadConfig();
    await loadStats();
    await syncRunState();
    bindEvents();
}

/* ================================================================
 * 配置读写
 * ================================================================ */

/** 默认配置（与 storage.js 保持一致） */
const DEFAULT_CONFIG = {
    searchKeywords: ['软件测试', '测试工程师', '功能测试'],
    allowedLocations: ['北京', '上海', '广州', '深圳', '杭州', '成都'],
    minSalary: 0,
    maxSalary: 999999,
    coverLetter: '具备 AI 驱动测试能力的软件测试工程师。我熟练运用 OpenAI CodeX、Google Antigravity 等 AI 编程工具赋能测试全流程，曾基于字节跳动 Midscene 视觉框架（12k+ Stars）完成二次开发，实现移动端 AI 视觉自动化测试落地。在实际项目中，借助 AI 工具将测试效率提升 8 倍以上，始终探索 AI + 测试的最佳实践。期待与您交流合作',
    hrActivityFilterEnabled: true,
    excludeCompanyTypes: ['外包', '派遣', '中介', '培训', '咨询'],
    minDelay: 3,
    maxDelay: 8,
    maxApplicationsPerDay: 500,
};

/** 从 storage 加载配置到表单 */
async function loadConfig() {
    return new Promise((resolve) => {
        chrome.storage.sync.get({ config: DEFAULT_CONFIG }, (result) => {
            const cfg = { ...DEFAULT_CONFIG, ...result.config };

            els.keywords.value = (cfg.searchKeywords || []).join(', ');
            els.locations.value = (cfg.allowedLocations || []).join(', ');
            els.minSalary.value = cfg.minSalary || 0;
            els.maxSalary.value = cfg.maxSalary || 999;
            els.coverLetter.value = cfg.coverLetter || '';
            els.hrFilter.checked = cfg.hrActivityFilterEnabled !== false;
            els.excludeOutsource.checked = (cfg.excludeCompanyTypes || []).length > 0;
            els.minDelay.value = cfg.minDelay || 3;
            els.maxDelay.value = cfg.maxDelay || 8;
            els.maxApps.value = cfg.maxApplicationsPerDay || 500;
            updateCharCount();

            resolve();
        });
    });
}

/** 从表单收集配置并保存到 storage */
function saveConfig() {
    const config = {
        searchKeywords: els.keywords.value.split(/[,，、\s]+/).filter(Boolean),
        allowedLocations: els.locations.value.split(/[,，、\s]+/).filter(Boolean),
        minSalary: parseInt(els.minSalary.value) || 0,
        maxSalary: parseInt(els.maxSalary.value) || 999999,
        coverLetter: els.coverLetter.value.trim(),
        hrActivityFilterEnabled: els.hrFilter.checked,
        excludeCompanyTypes: els.excludeOutsource.checked
            ? ['外包', '派遣', '中介', '培训', '咨询']
            : [],
        minDelay: parseInt(els.minDelay.value) || 3,
        maxDelay: parseInt(els.maxDelay.value) || 8,
        maxApplicationsPerDay: parseInt(els.maxApps.value) || 500,
    };

    chrome.storage.sync.set({ config }, () => {
        els.btnSave.textContent = '✅ 已保存';
        els.btnSave.classList.add('saved');
        setTimeout(() => {
            els.btnSave.textContent = '💾 保存配置';
            els.btnSave.classList.remove('saved');
        }, 1500);
    });
}

/* ================================================================
 * 统计展示
 * ================================================================ */

async function loadStats() {
    const today = new Date().toISOString().slice(0, 10);
    return new Promise((resolve) => {
        chrome.storage.local.get({ stats: {} }, (result) => {
            const s = result.stats[today] || { total: 0, success: 0, skipped: 0, failed: 0 };
            els.statSuccess.textContent = s.success;
            els.statSkipped.textContent = s.skipped;
            els.statFailed.textContent = s.failed;
            resolve();
        });
    });
}

/* ================================================================
 * 运行状态同步
 * ================================================================ */

async function syncRunState() {
    return new Promise((resolve) => {
        chrome.storage.local.get({ runState: { running: false, paused: false } }, (result) => {
            updateButtonState(result.runState.running, result.runState.paused);
            resolve();
        });
    });
}

/** 更新按钮显示状态 */
function updateButtonState(running, paused) {
    if (!running) {
        els.btnStart.classList.remove('hidden');
        els.btnPause.classList.add('hidden');
        els.btnResume.classList.add('hidden');
        els.btnStop.classList.add('hidden');
    } else if (paused) {
        els.btnStart.classList.add('hidden');
        els.btnPause.classList.add('hidden');
        els.btnResume.classList.remove('hidden');
        els.btnStop.classList.remove('hidden');
    } else {
        els.btnStart.classList.add('hidden');
        els.btnPause.classList.remove('hidden');
        els.btnResume.classList.add('hidden');
        els.btnStop.classList.remove('hidden');
    }
}

/** 显示状态消息 */
function showStatus(text, type = 'info') {
    els.statusBar.classList.remove('hidden', 'error', 'success');
    if (type === 'error') els.statusBar.classList.add('error');
    if (type === 'success') els.statusBar.classList.add('success');
    els.statusText.textContent = text;
}

function updateCharCount() {
    els.charCount.textContent = els.coverLetter.value.length;
}

/* ================================================================
 * 事件绑定
 * ================================================================ */

function bindEvents() {
    // 保存配置
    els.btnSave.addEventListener('click', saveConfig);

    // 打招呼语字数统计
    els.coverLetter.addEventListener('input', updateCharCount);

    // 开始投递
    els.btnStart.addEventListener('click', () => {
        saveConfig(); // 先保存最新配置
        chrome.runtime.sendMessage({ type: 'START_APPLY' }, (resp) => {
            if (resp?.ok) {
                updateButtonState(true, false);
                showStatus('投递已启动...', 'success');
            } else {
                showStatus(resp?.reason || '启动失败', 'error');
            }
        });
    });

    // 暂停
    els.btnPause.addEventListener('click', () => {
        chrome.runtime.sendMessage({ type: 'PAUSE_APPLY' }, () => {
            updateButtonState(true, true);
            showStatus('已暂停');
        });
    });

    // 继续
    els.btnResume.addEventListener('click', () => {
        chrome.runtime.sendMessage({ type: 'RESUME_APPLY' }, () => {
            updateButtonState(true, false);
            showStatus('继续投递中...', 'success');
        });
    });

    // 停止
    els.btnStop.addEventListener('click', () => {
        chrome.runtime.sendMessage({ type: 'STOP_APPLY' }, () => {
            updateButtonState(false, false);
            showStatus('已停止');
            loadStats();
        });
    });

    // 接收 Service Worker 广播的状态更新
    chrome.runtime.onMessage.addListener((msg) => {
        if (msg.type === 'STATUS_UPDATE') {
            showStatus(msg.text, msg.statusType || 'info');
            loadStats(); // 刷新统计
        }
    });

    // 监听 storage 变化实时更新统计
    chrome.storage.onChanged.addListener((changes, area) => {
        if (area === 'local' && changes.stats) {
            loadStats();
        }
        if (area === 'local' && changes.runState) {
            const { running, paused } = changes.runState.newValue || {};
            updateButtonState(running, paused);
        }
    });
}
