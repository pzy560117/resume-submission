/**
 * Service Worker (Background Script)
 * 后台调度核心：管理投递任务队列、协调 Popup/Content Script 通信
 * 
 * 投递流程（与 Python 脚本一致）：
 * 1. 搜索页提取职位列表（含 URL）
 * 2. 逐个导航到职位详情页
 * 3. 在详情页点击"立即沟通"按钮
 * 4. 等待聊天输入框出现
 * 5. 填写自定义打招呼语并发送
 * 6. 返回搜索页继续下一个
 */

/* ================================================================
 * 排除关键词（与 Python JobFilter 一致）
 * ================================================================ */

const BG_EXCLUDE_TITLE = [
    '销售', '运营', '市场', '客服', '行政', '人事', '财务',
    '设计师', '产品经理', '实习', '兼职',
];

/**
 * 筛选职位（location 为空时放行，宁可多投不漏投）
 */
function bgFilterJob(job, cfg) {
    const title = (job.title || '').toLowerCase();
    const company = (job.company || '').toLowerCase();

    for (const kw of BG_EXCLUDE_TITLE) {
        if (title.includes(kw.toLowerCase())) {
            return { passed: false, reason: `标题含排除词: ${kw}` };
        }
    }

    const exCompany = cfg.excludeCompanyTypes || [];
    for (const kw of exCompany) {
        if (company.includes(kw.toLowerCase())) {
            return { passed: false, reason: `公司含排除词: ${kw}` };
        }
    }

    const allowed = cfg.allowedLocations || [];
    if (allowed.length > 0) {
        const loc = job.location || '';
        if (loc && loc !== '未知' && loc !== '') {
            const cityMatch = allowed.some((c) => loc.includes(c));
            if (!cityMatch) {
                return { passed: false, reason: `城市 ${loc} 不在允许列表` };
            }
        }
    }

    return { passed: true, reason: '' };
}

/* ================================================================
 * 工具函数
 * ================================================================ */

function bgSleep(ms) {
    return new Promise((r) => setTimeout(r, ms));
}

function bgRandomDelay(minSec, maxSec) {
    const hour = new Date().getHours();
    const isPeak = (hour >= 9 && hour <= 11) || (hour >= 14 && hour <= 17);
    let min = minSec;
    let max = maxSec;
    if (isPeak) { min *= 1.5; max *= 1.5; }
    const base = min + Math.random() * (max - min);
    return Math.round(base * 1000);
}

/* ================================================================
 * 运行状态
 * ================================================================ */

let isRunning = false;
let isPaused = false;

/* ================================================================
 * Content Script 注入 & 通信
 * ================================================================ */

/**
 * 确保 Content Script 已注入（扩展更新后需要主动注入）
 */
async function ensureContentScriptInjected(tabId) {
    try {
        const resp = await chrome.tabs.sendMessage(tabId, { type: 'PING' });
        if (resp && resp.pong) return true;
    } catch (_) { }

    console.log('[Boss投递助手] Content Script 未就绪，正在注入...');
    try {
        await chrome.scripting.insertCSS({
            target: { tabId },
            files: ['content/content.css'],
        });
        await chrome.scripting.executeScript({
            target: { tabId },
            files: ['content/content.js'],
        });
        await bgSleep(1000);
        return true;
    } catch (e) {
        console.error('[Boss投递助手] 注入失败:', e);
        return false;
    }
}

/**
 * 向 Content Script 发送消息（自动注入 + 重试）
 */
async function sendToTab(tabId, msg) {
    await ensureContentScriptInjected(tabId);

    for (let i = 0; i < 3; i++) {
        try {
            return await chrome.tabs.sendMessage(tabId, msg);
        } catch (e) {
            if (i < 2) {
                console.warn(`[Boss投递助手] 消息发送失败 (${i + 1}/3):`, e.message);
                await ensureContentScriptInjected(tabId);
                await bgSleep(1500);
            } else {
                throw e;
            }
        }
    }
}

/**
 * 等待标签页加载完成后重新注入 Content Script
 */
function waitForTabLoad(tabId) {
    return new Promise((resolve) => {
        const listener = (id, changeInfo) => {
            if (id === tabId && changeInfo.status === 'complete') {
                chrome.tabs.onUpdated.removeListener(listener);
                // 页面加载完成后等待一下
                setTimeout(() => resolve(), 2000);
            }
        };
        chrome.tabs.onUpdated.addListener(listener);
        // 超时保护：15秒后强制返回
        setTimeout(() => {
            chrome.tabs.onUpdated.removeListener(listener);
            resolve();
        }, 15000);
    });
}

/* ================================================================
 * 核心投递流程（与 Python 脚本一致：详情页模式）
 * ================================================================ */

/**
 * 批量投递主循环
 * 流程：搜索页提取 → 筛选 → 逐个进详情页 → 点击投递 → 填写打招呼 → 返回
 */
async function startBatchApply(tabId) {
    isRunning = true;
    isPaused = false;
    await chrome.storage.local.set({ runState: { running: true, paused: false } });

    const configResult = await chrome.storage.sync.get({ config: {} });
    const cfg = configResult.config;
    const coverLetter = cfg.coverLetter || '您好，我对这个职位很感兴趣。';
    const minDelay = cfg.minDelay || 3;
    const maxDelay = cfg.maxDelay || 8;
    const maxApps = cfg.maxApplicationsPerDay || 500;
    const keywords = cfg.searchKeywords || ['软件测试'];

    const today = new Date().toISOString().slice(0, 10);
    const statsResult = await chrome.storage.local.get({ stats: {} });
    const todayStats = statsResult.stats[today] || { total: 0, success: 0, skipped: 0, failed: 0 };
    let appliedCount = todayStats.success;

    // 保存搜索页 URL 用于返回
    let searchPageUrl = '';

    try {
        // 0. 检查页面
        let pageCheck;
        try {
            pageCheck = await sendToTab(tabId, { type: 'CHECK_PAGE' });
        } catch (e) {
            broadcastStatus('❌ 无法连接到页面，请刷新后重试', 'error');
            stopRunning();
            return;
        }

        // 如果不在搜索页，自动跳转
        if (pageCheck && pageCheck.pageType !== 'search') {
            broadcastStatus('正在跳转到搜索页...');
            try {
                await sendToTab(tabId, { type: 'NAVIGATE_SEARCH', keyword: keywords[0] });
                await waitForTabLoad(tabId);
                await bgSleep(2000);
            } catch (e) {
                broadcastStatus('页面跳转中，请稍后重试');
                stopRunning();
                return;
            }
        }

        // 保存搜索页 URL
        const tabInfo = await chrome.tabs.get(tabId);
        searchPageUrl = tabInfo.url;

        // 1. 提取职位
        broadcastStatus('正在提取职位列表...');
        let response;
        try {
            response = await sendToTab(tabId, { type: 'EXTRACT_JOBS' });
        } catch (e) {
            broadcastStatus('❌ 提取职位失败，请刷新页面后重试', 'error');
            stopRunning();
            return;
        }

        if (!response || !response.jobs || response.jobs.length === 0) {
            broadcastStatus('❌ 没有找到职位，请确认搜索页已加载', 'error');
            stopRunning();
            return;
        }

        let jobs = response.jobs;
        broadcastStatus(`提取到 ${jobs.length} 个职位，开始筛选...`);

        // 诊断日志
        jobs.slice(0, 3).forEach((j, i) => {
            console.log(`[Boss投递助手] 职位 ${i + 1}: ${j.title} | ${j.company} | ${j.location} | ${j.salary} | URL: ${j.url}`);
        });

        // 2. 筛选
        const filtered = [];
        const rejectedReasons = [];
        for (const j of jobs) {
            const result = bgFilterJob(j, cfg);
            if (result.passed) {
                filtered.push(j);
            } else {
                rejectedReasons.push(`${j.title}: ${result.reason}`);
            }
        }

        if (filtered.length === 0 && rejectedReasons.length > 0) {
            console.log('[Boss投递助手] 全部被过滤，原因:', rejectedReasons.slice(0, 5));
        }

        broadcastStatus(`筛选后 ${filtered.length}/${jobs.length} 个符合条件`);

        if (filtered.length === 0) {
            const topReason = rejectedReasons.length > 0 ? rejectedReasons[0] : '未知';
            broadcastStatus(`⚠ 全部被过滤: ${topReason}`, 'error');
            stopRunning();
            return;
        }

        // 3. 逐个投递（详情页模式 - 与 Python 脚本一致）
        let successThisRound = 0;

        for (let i = 0; i < filtered.length; i++) {
            if (!isRunning) { broadcastStatus('投递已停止'); break; }
            while (isPaused && isRunning) {
                broadcastStatus('⏸ 已暂停...');
                await bgSleep(1000);
            }
            if (appliedCount >= maxApps) { broadcastStatus(`已达每日上限 ${maxApps}`); break; }

            const job = filtered[i];

            // 检查是否有详情页 URL
            if (!job.url) {
                broadcastStatus(`⏭ 跳过 (无URL): ${job.title}`);
                await updateStats('skipped', job);
                continue;
            }

            broadcastStatus(`[${i + 1}/${filtered.length}] 进入详情页: ${job.title}`);

            try {
                // ===== 步骤 A: 导航到职位详情页 =====
                await chrome.tabs.update(tabId, { url: job.url });
                await waitForTabLoad(tabId);
                await bgSleep(2000);

                // 重新注入 Content Script（导航后需要）
                await ensureContentScriptInjected(tabId);
                await bgSleep(1000);

                // ===== 步骤 B: 在详情页点击投递按钮 =====
                broadcastStatus(`[${i + 1}/${filtered.length}] 点击投递: ${job.title}`);
                let clickResult;
                try {
                    clickResult = await sendToTab(tabId, { type: 'CLICK_DETAIL_APPLY' });
                } catch (e) {
                    broadcastStatus(`❌ 详情页操作失败: ${job.title}`);
                    await updateStats('failed', job);
                    // 回到搜索页
                    await navigateBack(tabId, searchPageUrl);
                    continue;
                }

                if (!clickResult || !clickResult.clicked) {
                    broadcastStatus(`⏭ 未找到投递按钮: ${job.title} (${clickResult?.reason || '未知'})`);
                    await updateStats('skipped', job);
                    await navigateBack(tabId, searchPageUrl);
                    continue;
                }

                // ===== 步骤 C: 尝试发送自定义打招呼语（加分项） =====
                // Boss 点击"立即沟通"后会自动发送默认消息，所以按钮点击成功就算投递成功
                broadcastStatus(`[${i + 1}/${filtered.length}] 发送打招呼: ${job.title}`);
                await bgSleep(2000);

                // 先处理 Boss 弹窗（如"已向BOSS发送消息"）
                try {
                    await ensureContentScriptInjected(tabId);
                    await sendToTab(tabId, { type: 'HANDLE_BOSS_DIALOG' });
                } catch (_) { }

                // 尝试发送自定义打招呼语（非必须成功）
                let greetingSent = false;
                try {
                    await ensureContentScriptInjected(tabId);
                    const chatResult = await sendToTab(tabId, {
                        type: 'SEND_GREETING',
                        message: coverLetter,
                    });
                    greetingSent = chatResult && chatResult.success;
                } catch (e) {
                    console.warn('[Boss投递助手] 打招呼语发送跳过:', e.message);
                }

                // 按钮点击成功 = 投递成功（Boss 已自动发消息）
                appliedCount++;
                successThisRound++;
                await updateStats('success', job);
                if (greetingSent) {
                    broadcastStatus(`✅ 投递 + 打招呼成功: ${job.title} (${appliedCount}/${maxApps})`, 'success');
                } else {
                    broadcastStatus(`✅ 投递成功(默认消息): ${job.title} (${appliedCount}/${maxApps})`, 'success');
                }

                // ===== 步骤 D: 处理弹窗并返回搜索页 =====
                await bgSleep(1000);
                try {
                    await ensureContentScriptInjected(tabId);
                    await sendToTab(tabId, { type: 'HANDLE_BOSS_DIALOG' });
                } catch (_) { }
                await navigateBack(tabId, searchPageUrl);

            } catch (e) {
                console.error('[Boss投递助手] 投递异常:', e);
                await updateStats('failed', job);
                broadcastStatus(`⚠ 异常: ${job.title} - ${e.message}`);
                try { await navigateBack(tabId, searchPageUrl); } catch (_) { }
            }

            // 智能延迟（与 Python 的 random.uniform 一致）
            if (i < filtered.length - 1 && isRunning) {
                const delay = bgRandomDelay(minDelay, maxDelay);
                broadcastStatus(`⏳ 等待 ${(delay / 1000).toFixed(1)}s (${i + 2}/${filtered.length})...`);
                await bgSleep(delay);
            }
        }

        broadcastStatus(`🎉 完成！成功 ${successThisRound} 个，今日共 ${appliedCount} 个`, 'success');
    } catch (e) {
        console.error('[Boss投递助手] 批量投递异常:', e);
        broadcastStatus(`❌ 异常: ${e.message}`, 'error');
    }

    stopRunning();
}

/**
 * 导航回搜索页
 */
async function navigateBack(tabId, searchPageUrl) {
    try {
        if (searchPageUrl) {
            await chrome.tabs.update(tabId, { url: searchPageUrl });
            await waitForTabLoad(tabId);
            await bgSleep(2000);
        } else {
            await chrome.tabs.goBack(tabId);
            await bgSleep(3000);
        }
    } catch (e) {
        console.warn('[Boss投递助手] 返回搜索页失败:', e);
    }
}

/** 停止运行状态 */
async function stopRunning() {
    isRunning = false;
    isPaused = false;
    await chrome.storage.local.set({ runState: { running: false, paused: false } });
}

/**
 * 更新投递统计
 */
async function updateStats(type, job) {
    const today = new Date().toISOString().slice(0, 10);
    const result = await chrome.storage.local.get({ stats: {}, history: [] });
    const stats = { ...result.stats };

    if (!stats[today]) {
        stats[today] = { total: 0, success: 0, skipped: 0, failed: 0 };
    }
    stats[today].total++;
    stats[today][type]++;

    const history = [...result.history];
    history.unshift({
        title: job.title,
        company: job.company,
        salary: job.salary,
        result: type,
        timestamp: Date.now(),
    });
    if (history.length > 500) history.length = 500;

    await chrome.storage.local.set({ stats, history });
}

function broadcastStatus(text, type = 'info') {
    console.log('[Boss投递助手]', text);
    chrome.runtime.sendMessage({ type: 'STATUS_UPDATE', text, statusType: type }).catch(() => { });
}

/* ================================================================
 * 消息监听
 * ================================================================ */

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
    switch (msg.type) {
        case 'START_APPLY': {
            if (isRunning) {
                sendResponse({ ok: false, reason: '正在运行中' });
                return;
            }
            chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
                if (tabs.length === 0) {
                    sendResponse({ ok: false, reason: '没有活动标签页' });
                    return;
                }
                const tab = tabs[0];
                if (!tab.url?.includes('zhipin.com')) {
                    sendResponse({ ok: false, reason: '请先打开 Boss 直聘页面' });
                    return;
                }
                startBatchApply(tab.id);
                sendResponse({ ok: true });
            });
            return true;
        }
        case 'STOP_APPLY': {
            isRunning = false;
            isPaused = false;
            chrome.storage.local.set({ runState: { running: false, paused: false } });
            sendResponse({ ok: true });
            break;
        }
        case 'PAUSE_APPLY': {
            isPaused = true;
            chrome.storage.local.set({ runState: { running: true, paused: true } });
            sendResponse({ ok: true });
            break;
        }
        case 'RESUME_APPLY': {
            isPaused = false;
            chrome.storage.local.set({ runState: { running: true, paused: false } });
            sendResponse({ ok: true });
            break;
        }
        case 'GET_STATUS': {
            sendResponse({ running: isRunning, paused: isPaused });
            break;
        }
    }
});

chrome.tabs.onRemoved.addListener(() => {
    if (isRunning) stopRunning();
});
