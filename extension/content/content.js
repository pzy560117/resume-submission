/**
 * Content Script - Boss直聘页面交互核心
 * 负责：提取职位信息、点击投递按钮、填写打招呼语、发送消息
 * 注入目标：zhipin.com 域名下的所有页面
 */

; (function () {
    'use strict';

    /* ================================================================
     * 选择器常量（直接来自 boss.py + 首页适配）
     * ================================================================ */

    /** 搜索结果页 - 职位卡片选择器 */
    const SEARCH_JOB_CARD_SELECTORS = [
        '.job-list-container li.job-card-box',
        'li.job-card-box',
        '.job-card-wrap',
        '.job-card-box',
        '.job-list-item',
        '.job-item-wrap',
    ];

    /** 首页/推荐页 - 职位卡片选择器 */
    const HOME_JOB_CARD_SELECTORS = [
        '.job-card-body',
        '.rec-job-list .job-card-wrap',
        '.recommend-result-job .job-card-wrap',
        '.common-tab-box .job-card-wrap',
        '.job-card-left',
        '.job-list li',
        '.common-tab-box li',
    ];

    /** 所有投递/沟通按钮选择器 */
    const APPLY_BUTTON_SELECTORS = [
        '.op-btn.op-btn-chat',
        '.btn.btn-startchat',
        '.btn-startchat',
        '.job-card-right .start-chat-btn',
        'a[ka="job_detail_start_chat"]',
    ];

    /** 聊天输入框选择器 */
    const CHAT_INPUT_SELECTORS = [
        '#chat-input',
        '.chat-input',
        "textarea[placeholder*='请输入']",
        "textarea[placeholder*='打招呼']",
        "textarea[placeholder*='聊聊']",
        "textarea[placeholder*='和HR聊聊']",
        "textarea[placeholder*='打个招呼']",
        "div[contenteditable='true']",
        '.input-area textarea',
        '.message-input',
        '.dialog-container textarea',
        '.modal-body textarea',
    ];

    /** 发送按钮选择器 */
    const SEND_BUTTON_SELECTORS = [
        '.btn-send',
        '.send-btn',
        "button[type='submit']",
        '.chat-send',
        '.message-send-btn',
    ];

    /* ================================================================
     * 工具函数
     * ================================================================ */

    function log(msg, ...args) {
        console.log(`[Boss投递助手] ${msg}`, ...args);
    }

    function warn(msg, ...args) {
        console.warn(`[Boss投递助手] ${msg}`, ...args);
    }

    function sleep(ms) {
        return new Promise((r) => setTimeout(r, ms));
    }

    /** 尝试多个选择器，返回第一个匹配的元素 */
    function queryFirst(selectors, root = document) {
        for (const sel of selectors) {
            try {
                const el = root.querySelector(sel);
                if (el) return el;
            } catch (_) { /* 忽略无效选择器 */ }
        }
        return null;
    }

    /** 尝试多个选择器组，返回第一组有结果的列表 */
    function queryAllFirst(selectorGroups, root = document) {
        for (const sel of selectorGroups) {
            try {
                const list = root.querySelectorAll(sel);
                if (list.length > 0) return Array.from(list);
            } catch (_) { /* 忽略无效选择器 */ }
        }
        return [];
    }

    /** 检测当前页面类型 */
    function detectPageType() {
        const url = window.location.href;
        if (url.includes('/web/geek/jobs') || url.includes('/web/geek/job')) {
            return 'search'; // 搜索结果页
        }
        if (url.includes('/job_detail/')) {
            return 'detail'; // 职位详情页
        }
        if (url.includes('/chat') || url.includes('/message') || url.includes('/web/geek/chat')) {
            return 'chat'; // 聊天页面
        }
        return 'home'; // 首页或其他
    }

    /* ================================================================
     * 职位提取 - 搜索结果页
     * ================================================================ */

    /**
     * 从搜索结果页提取职位信息
     * @returns {Array<Object>}
     */
    /**
     * 从搜索结果页提取职位信息
     * @returns {Array<Object>}
     */
    function extractSearchJobs() {
        const jobs = [];
        let cards = queryAllFirst(SEARCH_JOB_CARD_SELECTORS);

        // 诊断：如果第一批选择器没匹配到，打印页面主要容器结构
        if (cards.length === 0) {
            log('[诊断] 标准选择器未匹配，扫描页面结构...');
            const containers = document.querySelectorAll('[class*="job"], [class*="card"], [class*="list"]');
            const classSet = new Set();
            containers.forEach(el => {
                if (el.className) classSet.add(el.className.split(' ').slice(0, 2).join('.'));
            });
            log('[诊断] 页面中含 job/card/list 的元素 class:', Array.from(classSet).slice(0, 20));
        }

        log(`[搜索页] 标准选择器找到 ${cards.length} 个卡片`);

        // 如果标准选择器找不到，尝试更宽泛的选择器
        if (cards.length === 0) {
            const fallbackSelectors = [
                '.search-job-result .job-card-wrapper',
                '.job-list-box .job-card-wrapper',
                '.job-list-box li',
                '.search-job-result li',
                '.job-card-wrapper',
                '[class*="job-card"]',
                '.rec-job-list li',
            ];
            cards = queryAllFirst(fallbackSelectors);
            log(`[搜索页] 宽泛选择器找到 ${cards.length} 个卡片`);
        }

        cards.forEach((card, index) => {
            try {
                // 标题：尝试多种选择器
                const titleSelectors = [
                    '.job-name a', '.job-title a', '.job-name span', '.job-name',
                    '[class*="job-name"] a', '[class*="job-name"] span', '[class*="job-name"]',
                    'a[ka*="job_name"]', '.job-title', 'a.job-card-left',
                    'span.job-name', '.name a', '.info-public .name',
                ];
                let title = '';
                let detailUrl = '';
                for (const sel of titleSelectors) {
                    const el = card.querySelector(sel);
                    if (el && el.textContent.trim()) {
                        title = el.textContent.trim();
                        detailUrl = el.href || el.closest('a')?.href || '';
                        break;
                    }
                }
                if (!detailUrl) detailUrl = card.querySelector('a')?.href || '';

                // 公司
                const companySelectors = [
                    '.company-name a', '.company-name', '[class*="company"] a',
                    '[class*="company"]', 'a[ka*="company"]', '.info-company .name',
                ];
                let company = '未知公司';
                for (const sel of companySelectors) {
                    const el = card.querySelector(sel);
                    if (el && el.textContent.trim()) {
                        company = el.textContent.trim();
                        break;
                    }
                }

                // 薪资
                const salarySelectors = [
                    '.job-salary', '.salary', '[class*="salary"]',
                    'span.red', '.job-info .red',
                ];
                let salary = '面议';
                for (const sel of salarySelectors) {
                    const el = card.querySelector(sel);
                    if (el && el.textContent.trim()) {
                        salary = el.textContent.trim();
                        break;
                    }
                }

                // 地点
                const areaSelectors = [
                    '.job-area', '.job-area-wrapper', '.area', '[class*="area"]',
                    '.job-info .text', '.info-desc',
                ];
                let location = '';
                for (const sel of areaSelectors) {
                    const el = card.querySelector(sel);
                    if (el && el.textContent.trim()) {
                        location = el.textContent.trim();
                        break;
                    }
                }
                // 兜底：从卡片文本中用正则提取城市名
                if (!location) {
                    const text = card.textContent || '';
                    const cityMatch = text.match(/(北京|上海|广州|深圳|杭州|成都|武汉|南京|苏州|天津|重庆|长沙|郑州|西安|福州|厦门|合肥|东莞|珠海)/);
                    if (cityMatch) location = cityMatch[1];
                }

                // HR活跃时间
                let hrActivityTime = '';
                const activityEl = card.querySelector(
                    '.boss-active-time, [class*="active-time"], .boss-online-tag, [class*="online"]'
                );
                if (activityEl) hrActivityTime = activityEl.textContent.trim();

                if (title) {
                    jobs.push({ title, company, salary, location: location || '未知', url: detailUrl, hrActivityTime, cardIndex: index });
                }
            } catch (e) {
                warn(`提取搜索职位 ${index + 1} 失败:`, e);
            }
        });

        // 诊断：打印前3个提取结果
        if (jobs.length > 0) {
            log(`[搜索页] 提取成功，前3个: `, jobs.slice(0, 3).map(j => `${j.title}|${j.company}|${j.location}`));
        } else if (cards.length > 0) {
            // 有卡片但没提取到标题，打印第一个卡片的HTML片段诊断
            log('[诊断] 有卡片但提取失败，第一个卡片HTML:', cards[0].innerHTML.substring(0, 500));
        }

        return jobs;
    }

    /* ================================================================
     * 职位提取 - 首页/推荐页
     * ================================================================ */

    /**
     * 从首页推荐区域提取职位信息
     * @returns {Array<Object>}
     */
    function extractHomeJobs() {
        const jobs = [];

        let cards = queryAllFirst(HOME_JOB_CARD_SELECTORS);
        if (cards.length === 0) cards = queryAllFirst(SEARCH_JOB_CARD_SELECTORS);

        // 暴力查找：所有带投递按钮的容器
        if (cards.length === 0) {
            const chatBtns = document.querySelectorAll('.op-btn.op-btn-chat, .start-chat-btn, [ka*="start_chat"], [class*="start-chat"]');
            log(`[首页] 通过投递按钮找到 ${chatBtns.length} 个职位`);
            chatBtns.forEach((btn, index) => {
                try {
                    let container = btn.closest('li') || btn.closest('[class*="job-card"]') || btn.closest('[class*="job"]') || btn.parentElement?.parentElement;
                    if (!container) return;

                    const titleEl = container.querySelector('.job-name, [class*="job-name"], .job-title, h3, h4');
                    const title = titleEl?.textContent?.trim() || '';
                    if (title) {
                        jobs.push({
                            title,
                            company: container.querySelector('.company-name, [class*="company"]')?.textContent?.trim() || '未知公司',
                            salary: container.querySelector('.job-salary, [class*="salary"]')?.textContent?.trim() || '面议',
                            location: container.querySelector('.job-area, [class*="area"]')?.textContent?.trim() || '',
                            url: container.querySelector('a')?.href || '',
                            hrActivityTime: '',
                            cardIndex: index,
                            buttonMode: true,
                        });
                    }
                } catch (e) {
                    warn(`提取首页职位 ${index + 1} 失败:`, e);
                }
            });
            return jobs;
        }

        log(`[首页] 找到 ${cards.length} 个职位卡片`);

        cards.forEach((card, index) => {
            try {
                const titleEl = card.querySelector(
                    '.job-name, .job-name a, [class*="job-name"], .job-title, h3 a, h4 a'
                );
                const title = titleEl?.textContent?.trim() || '';
                const detailUrl = card.querySelector('a')?.href || titleEl?.href || '';

                if (title) {
                    jobs.push({
                        title,
                        company: card.querySelector('.company-name, [class*="company"]')?.textContent?.trim() || '未知公司',
                        salary: card.querySelector('.job-salary, [class*="salary"]')?.textContent?.trim() || '面议',
                        location: card.querySelector('.job-area, [class*="area"]')?.textContent?.trim() || '',
                        url: detailUrl,
                        hrActivityTime: '',
                        cardIndex: index,
                    });
                }
            } catch (e) {
                warn(`提取首页卡片 ${index + 1} 失败:`, e);
            }
        });

        return jobs;
    }

    /* ================================================================
     * 统一职位提取入口
     * ================================================================ */

    function extractJobs() {
        const pageType = detectPageType();
        log(`当前页面类型: ${pageType}, URL: ${window.location.href}`);

        let jobs = [];
        if (pageType === 'search' || pageType === 'detail') {
            jobs = extractSearchJobs();
        }

        if (jobs.length === 0) {
            jobs = extractHomeJobs();
        }

        log(`最终提取到 ${jobs.length} 个职位`);
        return jobs;
    }

    /* ================================================================
     * 投递操作
     * ================================================================ */

    /**
     * 点击指定职位的"立即沟通"按钮
     * @param {number} cardIndex - 职位索引
     * @param {boolean} buttonMode - 是否为按钮模式（从按钮查找而非卡片）
     * @returns {Promise<boolean>}
     */
    async function clickApplyButton(cardIndex, buttonMode = false) {
        if (buttonMode) {
            // 按钮模式：直接按索引点击所有投递按钮
            const allBtns = document.querySelectorAll('.op-btn.op-btn-chat, .start-chat-btn, [ka*="start_chat"]');
            if (cardIndex < allBtns.length) {
                const btn = allBtns[cardIndex];
                log(`点击投递按钮 (按钮模式): "${btn.textContent.trim()}" (索引 ${cardIndex})`);
                btn.click();
                return true;
            }
            warn(`按钮索引 ${cardIndex} 超出范围 (共 ${allBtns.length} 个)`);
            return false;
        }

        // 卡片模式：先找卡片再找按钮
        const pageType = detectPageType();
        const selectors = pageType === 'search' ? SEARCH_JOB_CARD_SELECTORS : HOME_JOB_CARD_SELECTORS;
        let cards = queryAllFirst(selectors);
        if (cards.length === 0) cards = queryAllFirst(SEARCH_JOB_CARD_SELECTORS);

        if (cardIndex < cards.length) {
            const card = cards[cardIndex];
            const btn = queryFirst(APPLY_BUTTON_SELECTORS, card);
            if (btn) {
                log(`点击投递按钮 (卡片模式): "${btn.textContent.trim()}" (索引 ${cardIndex})`);
                btn.click();
                return true;
            }
        }

        // 回退：按索引点击全局投递按钮
        const allBtns = document.querySelectorAll('.op-btn.op-btn-chat, .start-chat-btn');
        if (cardIndex < allBtns.length) {
            allBtns[cardIndex].click();
            log(`通过全局按钮索引点击 (索引 ${cardIndex})`);
            return true;
        }

        warn(`未找到投递按钮 (索引 ${cardIndex})`);
        return false;
    }

    /**
     * 填写并发送打招呼语
     * @param {string} message
     * @returns {Promise<boolean>}
     */
    async function sendGreeting(message) {
        await sleep(2000);

        const chatInput = queryFirst(CHAT_INPUT_SELECTORS);
        if (!chatInput) {
            warn('未找到聊天输入框');
            return false;
        }

        log('找到聊天输入框，开始填写');

        try {
            const isContentEditable =
                chatInput.getAttribute('contenteditable') === 'true' ||
                chatInput.tagName === 'DIV';

            chatInput.focus();
            await sleep(300);

            if (isContentEditable) {
                chatInput.innerHTML = '';
                chatInput.textContent = message;
                chatInput.dispatchEvent(new Event('input', { bubbles: true }));
            } else {
                // 使用 nativeInputValueSetter 绕过 React/Vue 的 value 劫持
                const nativeSetter = Object.getOwnPropertyDescriptor(
                    window.HTMLTextAreaElement.prototype, 'value'
                )?.set || Object.getOwnPropertyDescriptor(
                    window.HTMLInputElement.prototype, 'value'
                )?.set;

                if (nativeSetter) {
                    nativeSetter.call(chatInput, message);
                } else {
                    chatInput.value = message;
                }
                chatInput.dispatchEvent(new Event('input', { bubbles: true }));
                chatInput.dispatchEvent(new Event('change', { bubbles: true }));
            }

            await sleep(800);

            // 点击发送按钮
            const sendBtn = queryFirst(SEND_BUTTON_SELECTORS);
            if (sendBtn) {
                log('点击发送按钮');
                sendBtn.click();
                await sleep(1500);
                return true;
            }

            // 回车发送
            log('未找到发送按钮，尝试回车');
            chatInput.dispatchEvent(
                new KeyboardEvent('keydown', { key: 'Enter', keyCode: 13, bubbles: true })
            );
            chatInput.dispatchEvent(
                new KeyboardEvent('keypress', { key: 'Enter', keyCode: 13, bubbles: true })
            );
            chatInput.dispatchEvent(
                new KeyboardEvent('keyup', { key: 'Enter', keyCode: 13, bubbles: true })
            );
            await sleep(1500);
            return true;
        } catch (e) {
            warn('发送失败:', e);
            return false;
        }
    }

    /** 检查是否在聊天页面 */
    function isChatPage() {
        const url = window.location.href;
        if (url.includes('/chat') || url.includes('/message') || url.includes('/web/geek/chat')) return true;
        return !!queryFirst(CHAT_INPUT_SELECTORS);
    }

    /**
     * 完整单职位投递流程
     * @param {number} cardIndex
     * @param {string} message - 打招呼语
     * @param {boolean} buttonMode
     * @returns {Promise<'success' | 'failed' | 'skipped'>}
     */
    async function applyOneJob(cardIndex, message, buttonMode = false) {
        try {
            const clicked = await clickApplyButton(cardIndex, buttonMode);
            if (!clicked) return 'skipped';

            // 等待页面跳转
            await sleep(3000);

            if (isChatPage()) {
                const sent = await sendGreeting(message);
                return sent ? 'success' : 'failed';
            }

            // 可能还在详情页，再找一次按钮
            const detailBtn = queryFirst(APPLY_BUTTON_SELECTORS);
            if (detailBtn) {
                detailBtn.click();
                await sleep(3000);
                if (isChatPage()) {
                    const sent = await sendGreeting(message);
                    return sent ? 'success' : 'failed';
                }
            }

            warn('投递后未能进入聊天页面');
            return 'failed';
        } catch (e) {
            warn('投递异常:', e);
            return 'failed';
        }
    }

    /* ================================================================
     * 自动处理 Boss 各种弹窗（"已向BOSS发送消息"等）
     * ================================================================ */

    /**
     * 检测并自动点击 Boss 的确认/提示弹窗
     * Boss 点击"立即沟通"后经常弹出：
     * - "已向BOSS发送消息" → "继续投递" / "留在此页"
     * - 安全验证弹窗
     * @returns {boolean} 是否处理了弹窗
     */
    function handleBossDialogs() {
        let handled = false;

        // 查找所有弹窗中的按钮（按优先级）
        const dialogBtnTexts = [
            '继续投递',   // Boss 发送消息后的确认弹窗
            '继续沟通',
            '确定',
            '我知道了',
            '关闭',
        ];

        // 尝试在弹窗容器中查找按钮
        const dialogContainers = document.querySelectorAll(
            '.dialog-container, .modal, .sider-tip, .greet-boss-dialog, ' +
            '[class*="dialog"], [class*="modal"], [class*="popup"], [class*="toast-con"], ' +
            '[role="dialog"], [role="alertdialog"]'
        );

        for (const container of dialogContainers) {
            if (!container.offsetParent && !container.style.display) continue; // 不可见则跳过

            const btns = container.querySelectorAll('a, button');
            for (const btn of btns) {
                const text = btn.textContent.trim();
                for (const target of dialogBtnTexts) {
                    if (text.includes(target)) {
                        log(`点击弹窗按钮: "${text}"`);
                        btn.click();
                        handled = true;
                        break;
                    }
                }
                if (handled) break;
            }
            if (handled) break;
        }

        // 兜底：全局查找含目标文本的按钮（不在弹窗容器中）
        if (!handled) {
            const allBtns = document.querySelectorAll('a, button');
            for (const btn of allBtns) {
                const text = btn.textContent.trim();
                if (text === '继续投递' || text === '继续沟通') {
                    log(`全局查找点击: "${text}"`);
                    btn.click();
                    handled = true;
                    break;
                }
            }
        }

        return handled;
    }

    /* ================================================================
     * 消息通信
     * ================================================================ */

    chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
        switch (msg.type) {
            case 'EXTRACT_JOBS': {
                const jobs = extractJobs();
                sendResponse({ jobs, pageType: detectPageType() });
                break;
            }
            case 'CLICK_DETAIL_APPLY': {
                // 在详情页查找并点击投递按钮 + 自动处理 Boss 弹窗
                (async () => {
                    try {
                        log('在详情页查找投递按钮...');

                        const detailBtnSelectors = [
                            '.btn.btn-startchat',
                            '.op-btn.op-btn-chat',
                            '.btn-startchat',
                            'a[ka="job_detail_start_chat"]',
                            '.job-op .btn-primary',
                            '.detail-op .btn-primary',
                            '[class*="start-chat"]',
                            '[class*="startchat"]',
                        ];

                        let btn = null;
                        let btnText = '';

                        for (const sel of detailBtnSelectors) {
                            try {
                                btn = document.querySelector(sel);
                                if (btn) {
                                    btnText = btn.textContent.trim();
                                    log(`找到投递按钮 [${sel}]: "${btnText}"`);
                                    break;
                                }
                            } catch (_) { }
                        }

                        // 文本匹配回退
                        if (!btn) {
                            const allBtns = document.querySelectorAll('a, button');
                            for (const b of allBtns) {
                                const t = b.textContent.trim();
                                if (t.includes('立即沟通') || t.includes('继续聊') || t === '沟通') {
                                    btn = b;
                                    btnText = t;
                                    log(`文本匹配找到按钮: "${t}"`);
                                    break;
                                }
                            }
                        }

                        if (!btn) {
                            warn('详情页未找到投递按钮');
                            sendResponse({ clicked: false, reason: '未找到投递按钮' });
                            return;
                        }

                        // 即使是"已沟通""继续聊"也强制点击
                        btn.click();
                        log(`已点击: "${btnText}"`);

                        // 等待 Boss 弹窗/页面跳转
                        await sleep(3000);

                        // === 自动处理 Boss 的各种弹窗 ===
                        const dialogHandled = handleBossDialogs();
                        if (dialogHandled) {
                            log('已自动处理 Boss 弹窗');
                        }

                        sendResponse({ clicked: true, buttonText: btnText, dialogHandled });
                    } catch (e) {
                        warn('详情页操作异常:', e);
                        sendResponse({ clicked: false, reason: e.message });
                    }
                })();
                return true;
            }
            case 'HANDLE_BOSS_DIALOG': {
                // 独立的弹窗处理命令
                const handled = handleBossDialogs();
                sendResponse({ handled });
                break;
            }
            case 'APPLY_JOB': {
                applyOneJob(msg.cardIndex, msg.message, msg.buttonMode || false).then((result) => {
                    sendResponse({ result });
                });
                return true;
            }
            case 'SEND_GREETING': {
                sendGreeting(msg.message).then((success) => {
                    sendResponse({ success });
                });
                return true;
            }
            case 'CHECK_PAGE': {
                sendResponse({
                    url: window.location.href,
                    pageType: detectPageType(),
                    isChatPage: isChatPage(),
                    isSearchPage: detectPageType() === 'search',
                });
                break;
            }
            case 'NAVIGATE_SEARCH': {
                const keyword = msg.keyword || '软件测试';
                const searchUrl = `https://www.zhipin.com/web/geek/jobs?query=${encodeURIComponent(keyword)}&city=100010000`;
                window.location.href = searchUrl;
                sendResponse({ ok: true });
                break;
            }
            case 'SCROLL_LOAD_MORE': {
                window.scrollTo(0, document.body.scrollHeight);
                window.dispatchEvent(new Event('scroll'));
                setTimeout(() => sendResponse({ done: true }), 3000);
                return true;
            }
            case 'SHOW_TOAST': {
                showToast(msg.text, msg.toastType || 'info');
                sendResponse({ ok: true });
                break;
            }
            case 'PING': {
                sendResponse({ pong: true });
                break;
            }
        }
    });

    // 页面加载完成后显示提示
    const pageType = detectPageType();
    if (pageType === 'search') {
        log('Content Script 已加载 [搜索结果页]');
    } else if (pageType === 'home') {
        log('Content Script 已加载 [首页]');
    } else {
        log(`Content Script 已加载 [${pageType}]`);
    }
})();
