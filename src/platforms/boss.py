"""
Boss直聘平台自动投递模块
"""
import asyncio
import random
import logging
import time
from datetime import datetime
from typing import List, Dict, Optional, Any
from urllib.parse import urlencode, urlparse, parse_qs
from playwright.async_api import async_playwright, Browser, Page, TimeoutError
from ..core.login_manager import LoginManager
from ..core.delay_manager import DelayManager
from ..core.job_filter import JobFilter
from ..core.performance_monitor import PerformanceMonitor


class BossSubmitter:
    """Boss直聘投递器"""
    
    def __init__(self, config: Dict[str, Any], account: Dict[str, str]):
        """
        初始化Boss投递器

        Args:
            config: 平台配置信息
            account: 账户登录信息
        """
        self.config = config
        self.account = account
        self.browser: Optional[Browser] = None
        self.page: Optional[Page] = None
        self.applied_today = 0
        self.last_job_count = 0  # 记录上次获取的职位数量
        self.scroll_attempts = 0  # 滚动尝试次数
        self.max_scroll_attempts = 5  # 最大滚动尝试次数
        self.logger = logging.getLogger(__name__)
        self.login_manager = LoginManager()
        self.delay_manager = DelayManager(config.get("delay_config", {}))
        # 将搜索关键词传递给筛选器
        filter_config = config.get("filter_config", {})
        filter_config["search_keywords"] = config.get("search_keywords", ["测试工程师"])
        self.job_filter = JobFilter(filter_config)
        self.performance_monitor = PerformanceMonitor()
        
        # 验证必要配置
        self._validate_config()
    
    def _validate_config(self):
        """验证配置信息"""
        required_keys = ["base_url", "login_url", "selectors"]
        for key in required_keys:
            if key not in self.config:
                raise ValueError(f"缺少必要配置项: {key}")
        
        required_selectors = ["login_phone", "login_password", "login_button"]
        for selector in required_selectors:
            if selector not in self.config["selectors"]:
                raise ValueError(f"缺少必要选择器: {selector}")
    
    def _build_search_url(self, keyword: str, location: str) -> str:
        """构建搜索URL
        
        Args:
            keyword: 搜索关键词
            location: 工作地点
            
        Returns:
            str: 完整的搜索URL
        """
        # 基础搜索参数
        base_params = {
            'city': '100010000',  # 全国
            'position': '100301,100309,100302,100303',  # 职位类型：测试工程师相关
            'jobType': '1901',  # 工作类型
            'experience': '102,103',   # 应届生经验
            'query': keyword
        }
        
        # 构建完整URL
        search_url = f"{self.config['base_url']}/web/geek/jobs?{urlencode(base_params)}"
        self.logger.debug(f"构建搜索URL: {search_url}")
        return search_url
    
    async def _scroll_to_load_more(self) -> bool:
        """滚动页面加载更多职位
        
        Returns:
            bool: 是否成功加载更多职位
        """
        try:
            # 获取当前职位数量 - 使用与搜索页面一致的选择器
            current_jobs = await self.page.evaluate("""
                () => {
                    // 使用与search_jobs方法一致的选择器
                    const jobCards = document.querySelectorAll('.job-card-wrap, .job-card-box, .job-list-item, .job-item-wrap, li[ka*="search_list"], .job-list-box .job-primary');
                    return jobCards.length;
                }
            """)
            
            self.logger.info(f"滚动前职位数量: {current_jobs}")
            
            # 先滚动到当前页面底部
            await self.page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            
            # 等待加载动画或新内容
            await asyncio.sleep(3)
            
            # 尝试点击"加载更多"按钮（如果存在）
            try:
                load_more_btn = await self.page.query_selector('.load-more, .more-job, [class*="load"][class*="more"]')
                if load_more_btn:
                    await load_more_btn.click()
                    self.logger.info("点击了加载更多按钮")
                    await asyncio.sleep(2)
            except Exception:
                pass
            
            # 再次滚动确保触发懒加载
            await self.page.evaluate("""
                () => {
                    window.scrollTo(0, document.body.scrollHeight);
                    // 模拟用户滚动行为
                    window.dispatchEvent(new Event('scroll'));
                }
            """)
            
            # 等待更长时间让内容加载
            await asyncio.sleep(4)
            
            # 检查是否有新职位加载 - 使用与搜索页面一致的选择器
            new_jobs = await self.page.evaluate("""
                () => {
                    // 使用与search_jobs方法一致的选择器
                    const jobCards = document.querySelectorAll('.job-card-wrap, .job-card-box, .job-list-item, .job-item-wrap, li[ka*="search_list"], .job-list-box .job-primary');
                    return jobCards.length;
                }
            """)
            
            self.logger.info(f"滚动后职位数量: {new_jobs}")
            
            if new_jobs > current_jobs:
                self.logger.info(f"滚动加载成功，职位数量从 {current_jobs} 增加到 {new_jobs}")
                self.scroll_attempts = 0  # 重置滚动尝试次数
                return True
            else:
                self.scroll_attempts += 1
                self.logger.warning(f"滚动未加载新职位，尝试次数: {self.scroll_attempts}/{self.max_scroll_attempts}")
                return False
                
        except Exception as e:
            self.logger.error(f"滚动加载失败: {e}")
            return False
    
    def _reset_scroll_state(self):
        """重置滚动状态"""
        self.last_job_count = 0
        self.scroll_attempts = 0
        self.logger.info("重置滚动状态")
    
    async def extract_current_page_jobs(self) -> List[Dict[str, Any]]:
        """直接提取当前页面的职位，不刷新页面"""
        try:
            jobs = []
            
            # 1. 处理推荐职位（有立即沟通按钮）
            recommend_buttons = await self.page.query_selector_all(".recommend-result-job .op-btn.op-btn-chat")
            self.logger.info(f"找到推荐职位按钮: {len(recommend_buttons)}个")
            
            for i, button in enumerate(recommend_buttons):
                try:
                    job_info_raw = await button.evaluate("""
                        (element) => {
                            let container = element;
                            let level = 0;
                            
                            while (container && container.parentElement && level < 10) {
                                container = container.parentElement;
                                level++;
                                
                                const titleEl = container.querySelector('.job-name') || container.querySelector('[class*="job-name"]') || container.querySelector('span[class*="name"]');
                                const companyEl = container.querySelector('.company-name') || container.querySelector('[class*="company"]');
                                const salaryEl = container.querySelector('.job-salary') || container.querySelector('[class*="salary"]');
                                
                                if (titleEl && companyEl) {
                                    return {
                                        title: titleEl.textContent?.trim() || '',
                                        company: companyEl.textContent?.trim() || '',
                                        salary: salaryEl?.textContent?.trim() || '面议',
                                        location: '推荐职位',
                                        url: container.querySelector('a')?.href || window.location.href
                                    };
                                }
                            }
                            return null;
                        }
                    """)
                    
                    if job_info_raw and job_info_raw['title'] and job_info_raw['company']:
                        jobs.append(job_info_raw)
                        self.logger.info(f"找到推荐职位: {job_info_raw['title']} - {job_info_raw['company']}")
                except Exception as e:
                    self.logger.warning(f"提取推荐职位 {i+1} 失败: {e}")
            
            # 2. 处理职位卡片
            job_selectors = [
                '.job-card-wrap',
                '.job-card-box', 
                '.job-list-item',
                '.job-item-wrap',
                'li[ka*="search_list"]',
                '.job-list-box .job-primary'
            ]
            
            job_cards = []
            for selector in job_selectors:
                cards = await self.page.query_selector_all(selector)
                if cards:
                    job_cards = cards
                    self.logger.info(f"使用选择器 {selector} 找到职位卡片: {len(cards)}个")
                    break
            
            self.logger.info(f"最终找到职位卡片: {len(job_cards)}个")
            
            for i, card in enumerate(job_cards):
                try:
                    job_info = await card.evaluate("""
                        (element) => {
                            const titleEl = element.querySelector('.job-name a, .job-title a, [class*="job-name"] a, [class*="title"] a, a[ka*="job_name"]');
                            const companyEl = element.querySelector('.company-name a, .company-text a, [class*="company"] a, a[ka*="company_name"]');
                            const salaryEl = element.querySelector('.job-salary, .salary, [class*="salary"]');
                            
                            const title = titleEl?.textContent?.trim() || '';
                            const company = companyEl?.textContent?.trim() || '';
                            const salary = salaryEl?.textContent?.trim() || '面议';
                            const url = titleEl?.href || '';
                            
                            return {
                                title,
                                company,
                                salary,
                                url
                            };
                        }
                    """)
                    
                    if job_info and job_info['title'] and job_info['company']:
                        # 提取地点信息
                        location_selectors = [
                            '.job-area, .area, [class*="area"]',
                            '.job-location, .location, [class*="location"]', 
                            '.job-address, .address, [class*="address"]',
                            '.info-desc span, .job-info span'
                        ]
                        
                        location = '未知'
                        for loc_selector in location_selectors:
                            try:
                                location_elements = await card.query_selector_all(loc_selector)
                                for loc_el in location_elements:
                                    loc_text = await loc_el.text_content()
                                    if loc_text and any(keyword in loc_text for keyword in ['市', '区', '县', '省', '州']):
                                        location = loc_text.strip()
                                        break
                                if location != '未知':
                                    break
                            except Exception:
                                continue
                        
                        job_info['location'] = location
                        
                        # 确保URL完整性
                        if job_info['url'] and not job_info['url'].startswith('http'):
                            job_info['url'] = f"https://www.zhipin.com{job_info['url']}"
                        
                        jobs.append(job_info)
                        self.logger.info(f"找到职位卡片: {job_info['title']} - {job_info['company']} - {job_info['location']}")
                        
                except Exception as e:
                    self.logger.warning(f"提取职位卡片 {i+1} 失败: {e}")
            
            self.logger.info(f"当前页面提取到 {len(jobs)} 个职位")
            return jobs
            
        except Exception as e:
            self.logger.error(f"提取当前页面职位失败: {e}")
            return []
    
    async def init_browser(self, headless: bool = True):
        """
        初始化浏览器
        
        Args:
            headless: 是否无头模式
        """
        try:
            playwright = await async_playwright().start()
            self.browser = await playwright.chromium.launch(
                headless=headless,
                args=[
                    '--no-sandbox',
                    '--disable-blink-features=AutomationControlled',
                    '--disable-web-security',
                    '--disable-features=VizDisplayCompositor',
                    '--proxy-server=direct://',
                    '--proxy-bypass-list=*'
                ]
            )
            
            # 创建新页面并设置用户代理
            self.page = await self.browser.new_page(
                user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                          '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
            )
            
            # 设置视口
            await self.page.set_viewport_size({"width": 1920, "height": 1080})
            
            self.logger.info("浏览器初始化成功")
            
        except Exception as e:
            self.logger.error(f"浏览器初始化失败: {e}")
            raise
    
    async def close_browser(self):
        """关闭浏览器"""
        try:
            if self.page:
                await self.page.close()
            if self.browser:
                await self.browser.close()
            self.logger.info("浏览器已关闭")
        except Exception as e:
            self.logger.error(f"关闭浏览器失败: {e}")
    
    async def login(self) -> bool:
        """
        登录Boss直聘（支持Cookie复用和手动登录）

        Returns:
            bool: 登录是否成功
        """
        if not self.page:
            raise Exception("浏览器未初始化")

        try:
            # 使用登录管理器确保登录状态
            login_success = await self.login_manager.ensure_login(
                page=self.page,
                platform="boss",
                login_url=self.config["login_url"],
                base_url=self.config["base_url"]
            )

            if login_success:
                self.logger.info("Boss直聘登录成功")
                return True
            else:
                self.logger.error("Boss直聘登录失败")
                return False

        except Exception as e:
            self.logger.error(f"Boss直聘登录过程中出现错误: {e}")
            return False

    async def check_login_status(self) -> bool:
        """
        检查登录状态 - 使用统一的LoginManager方法

        Returns:
            bool: 是否已登录
        """
        if not self.page:
            return False

        try:
            # 使用统一的LoginManager检查登录状态
            return await self.login_manager.check_login_status(
                self.page, 
                "boss", 
                self.config["base_url"]
            )
        except Exception as e:
            self.logger.warning(f"检查登录状态失败: {e}")
            return False

    async def manual_login_guide(self):
        """
        手动登录引导
        """
        try:
            # 访问登录页面
            await self.page.goto(self.config["login_url"], wait_until="load", timeout=30000)
            await asyncio.sleep(2)

            print("请在浏览器中完成以下步骤：")
            print("1. 点击微信登录按钮")
            print("2. 使用微信扫码登录")
            print("3. 完成登录后，系统会自动保存登录状态")

        except Exception as e:
            self.logger.error(f"手动登录引导失败: {e}")

    async def search_jobs(self, keyword: str, location: str, load_more: bool = False) -> List[Dict[str, str]]:
        """
        搜索职位，支持滚动加载更多

        Args:
            keyword: 搜索关键词
            location: 工作地点
            load_more: 是否滚动加载更多职位

        Returns:
            List[Dict]: 职位列表
        """
        if not self.page:
            raise Exception("浏览器未初始化")

        jobs = []

        try:
            # 先进行正常搜索，无论是否需要加载更多
            # 重置滚动状态并导航到搜索页面
            self._reset_scroll_state()
            search_url = self._build_search_url(keyword, location)
            self.logger.info(f"搜索职位 - 关键词: {keyword}")

            # 使用更宽松的等待策略和更长的超时时间
            try:
                await self.page.goto(search_url, wait_until="load", timeout=60000)
                await asyncio.sleep(random.uniform(3, 5))
            except TimeoutError:
                self.logger.warning("页面加载超时，尝试使用domcontentloaded策略")
                await self.page.goto(search_url, wait_until="domcontentloaded", timeout=60000)
                await asyncio.sleep(random.uniform(5, 8))

            # 等待职位列表加载
            try:
                await self.page.wait_for_selector(".op-btn.op-btn-chat", timeout=10000)
            except TimeoutError:
                self.logger.warning("职位列表加载超时，尝试获取当前页面职位")
            
            # 如果需要加载更多，则在搜索完成后进行滚动
            if load_more:
                self.logger.info("开始滚动加载更多职位...")
                scroll_count = 0
                max_scrolls = 1  # 最多滚动10次
                consecutive_failures = 0
                max_consecutive_failures = 3  # 连续失败3次就停止
                
                while scroll_count < max_scrolls and consecutive_failures < max_consecutive_failures:
                    success = await self._scroll_to_load_more()
                    scroll_count += 1
                    
                    if success:
                        consecutive_failures = 0
                        self.logger.info(f"第{scroll_count}次滚动成功，继续加载更多职位")
                        # 等待一下再继续滚动
                        await asyncio.sleep(random.uniform(2, 4))
                    else:
                        consecutive_failures += 1
                        self.logger.warning(f"第{scroll_count}次滚动未加载新职位，连续失败{consecutive_failures}次")
                        
                        if consecutive_failures >= max_consecutive_failures:
                            self.logger.info("连续滚动失败次数过多，可能已加载完所有职位")
                            break
                        
                        # 短暂等待后重试
                        await asyncio.sleep(random.uniform(1, 2))
                
                self.logger.info(f"滚动加载完成，共执行{scroll_count}次滚动")
                
                # 滚动完成后，等待页面稳定
                self.logger.info("滚动加载完成，等待页面稳定...")
                await asyncio.sleep(random.uniform(2, 3))

            # 混合模式：处理推荐职位和职位列表
            self.logger.info("开始混合模式职位提取...")

            # 1. 处理推荐职位（有立即沟通按钮）
            recommend_buttons = await self.page.query_selector_all(".recommend-result-job .op-btn.op-btn-chat")
            self.logger.info(f"找到推荐职位按钮: {len(recommend_buttons)}个")

            # 调试：检查页面上所有的立即沟通按钮
            all_chat_buttons = await self.page.query_selector_all(".op-btn.op-btn-chat")
            self.logger.info(f"页面上总共有 {len(all_chat_buttons)} 个立即沟通按钮")

            # 调试：检查页面URL
            current_url = self.page.url
            self.logger.info(f"当前页面URL: {current_url}")

            # 调试：检查页面标题
            page_title = await self.page.title()
            self.logger.info(f"页面标题: {page_title}")

            for i, button in enumerate(recommend_buttons):
                try:
                    # 直接从按钮的父级容器中提取职位信息
                    # 使用evaluate一次性提取所有信息，避免多次DOM查询
                    job_info_raw = await button.evaluate("""
                        (element) => {
                            // 向上查找包含完整职位信息的容器
                            let container = element;
                            let level = 0;

                            while (container && container.parentElement && level < 10) {
                                container = container.parentElement;
                                level++;

                                const titleEl = container.querySelector('.job-name') || container.querySelector('[class*="job-name"]') || container.querySelector('span[class*="name"]');
                                const companyEl = container.querySelector('.company-name') || container.querySelector('[class*="company"]');
                                const salaryEl = container.querySelector('.job-salary') || container.querySelector('[class*="salary"]');

                                // 找到包含标题和公司信息的容器
                                if (titleEl && (companyEl || container.className.includes('recommend-result'))) {
                                    break;
                                }
                            }

                            if (!container) return null;

                            // 提取职位信息
                            const titleEl = container.querySelector('.job-name') || container.querySelector('[class*="job-name"]') || container.querySelector('span[class*="name"]');
                            const companyEl = container.querySelector('.company-name') || container.querySelector('[class*="company"]');
                            const salaryEl = container.querySelector('.job-salary') || container.querySelector('[class*="salary"]');
                            const locationEls = container.querySelectorAll('.tag-list li, [class*="tag"] li');

                            // 提取地点信息
                            let location = '';
                            if (locationEls.length > 0) {
                                for (let el of locationEls) {
                                    const text = el.textContent.trim();
                                    if (text.includes('北京') || text.includes('上海') || text.includes('广州') ||
                                        text.includes('深圳') || text.includes('杭州') || text.includes('苏州') ||
                                        text.includes('南京') || text.includes('成都') || text.includes('武汉') ||
                                        text.includes('西安') || text.includes('天津') || text.includes('重庆')) {
                                        location = text;
                                        break;
                                    }
                                }
                            }

                            // 如果没有找到公司信息，尝试从其他地方获取
                            let company = '';
                            if (companyEl) {
                                company = companyEl.textContent.trim();
                            } else {
                                // 尝试从其他可能的位置获取公司信息
                                const altCompanyEl = container.querySelector('[class*="company"]') ||
                                                   container.querySelector('a[href*="company"]') ||
                                                   container.querySelector('.job-company');
                                if (altCompanyEl) {
                                    company = altCompanyEl.textContent.trim();
                                }
                            }

                            return {
                                title: titleEl ? titleEl.textContent.trim() : '',
                                company: company,
                                salary: salaryEl ? salaryEl.textContent.trim() : '',
                                location: location,
                                containerClass: container.className
                            };
                        }
                    """)

                    if not job_info_raw or not job_info_raw.get('title'):
                        self.logger.warning(f"未找到第{i+1}个推荐职位的信息")
                        continue

                    # 构建职位信息对象
                    job_info = {
                        "title": job_info_raw['title'],
                        "company": job_info_raw['company'] or "未知公司",
                        "salary": job_info_raw['salary'] or "薪资面议",
                        "location": job_info_raw['location'] or location,
                        "url": self.page.url,  # 使用当前页面URL
                        "button_index": i  # 记录按钮索引，用于后续点击
                    }

                    jobs.append(job_info)
                    self.logger.info(f"找到推荐职位: {job_info['title']} - {job_info['company']}")

                except Exception as e:
                    self.logger.warning(f"解析推荐职位信息失败: {e}")
                    continue

            # 2. 处理职位列表（职位卡片）
            # 尝试多种可能的职位卡片选择器
            job_card_selectors = [
                ".job-list-container li.job-card-box",  # 新发现的正确选择器
                "li.job-card-box",  # 职位卡片的实际class
                ".job-card-wrap",
                ".job-card-box",
                ".job-list-box .job-card",
                "li[data-jobid]",
                ".job-list li",
                ".job-card"
            ]

            job_cards = []
            for selector in job_card_selectors:
                cards = await self.page.query_selector_all(selector)
                if cards:
                    job_cards = cards
                    self.logger.info(f"使用选择器 {selector} 找到职位卡片: {len(job_cards)}个")
                    break

            if not job_cards:
                self.logger.warning("未找到任何职位卡片，尝试查找所有可能的职位容器")
                # 调试：查找所有可能包含职位信息的元素
                debug_selectors = [
                    "[class*='job']",
                    "[data-jobid]",
                    ".job-primary",
                    ".job-info"
                ]
                for debug_selector in debug_selectors:
                    debug_elements = await self.page.query_selector_all(debug_selector)
                    if debug_elements:
                        self.logger.info(f"调试发现: {debug_selector} 有 {len(debug_elements)} 个元素")

            self.logger.info(f"最终找到职位卡片: {len(job_cards)}个")

            for i, card in enumerate(job_cards):  # 处理所有职位卡片
                try:
                    # 从职位卡片中提取基本信息 - 增强版选择器
                    job_info_raw = await card.evaluate("""
                        (element) => {
                            // 尝试多种可能的选择器来提取职位信息
                            const titleSelectors = [
                                '.job-name',
                                '.job-title',
                                '[class*="job-name"]',
                                '[class*="title"]',
                                'a[href*="job_detail"]',
                                'h3', 'h4'
                            ];

                            const salarySelectors = [
                                '.job-salary',
                                '.salary',
                                '[class*="salary"]',
                                '[class*="pay"]'
                            ];

                            const companySelectors = [
                                '.company-name',
                                '.company',
                                '[class*="company"]',
                                '[class*="corp"]'
                            ];

                            const locationSelectors = [
                                '.tag-list li',
                                '.job-area',
                                '.area',
                                '[class*="area"]',
                                '[class*="location"]'
                            ];

                            // 查找职位标题和链接
                            let titleEl = null;
                            let linkUrl = '';
                            for (let selector of titleSelectors) {
                                titleEl = element.querySelector(selector);
                                if (titleEl) {
                                    linkUrl = titleEl.getAttribute('href') || '';
                                    break;
                                }
                            }

                            // 查找薪资
                            let salaryEl = null;
                            for (let selector of salarySelectors) {
                                salaryEl = element.querySelector(selector);
                                if (salaryEl) break;
                            }

                            // 查找公司
                            let companyEl = null;
                            for (let selector of companySelectors) {
                                companyEl = element.querySelector(selector);
                                if (companyEl) break;
                            }

                            // 查找地点信息
                            let location = '';
                            for (let selector of locationSelectors) {
                                const locationEls = element.querySelectorAll(selector);
                                if (locationEls.length > 0) {
                                    for (let el of locationEls) {
                                        const text = el.textContent.trim();
                                        if (text.includes('北京') || text.includes('上海') || text.includes('广州') ||
                                            text.includes('深圳') || text.includes('杭州') || text.includes('苏州') ||
                                            text.includes('南京') || text.includes('成都') || text.includes('武汉') ||
                                            text.includes('西安') || text.includes('天津') || text.includes('重庆') ||
                                            text.includes('市') || text.includes('区') || text.includes('县')) {
                                            location = text;
                                            break;
                                        }
                                    }
                                    if (location) break;
                                }
                            }

                            return {
                                title: titleEl ? titleEl.textContent.trim() : '',
                                salary: salaryEl ? salaryEl.textContent.trim() : '',
                                company: companyEl ? companyEl.textContent.trim() : '',
                                location: location,
                                detailUrl: linkUrl,
                                elementClass: element.className,
                                elementTag: element.tagName
                            };
                        }
                    """)

                    if not job_info_raw or not job_info_raw.get('title'):
                        self.logger.warning(f"职位卡片 {i+1} 未提取到标题信息，元素类型: {job_info_raw.get('elementTag', 'unknown')}, 类名: {job_info_raw.get('elementClass', 'unknown')}")
                        continue

                    # 构建完整的详情页URL
                    detail_url = job_info_raw.get('detailUrl', '')
                    if detail_url and not detail_url.startswith('http'):
                        detail_url = self.config['base_url'] + detail_url

                    # 如果没有详情页URL，跳过这个职位
                    if not detail_url:
                        self.logger.warning(f"职位卡片 {i+1} 没有详情页链接: {job_info_raw['title']}")
                        continue

                    # 注意：HR活跃时间将在投递时获取，避免搜索阶段频繁页面导航
                    hr_activity_time = None  # 搜索阶段不获取，投递时再获取

                    job_info = {
                        "title": job_info_raw['title'],
                        "company": job_info_raw['company'] or "未知公司",
                        "salary": job_info_raw['salary'] or "薪资面议",
                        "location": job_info_raw['location'] or location,
                        "url": detail_url,  # 使用职位详情页URL
                        "hr_activity_time": hr_activity_time,  # 添加HR活跃时间
                        # 不设置button_index，让其走详情页投递流程
                    }

                    jobs.append(job_info)
                    self.logger.info(f"找到职位卡片: {job_info['title']} - {job_info['company']} - {job_info['location']}")

                except Exception as e:
                    self.logger.error(f"解析职位卡片信息失败: {e}")
                    continue

            # 添加调试信息：总结职位提取结果
            recommend_count = len([job for job in jobs if "button_index" in job])
            card_count = len([job for job in jobs if "button_index" not in job])

            self.logger.info(f"职位提取总结: 推荐职位 {recommend_count} 个, 职位卡片 {card_count} 个, 总计 {len(jobs)} 个")
            
            self.logger.info(f"Boss直聘搜索到 {len(jobs)} 个职位")

            # 使用职位筛选器过滤职位
            filtered_jobs = self.job_filter.get_filtered_jobs(jobs)
            job_type = "生产计划管理" if any("生产计划" in kw or "计划管理" in kw for kw in self.config.get("search_keywords", [])) else "软件测试"
            self.logger.info(f"Boss直聘筛选后剩余 {len(filtered_jobs)} 个{job_type}相关职位")

            # 无论是否为滚动加载模式，都返回筛选后的职位
            # 这样可以确保所有职位都经过筛选
            return filtered_jobs
            
        except Exception as e:
            self.logger.error(f"搜索职位失败: {e}")
            return []
    
    async def apply_job(self, job_info: Dict[str, str]) -> bool:
        """
        申请单个职位

        Args:
            job_info: 职位信息

        Returns:
            bool: 申请是否成功
        """
        if not self.page:
            raise Exception("浏览器未初始化")

        # 记录开始时间
        start_time = time.time()
        success = False
        error_type = None
        error_message = None
        retry_count = 0

        try:
            # 检查每日限制
            if not self.check_daily_limit():
                self.logger.warning("已达到每日投递限制")
                error_type = "daily_limit_reached"
                error_message = "已达到每日投递限制"
                return False

            # HR活跃时间筛选：如果职位还没有HR活跃时间信息，先获取并筛选
            if not job_info.get("hr_activity_time"):
                self.logger.debug(f"职位 {job_info['title']} 缺少HR活跃时间信息，先获取")
                # 临时导航到职位详情页获取HR活跃时间
                try:
                    await self.page.goto(job_info['url'], wait_until="load", timeout=30000)
                    await asyncio.sleep(random.uniform(1, 2))
                    hr_activity_time = await self._extract_hr_activity_time()
                    job_info["hr_activity_time"] = hr_activity_time
                    self.logger.debug(f"获取到HR活跃时间: {hr_activity_time}")
                except Exception as e:
                    self.logger.warning(f"获取HR活跃时间失败: {e}")
                    job_info["hr_activity_time"] = None
            
            # 使用JobFilter进行完整筛选检查（包括城市筛选、HR活跃时间等）
            filter_result = self.job_filter.filter_job(job_info)
            if not filter_result["passed"]:
                reasons = ", ".join(filter_result["reasons"])
                self.logger.info(f"职位 {job_info['title']} 未通过筛选: {reasons} (地点: {job_info.get('location', '未知')})")
                return False
            else:
                self.logger.debug(f"职位 {job_info['title']} 通过所有筛选条件 (地点: {job_info.get('location', '未知')})")
                
            # 额外的城市筛选日志记录
            location_check = self.job_filter._check_location_filter(job_info.get('location', ''))
            if location_check["passed"]:
                self.logger.info(f"✓ 城市筛选通过: {job_info['title']} - {job_info.get('location', '未知')}")
            else:
                self.logger.warning(f"✗ 城市筛选失败: {job_info['title']} - {job_info.get('location', '未知')} - {location_check['reason']}")
                return False

            # 智能状态检测 - 检查职位状态但强制投递
            job_status = await self._check_job_status(job_info)
            if job_status in ["已沟通", "已投递", "沟通过", "继续聊"]:
                self.logger.info(f"职位 {job_info['title']} 状态为 {job_status}，但根据用户要求强制投递打招呼")
                # 不跳过，继续投递流程
            else:
                self.logger.info(f"职位 {job_info['title']} 状态为 {job_status}，正常投递")

            # 如果有button_index，直接在当前页面点击对应按钮
            if "button_index" in job_info:
                self.logger.debug(f"使用推荐职位直接投递模式 - 按钮索引: {job_info['button_index']}")
                success = await self._apply_with_button_index(job_info)
                self.logger.debug(f"推荐职位投递结果: {success}")
            else:
                # 传统方式：访问职位详情页
                self.logger.debug(f"使用职位详情页投递模式 - URL: {job_info.get('url', '无URL')}")
                success = await self._apply_with_detail_page(job_info)
                self.logger.debug(f"详情页投递结果: {success}")

            return success

        except Exception as e:
            self.logger.error(f"投递职位失败 {job_info['title']}: {e}")
            error_type = "exception"
            error_message = str(e)
            return False

        finally:
            # 记录性能指标
            duration = time.time() - start_time
            self.logger.debug(f"投递完成 - 职位: {job_info.get('title', '未知')}, 成功: {success}, 耗时: {duration:.2f}秒, 错误类型: {error_type}, 错误信息: {error_message}")

            self.performance_monitor.log_attempt_result(
                platform="boss",
                job_info=job_info,
                success=success,
                duration=duration,
                error_type=error_type,
                error_message=error_message,
                retry_count=retry_count
            )

    async def _check_job_status(self, job_info: Dict[str, str]) -> str:
        """
        智能检测职位状态

        Args:
            job_info: 职位信息

        Returns:
            str: 职位状态
        """
        try:
            # 获取页面文本内容
            page_text = await self.page.evaluate("document.body.textContent")

            # 状态检测关键词
            status_indicators = {
                "沟通过": "已沟通",
                "已投递": "已投递",
                "已沟通": "已沟通",
                "继续聊": "继续聊",
                "立即沟通": "可投递"
            }

            for indicator, status in status_indicators.items():
                if indicator in page_text:
                    return status

            return "可投递"

        except Exception as e:
            self.logger.warning(f"状态检测失败: {e}")
            return "可投递"

    async def _apply_with_button_index(self, job_info: Dict[str, str]) -> bool:
        """
        使用按钮索引方式投递

        Args:
            job_info: 职位信息

        Returns:
            bool: 投递是否成功
        """
        try:
            apply_buttons = await self.page.query_selector_all(".op-btn.op-btn-chat")
            button_index = job_info["button_index"]

            if button_index < len(apply_buttons):
                apply_button = apply_buttons[button_index]

                # 检查按钮文本但强制投递
                button_text = await apply_button.inner_text()
                if "已沟通" in button_text or "已投递" in button_text:
                    self.logger.info(f"职位 {job_info['title']} 按钮显示 '{button_text}'，但根据用户要求强制投递")
                    # 不返回False，继续投递流程
                else:
                    self.logger.info(f"职位 {job_info['title']} 按钮文本: '{button_text}'，正常投递")

                # 点击立即沟通按钮
                await apply_button.click()
                await asyncio.sleep(random.uniform(2, 4))

                # 处理聊天页面
                success = await self._handle_chat_page(job_info)

                if success:
                    self.applied_today += 1
                    self.logger.info(f"成功投递职位: {job_info['title']} - {job_info['company']}")
                    return True
                else:
                    return False
            else:
                self.logger.warning(f"按钮索引超出范围: {job_info['title']}")
                return False

        except Exception as e:
            self.logger.error(f"按钮索引投递失败: {e}")
            return False
    async def _apply_with_detail_page(self, job_info: Dict[str, str]) -> bool:
        """
        通过详情页方式投递（智能重试版本）

        Args:
            job_info: 职位信息

        Returns:
            bool: 投递是否成功
        """
        max_retries = 3

        for attempt in range(max_retries):
            try:
                self.logger.info(f"尝试投递职位 {job_info['title']} (第{attempt + 1}次)")

                # 访问职位详情页
                success = await self._navigate_to_job_detail(job_info)
                if not success:
                    if attempt < max_retries - 1:
                        await asyncio.sleep(random.uniform(3, 6))
                        continue
                    return False

                # 检查页面状态但强制投递
                job_status = await self._check_job_status(job_info)
                if job_status in ["已沟通", "已投递", "沟通过", "继续聊"]:
                    self.logger.info(f"职位 {job_info['title']} 详情页状态为 {job_status}，但根据用户要求强制投递")
                    # 不跳过，继续投递流程
                else:
                    self.logger.info(f"职位 {job_info['title']} 详情页状态为 {job_status}，正常投递")

                # 查找并点击投递按钮
                success = await self._find_and_click_apply_button(job_info)
                if success:
                    # 处理聊天页面
                    chat_success = await self._handle_chat_page(job_info)
                    if chat_success:
                        self.applied_today += 1
                        self.logger.info(f"成功投递职位: {job_info['title']} - {job_info['company']}")
                        return True
                    else:
                        self.logger.warning(f"聊天页面处理失败: {job_info['title']}")
                        if attempt < max_retries - 1:
                            await asyncio.sleep(random.uniform(3, 6))
                            continue
                        return False
                else:
                    self.logger.warning(f"未找到投递按钮: {job_info['title']} (第{attempt + 1}次)")
                    if attempt < max_retries - 1:
                        await asyncio.sleep(random.uniform(3, 6))
                        continue
                    return False

            except Exception as e:
                self.logger.error(f"投递尝试失败 (第{attempt + 1}次): {job_info['title']}, 错误: {e}")
                if attempt < max_retries - 1:
                    await asyncio.sleep(random.uniform(3, 6))
                    continue
                return False

        return False

    async def _navigate_to_job_detail(self, job_info: Dict[str, str]) -> bool:
        """
        导航到职位详情页并提取HR活跃时间

        Args:
            job_info: 职位信息

        Returns:
            bool: 导航是否成功
        """
        try:
            await self.page.goto(job_info["url"], wait_until="load", timeout=60000)
            await asyncio.sleep(random.uniform(2, 4))
            
            # 提取HR活跃时间信息
            hr_activity = await self._extract_hr_activity_time()
            if hr_activity:
                job_info["hr_activity_time"] = hr_activity
                self.logger.info(f"提取到HR活跃时间: {hr_activity}")
            
            return True
        except TimeoutError:
            self.logger.warning(f"职位详情页加载超时，尝试降级策略: {job_info['title']}")
            try:
                await self.page.goto(job_info["url"], wait_until="domcontentloaded", timeout=60000)
                await asyncio.sleep(random.uniform(4, 6))
                
                # 降级策略下也尝试提取HR活跃时间
                hr_activity = await self._extract_hr_activity_time()
                if hr_activity:
                    job_info["hr_activity_time"] = hr_activity
                    self.logger.info(f"降级策略下提取到HR活跃时间: {hr_activity}")
                
                return True
            except TimeoutError:
                self.logger.error(f"职位详情页无法加载: {job_info['title']}")
                return False

    async def _find_and_click_apply_button(self, job_info: Dict[str, str]) -> bool:
        """
        查找并点击投递按钮
        支持职位列表页面和职位详情页面的不同按钮选择器

        Args:
            job_info: 职位信息

        Returns:
            bool: 是否成功点击
        """
        # 定义多个可能的按钮选择器（按优先级排序）
        button_selectors = [
            self.config["selectors"]["apply_button"],  # 配置的选择器（通常是职位列表页面的）
            ".btn.btn-startchat",   # 职位详情页面的投递按钮
            ".op-btn.op-btn-chat",  # 备用选择器
            ".btn-startchat",       # 简化选择器
        ]

        self.logger.debug(f"尝试查找投递按钮，候选选择器: {button_selectors}")

        for i, selector in enumerate(button_selectors):
            try:
                self.logger.debug(f"尝试选择器 {i+1}/{len(button_selectors)}: {selector}")

                # 等待按钮出现（较短超时时间）
                await self.page.wait_for_selector(selector, timeout=8000)
                apply_button = await self.page.query_selector(selector)

                if apply_button:
                    button_text = await apply_button.inner_text()
                    self.logger.info(f"找到投递按钮: {selector}, 文本: '{button_text}'")

                    if "已沟通" in button_text or "已投递" in button_text:
                        self.logger.info(f"职位 {job_info['title']} 按钮显示 '{button_text}'，但根据用户要求强制投递")
                        # 不返回False，继续投递流程
                    else:
                        self.logger.info(f"职位 {job_info['title']} 按钮文本: '{button_text}'，正常投递")

                    await apply_button.click()
                    await asyncio.sleep(random.uniform(2, 4))
                    
                    # 检查页面是否跳转到聊天页面或出现聊天弹窗
                    chat_indicators = [
                        ".chat-input", ".message-input", "[placeholder*='打招呼']",
                        ".dialog-container", ".modal-dialog", ".chat-dialog",
                        ".popup-chat", ".chat-popup", ".modal-body"
                    ]
                    
                    page_changed = False
                    for indicator in chat_indicators:
                        try:
                            element = await self.page.query_selector(indicator)
                            if element and await element.is_visible():
                                self.logger.info(f"检测到聊天界面元素: {indicator}")
                                page_changed = True
                                break
                        except Exception:
                            continue
                    
                    if not page_changed:
                        # 检查URL是否变化
                        current_url = self.page.url
                        if "chat" in current_url or "message" in current_url:
                            self.logger.info(f"URL已跳转到聊天页面: {current_url}")
                            page_changed = True
                    
                    if page_changed:
                        self.logger.info(f"投递按钮点击成功，页面已跳转: {job_info['title']}")
                        return True
                    else:
                        self.logger.warning(f"投递按钮点击后页面未跳转到聊天界面: {job_info['title']}")
                        return False

            except TimeoutError:
                self.logger.debug(f"选择器 {selector} 超时，尝试下一个")
                continue
            except Exception as e:
                self.logger.debug(f"选择器 {selector} 出错: {e}，尝试下一个")
                continue

        # 所有选择器都失败，尝试重新加载页面
        self.logger.warning(f"所有投递按钮选择器都失败，尝试重新加载页面: {job_info['title']}")
        try:
            # 重新加载页面并重试
            await self.page.reload(wait_until="load", timeout=30000)
            await asyncio.sleep(random.uniform(3, 5))

            # 再次尝试所有选择器
            for i, selector in enumerate(button_selectors):
                try:
                    self.logger.debug(f"重试选择器 {i+1}/{len(button_selectors)}: {selector}")

                    await self.page.wait_for_selector(selector, timeout=6000)
                    apply_button = await self.page.query_selector(selector)

                    if apply_button:
                        button_text = await apply_button.inner_text()
                        self.logger.info(f"重试成功找到按钮: {selector}, 文本: '{button_text}'")

                        if "已沟通" in button_text or "已投递" in button_text:
                            self.logger.info(f"职位 {job_info['title']} 重试时按钮显示 '{button_text}'，但根据用户要求强制投递")
                        else:
                            self.logger.info(f"职位 {job_info['title']} 重试时按钮文本: '{button_text}'，正常投递")

                        await apply_button.click()
                        await asyncio.sleep(random.uniform(2, 4))
                        
                        # 检查页面是否跳转到聊天页面或出现聊天弹窗
                        chat_indicators = [
                            ".chat-input", ".message-input", "[placeholder*='打招呼']",
                            ".dialog-container", ".modal-dialog", ".chat-dialog",
                            ".popup-chat", ".chat-popup", ".modal-body"
                        ]
                        
                        page_changed = False
                        for indicator in chat_indicators:
                            try:
                                element = await self.page.query_selector(indicator)
                                if element and await element.is_visible():
                                    self.logger.info(f"检测到聊天界面元素: {indicator}")
                                    page_changed = True
                                    break
                            except Exception:
                                continue
                        
                        if not page_changed:
                            # 检查URL是否变化
                            current_url = self.page.url
                            if "chat" in current_url or "message" in current_url:
                                self.logger.info(f"URL已跳转到聊天页面: {current_url}")
                                page_changed = True
                        
                        if page_changed:
                            self.logger.info(f"投递按钮点击成功，页面已跳转: {job_info['title']}")
                            return True
                        else:
                            self.logger.warning(f"投递按钮点击后页面未跳转到聊天界面: {job_info['title']}")
                            return False

                except TimeoutError:
                    continue
                except Exception as e:
                    self.logger.debug(f"重试选择器 {selector} 出错: {e}")
                    continue

            return False

        except Exception as e:
            self.logger.error(f"重试投递失败: {job_info['title']}, 错误: {e}")
            return False
    
    async def _handle_chat_page(self, job_info: Dict[str, str]) -> bool:
        """
        处理聊天页面，发送打招呼语（增强版）

        Args:
            job_info: 职位信息

        Returns:
            bool: 是否成功发送消息
        """
        try:
            # 等待聊天页面加载
            await asyncio.sleep(random.uniform(3, 5))

            # 🔧 新增：检查并处理聊天弹窗
            await self._handle_chat_modal()

            # 尝试多种可能的聊天输入框选择器（包含弹窗式聊天）
            chat_input_selectors = [
                "#chat-input",
                ".chat-input",
                "[contenteditable='true']",
                "textarea[placeholder*='请输入']",
                "div[contenteditable='true']",
                ".input-area textarea",
                ".message-input",
                "[data-selector='chat-input']",
                # 🔧 新增：弹窗式聊天输入框选择器
                ".dialog-container textarea",
                ".modal-body textarea",
                ".chat-dialog textarea",
                ".dialog textarea",
                ".modal textarea",
                ".popup-chat textarea",
                ".chat-popup textarea",
                ".dialog-container [contenteditable='true']",
                ".modal-body [contenteditable='true']",
                ".chat-dialog [contenteditable='true']"
            ]

            chat_input = None
            used_selector = None

            for selector in chat_input_selectors:
                try:
                    await self.page.wait_for_selector(selector, timeout=5000)
                    chat_input = await self.page.query_selector(selector)
                    if chat_input:
                        used_selector = selector
                        self.logger.info(f"找到聊天输入框: {selector}")
                        break
                except TimeoutError:
                    continue

            if not chat_input:
                self.logger.warning(f"聊天页面加载超时，未找到输入框: {job_info['title']}")
                # 调试：输出页面URL和部分内容
                current_url = self.page.url
                page_text = await self.page.evaluate("document.body.textContent")
                self.logger.debug(f"当前页面URL: {current_url}")
                self.logger.debug(f"页面内容片段: {page_text[:500]}...")

                # 调试：查找所有可能的输入元素
                all_inputs = await self.page.query_selector_all("input, textarea, [contenteditable]")
                self.logger.debug(f"页面中找到 {len(all_inputs)} 个输入元素")
                for i, input_elem in enumerate(all_inputs[:5]):  # 只显示前5个
                    try:
                        tag_name = await input_elem.evaluate("element => element.tagName")
                        class_name = await input_elem.get_attribute("class") or ""
                        placeholder = await input_elem.get_attribute("placeholder") or ""
                        self.logger.debug(f"  输入元素 {i}: {tag_name}, class='{class_name}', placeholder='{placeholder}'")
                    except:
                        pass

                return False

            # 获取打招呼语模板
            resume_config = self.config.get("resume", {})
            cover_letter = resume_config.get("cover_letter_template",
                "您好，我对这个职位很感兴趣，希望能有机会详细了解一下职位要求。")

            # 调试信息：显示实际要发送的内容
            self.logger.debug(f"准备发送的打招呼语内容: {cover_letter[:50]}...")
            self.logger.debug(f"打招呼语完整长度: {len(cover_letter)} 字符")

            # 填写聊天输入框
            try:
                # 先尝试清空输入框
                await chat_input.click()
                await asyncio.sleep(0.5)

                # 根据元素类型选择不同的输入方法
                if "contenteditable" in used_selector or await chat_input.get_attribute("contenteditable"):
                    # 对于contenteditable元素
                    await chat_input.evaluate("element => element.innerHTML = ''")
                    await chat_input.type(cover_letter)
                else:
                    # 对于普通input/textarea元素
                    await chat_input.fill("")
                    await chat_input.fill(cover_letter)

                await asyncio.sleep(random.uniform(1, 2))

                # 验证输入框内容
                try:
                    if "contenteditable" in used_selector or await chat_input.get_attribute("contenteditable"):
                        actual_content = await chat_input.evaluate("element => element.textContent || element.innerText")
                    else:
                        actual_content = await chat_input.input_value()
                    self.logger.debug(f"输入框实际内容: {actual_content[:50]}...")
                except Exception as e:
                    self.logger.debug(f"无法验证输入框内容: {e}")

                self.logger.info(f"成功填写打招呼语到职位: {job_info['title']} (内容长度: {len(cover_letter)}字符)")

                # 尝试多种可能的发送按钮选择器（包含弹窗式聊天）
                send_button_selectors = [
                    ".btn-send",
                    ".send-btn",
                    "button[type='submit']",
                    ".chat-send",
                    "[data-selector='send']",
                    "button:has-text('发送')",
                    "button:has-text('发 送')",
                    ".message-send-btn",
                    # 🔧 新增：弹窗式聊天发送按钮
                    ".dialog-container .btn-send",
                    ".modal-body .btn-send",
                    ".chat-dialog .btn-send",
                    ".dialog .send-btn",
                    ".modal .send-btn",
                    ".popup-chat button[type='submit']",
                    ".chat-popup button:has-text('发送')"
                ]

                send_button = None
                for selector in send_button_selectors:
                    send_button = await self.page.query_selector(selector)
                    if send_button:
                        self.logger.info(f"找到发送按钮: {selector}")
                        break

                if send_button:
                    await send_button.click()
                    await asyncio.sleep(random.uniform(2, 3))
                    
                    # 验证发送是否成功
                    success = await self._verify_message_sent(job_info)
                    if success:
                        self.logger.info(f"✅ 成功发送打招呼语到职位: {job_info['title']} (模板内容已发送)")
                        return True
                    else:
                        self.logger.warning(f"⚠️ 发送按钮点击后未检测到成功标识: {job_info['title']}")
                        return False
                else:
                    # 尝试按回车键发送
                    self.logger.info("未找到发送按钮，尝试按回车键发送")
                    await chat_input.press("Enter")
                    await asyncio.sleep(random.uniform(2, 3))
                    
                    # 验证发送是否成功
                    success = await self._verify_message_sent(job_info)
                    if success:
                        self.logger.info(f"✅ 通过回车键发送打招呼语到职位: {job_info['title']} (模板内容已发送)")
                        return True
                    else:
                        self.logger.warning(f"⚠️ 回车键发送后未检测到成功标识: {job_info['title']}")
                        return False

            except Exception as e:
                self.logger.error(f"填写或发送消息失败: {e}")
                return False

        except Exception as e:
            self.logger.error(f"处理聊天页面失败 {job_info['title']}: {e}")
            return False

    async def _verify_message_sent(self, job_info: Dict[str, str]) -> bool:
        """
        验证消息是否发送成功
        通过检测页面变化、成功提示或URL跳转来判断
        
        Args:
            job_info: 职位信息
            
        Returns:
            bool: 是否发送成功
        """
        try:
            # 等待页面响应
            await asyncio.sleep(2)
            
            # 检查是否有成功提示
            success_indicators = [
                "发送成功",
                "已发送",
                "消息已发送",
                "投递成功",
                "已投递"
            ]
            
            for indicator in success_indicators:
                try:
                    element = await self.page.query_selector(f"text={indicator}")
                    if element and await element.is_visible():
                        self.logger.debug(f"检测到成功提示: {indicator}")
                        return True
                except Exception:
                    continue
            
            # 检查URL是否发生跳转（通常表示操作成功）
            current_url = self.page.url
            if "geek" in current_url or "chat" in current_url or "message" in current_url:
                self.logger.debug(f"检测到页面跳转到聊天页面: {current_url}")
                return True
            
            # 检查输入框是否被清空（通常表示消息已发送）
            try:
                chat_input_selectors = [
                    "textarea[placeholder*='和HR聊聊']",
                    "textarea[placeholder*='打个招呼']",
                    "textarea[placeholder*='聊聊']",
                    ".chat-input textarea",
                    "[contenteditable='true']",
                    "input[type='text']",
                    "textarea"
                ]
                
                for selector in chat_input_selectors:
                    try:
                        input_element = await self.page.query_selector(selector)
                        if input_element:
                            if "contenteditable" in selector or await input_element.get_attribute("contenteditable"):
                                content = await input_element.evaluate("element => element.textContent || element.innerText")
                            else:
                                content = await input_element.input_value()
                            
                            if not content or content.strip() == "":
                                self.logger.debug("检测到输入框已清空，可能表示消息已发送")
                                return True
                            break
                    except Exception:
                        continue
            except Exception as e:
                self.logger.debug(f"检查输入框状态时出错: {e}")
            
            # 如果没有明确的成功标识，等待更长时间再次检查
            await asyncio.sleep(3)
            
            # 再次检查页面URL
            final_url = self.page.url
            if final_url != current_url:
                self.logger.debug(f"检测到页面URL变化: {current_url} -> {final_url}")
                return True
            
            # 默认返回False，表示无法确认发送成功
            self.logger.debug("未检测到明确的发送成功标识")
            return False
            
        except Exception as e:
            self.logger.error(f"验证消息发送状态时出错: {e}")
            return False

    async def _handle_chat_modal(self):
        """
        处理聊天弹窗
        检查是否出现了弹窗式聊天界面，如果有则等待其完全加载
        """
        try:
            # 检查是否有聊天弹窗出现
            modal_selectors = [
                ".dialog-container",
                ".modal-dialog",
                ".chat-dialog",
                ".popup-chat",
                ".chat-popup",
                ".modal-body",
                "[role='dialog']"
            ]

            for selector in modal_selectors:
                try:
                    modal = await self.page.query_selector(selector)
                    if modal and await modal.is_visible():
                        self.logger.info(f"检测到聊天弹窗: {selector}")
                        # 等待弹窗完全加载
                        await asyncio.sleep(random.uniform(2, 4))
                        return True
                except Exception:
                    continue

            return False

        except Exception as e:
            self.logger.debug(f"检查聊天弹窗时出错: {e}")
            return False
    
    async def batch_apply(self, jobs: List[Dict[str, str]]) -> List[Dict[str, Any]]:
        """
        批量投递职位
        
        Args:
            jobs: 职位列表
            
        Returns:
            List[Dict]: 投递结果列表
        """
        results = []
        
        for job in jobs:
            if not self.check_daily_limit():
                break
            
            try:
                success = await self.apply_job(job)
                result = {
                    "job": job,
                    "success": success,
                    "message": "投递成功" if success else "投递失败",
                    "timestamp": datetime.now().isoformat()
                }
                results.append(result)

                # 智能延迟，避免被检测
                await self.delay_manager.smart_delay("boss", job)
                
            except Exception as e:
                result = {
                    "job": job,
                    "success": False,
                    "message": f"投递异常: {e}",
                    "timestamp": datetime.now().isoformat()
                }
                results.append(result)
                self.logger.error(f"批量投递异常: {e}")
        
        return results
    
    async def _scroll_and_load_more(self) -> List[Dict[str, str]]:
        """
        滚动页面并加载更多职位
        
        Returns:
            List[Dict]: 新加载的职位列表
        """
        if not self.page:
            return []
        
        try:
            # 检查当前页面状态
            current_url = self.page.url
            self.logger.info(f"滚动加载时当前URL: {current_url}")
            
            # 如果不在搜索结果页面，可能需要重新搜索
            if "search" not in current_url and "job" not in current_url:
                self.logger.warning("当前不在搜索结果页面，无法滚动加载")
                return []
            
            # 记录滚动前的职位数量 - 使用与search_jobs一致的选择器
            job_card_selectors = [
                ".job-card-wrap",
                ".job-card-box", 
                ".job-list-box .job-card",
                "li[data-jobid]",
                ".job-list li",
                ".job-card"
            ]
            
            initial_jobs = []
            for selector in job_card_selectors:
                cards = await self.page.query_selector_all(selector)
                if cards:
                    initial_jobs = cards
                    break
            
            initial_count = len(initial_jobs)
            
            self.logger.info(f"滚动前职位数量: {initial_count}")
            
            # 如果滚动前就没有职位，可能需要重新搜索
            if initial_count == 0:
                self.logger.warning("滚动前页面上没有职位，可能需要重新搜索")
                return []
            
            # 滚动到页面底部
            await self.page.evaluate("""
                () => {
                    window.scrollTo(0, document.body.scrollHeight);
                }
            """)
            
            # 等待新内容加载
            await asyncio.sleep(3)
            
            # 检查是否有加载更多按钮
            load_more_button = await self.page.query_selector(".load-more, .more-job, [class*='load'], [class*='more']")
            if load_more_button:
                try:
                    await load_more_button.click()
                    await asyncio.sleep(2)
                    self.logger.info("点击了加载更多按钮")
                except Exception as e:
                    self.logger.debug(f"点击加载更多按钮失败: {e}")
            
            # 再次滚动确保加载
            await self.page.evaluate("""
                () => {
                    window.scrollTo(0, document.body.scrollHeight);
                }
            """)
            await asyncio.sleep(2)
            
            # 获取滚动后的职位数量 - 使用相同的选择器
            final_jobs = []
            for selector in job_card_selectors:
                cards = await self.page.query_selector_all(selector)
                if cards:
                    final_jobs = cards
                    break
            
            final_count = len(final_jobs)
            
            self.logger.info(f"滚动后职位数量: {final_count}")
            
            # 如果没有新职位加载，返回空列表
            if final_count <= initial_count:
                self.logger.info("滚动后未发现新职位")
                return []
            
            # 提取新加载的职位信息
            new_jobs_elements = final_jobs[initial_count:]
            new_jobs = []
            
            for job_element in new_jobs_elements:
                try:
                    job_info = await self._extract_job_info_from_element(job_element)
                    if job_info:
                        # 使用筛选器过滤职位
                        if self.job_filter.filter_job(job_info):
                            new_jobs.append(job_info)
                except Exception as e:
                    self.logger.debug(f"提取职位信息失败: {e}")
                    continue
            
            self.logger.info(f"滚动加载到 {len(new_jobs)} 个符合条件的新职位")
            return new_jobs
            
        except Exception as e:
            self.logger.error(f"滚动加载职位失败: {e}")
            return []
    
    async def _extract_job_info_from_element(self, job_element) -> Optional[Dict[str, str]]:
        """
        从职位元素中提取职位信息
        
        Args:
            job_element: 职位DOM元素
            
        Returns:
            Optional[Dict]: 职位信息字典
        """
        try:
            # 提取职位标题
            title_element = await job_element.query_selector(".job-title, .job-name, [class*='title'], [class*='name']")
            title = await title_element.inner_text() if title_element else "未知职位"
            
            # 提取公司名称
            company_element = await job_element.query_selector(".company-name, .company, [class*='company']")
            company = await company_element.inner_text() if company_element else "未知公司"
            
            # 提取薪资信息
            salary_element = await job_element.query_selector(".salary, .pay, [class*='salary'], [class*='pay']")
            salary = await salary_element.inner_text() if salary_element else "面议"
            
            # 提取地点信息
            location_element = await job_element.query_selector(".job-area, .location, [class*='area'], [class*='location']")
            location = await location_element.inner_text() if location_element else "未知地点"
            
            # 提取职位链接
            link_element = await job_element.query_selector("a[href], .job-card-left a")
            if link_element:
                href = await link_element.get_attribute("href")
                url = f"{self.config['base_url']}{href}" if href and href.startswith('/') else href
            else:
                url = ""
            
            # 提取职位描述（如果有）
            desc_element = await job_element.query_selector(".job-desc, .description, [class*='desc']")
            description = await desc_element.inner_text() if desc_element else ""
            
            job_info = {
                "title": title.strip(),
                "company": company.strip(),
                "salary": salary.strip(),
                "location": location.strip(),
                "url": url,
                "description": description.strip(),
                "platform": "boss"
            }
            
            return job_info
            
        except Exception as e:
            self.logger.debug(f"提取职位信息失败: {e}")
            return None
    
    async def get_applied_jobs_count(self) -> int:
        """
        获取今日已投递职位数量
        
        Returns:
            int: 已投递数量
        """
        # 这里可以通过访问个人中心获取实际的投递记录
        # 目前返回内存中的计数
        return self.applied_today
    
    def check_daily_limit(self) -> bool:
        """
        检查是否达到每日投递限制
        
        Returns:
            bool: 是否可以继续投递
        """
        max_applications = self.config.get("max_applications_per_day", 50)
        return self.applied_today < max_applications
    
    async def get_profile_completion(self) -> Dict[str, Any]:
        """
        获取个人资料完善度
        
        Returns:
            Dict: 资料完善度信息
        """
        try:
            # 访问个人中心
            profile_url = f"{self.config['base_url']}/web/geek/profile"
            await self.page.goto(profile_url, wait_until="networkidle")
            await asyncio.sleep(2)
            
            # 实际检查个人资料完善度
            try:
                # 检查个人资料页面元素
                profile_elements = await self.page.query_selector_all(".profile-section")
                completion_rate = min(len(profile_elements) * 20, 100)  # 基于实际页面元素计算

                missing_items = []
                suggestions = []

                # 检查工作经历
                work_experience = await self.page.query_selector(".work-experience")
                if not work_experience:
                    missing_items.append("工作经历详情")
                    suggestions.append("完善工作经历可提高投递成功率")

                # 检查项目经验
                project_experience = await self.page.query_selector(".project-experience")
                if not project_experience:
                    missing_items.append("项目经验")
                    suggestions.append("添加项目经验展示专业能力")

                return {
                    "completion_rate": completion_rate,
                    "missing_items": missing_items,
                    "suggestions": suggestions
                }

            except Exception as e:
                self.logger.warning(f"获取资料完善度失败: {e}")
                # 返回基础信息而非模拟数据
                return {
                    "completion_rate": 0,
                    "missing_items": ["无法获取资料信息"],
                    "suggestions": ["请检查网络连接和登录状态"]
                }
            
        except Exception as e:
            self.logger.error(f"获取资料完善度失败: {e}")
            return {"completion_rate": 0, "missing_items": [], "suggestions": []}
    
    async def _extract_hr_activity_time(self) -> Optional[str]:
        """
        从职位详情页提取HR活跃时间信息
        
        Returns:
            Optional[str]: HR活跃时间信息，如"今日活跃"、"3天内活跃"等，如果未找到则返回None
        """
        try:
            # 等待页面加载完成
            await asyncio.sleep(1)
            
            # 多种可能的HR活跃时间选择器
            hr_activity_selectors = [
                # 基于实际页面结构发现的精确选择器
                "span.boss-active-time",  # 最精确的HR活跃时间选择器
                ".boss-active-time",  # 活跃时间的class选择器
                "[class*='boss-active-time']",  # 包含boss-active-time的class
                
                # 基于页面快照中观察到的结构
                "h2:has-text('活跃')",  # 包含"活跃"文本的h2标题
                "[class*='boss-info'] h2",  # HR信息区域的h2标题
                "[class*='recruiter'] h2",  # 招聘者信息区域
                "h2[class*='name']",  # 姓名相关的h2标题
                
                # 通用选择器
                "*:has-text('今日活跃')",
                "*:has-text('昨日活跃')",
                "*:has-text('3天内活跃')",
                "*:has-text('本周活跃')",
                "*:has-text('活跃')",
                
                # CSS选择器方式
                "[class*='active']",
                "[class*='time']",
                "[class*='status']"
            ]
            
            # 尝试使用JavaScript直接搜索包含活跃时间的文本
            hr_activity_text = await self.page.evaluate("""
                () => {
                    // 首先尝试精确的boss-active-time选择器
                    const bossActiveTimeElements = document.querySelectorAll('.boss-active-time, span.boss-active-time, [class*="boss-active-time"]');
                    if (bossActiveTimeElements.length > 0) {
                        for (const element of bossActiveTimeElements) {
                            const text = element.textContent?.trim();
                            if (text && text.includes('活跃')) {
                                console.log('通过boss-active-time选择器找到HR活跃时间:', text);
                                return text;
                            }
                        }
                    }
                    
                    // 搜索包含活跃时间关键词的文本节点
                    const activityKeywords = ['刚刚活跃', '今日活跃', '昨日活跃', '3天内活跃', '本周活跃', '活跃'];
                    
                    // 遍历所有文本节点
                    const walker = document.createTreeWalker(
                        document.body,
                        NodeFilter.SHOW_TEXT,
                        null,
                        false
                    );
                    
                    let node;
                    while (node = walker.nextNode()) {
                        const text = node.textContent.trim();
                        for (const keyword of activityKeywords) {
                            if (text.includes(keyword)) {
                                // 获取父元素的完整文本内容
                                const parentText = node.parentElement?.textContent?.trim();
                                console.log('通过文本节点找到HR活跃时间:', parentText || text);
                                if (parentText) {
                                    return parentText;
                                }
                                return text;
                            }
                        }
                    }
                    
                    // 如果没有找到，尝试查找heading元素
                    const headings = document.querySelectorAll('h1, h2, h3, h4, h5, h6');
                    for (const heading of headings) {
                        const text = heading.textContent.trim();
                        for (const keyword of activityKeywords) {
                            if (text.includes(keyword)) {
                                console.log('通过heading元素找到HR活跃时间:', text);
                                return text;
                            }
                        }
                    }
                    
                    console.log('未找到HR活跃时间信息');
                    return null;
                }
            """)
            
            if hr_activity_text:
                # 提取活跃时间信息
                activity_info = self._parse_activity_time(hr_activity_text)
                if activity_info:
                    self.logger.debug(f"成功提取HR活跃时间: {activity_info}")
                    return activity_info
            
            # 如果JavaScript方法失败，尝试使用选择器
            for selector in hr_activity_selectors:
                try:
                    elements = await self.page.query_selector_all(selector)
                    for element in elements:
                        if element:
                            text = await element.inner_text()
                            if text and ('活跃' in text):
                                activity_info = self._parse_activity_time(text)
                                if activity_info:
                                    self.logger.debug(f"通过选择器 {selector} 提取HR活跃时间: {activity_info}")
                                    return activity_info
                except Exception as e:
                    self.logger.debug(f"选择器 {selector} 查找失败: {e}")
                    continue
            
            self.logger.debug("未找到HR活跃时间信息")
            return None
            
        except Exception as e:
            self.logger.error(f"提取HR活跃时间失败: {e}")
            return None
    
    def _parse_activity_time(self, text: str) -> Optional[str]:
        """
        解析活跃时间文本，提取标准化的活跃时间信息
        
        Args:
            text: 包含活跃时间的原始文本
            
        Returns:
            Optional[str]: 标准化的活跃时间信息
        """
        if not text:
            return None
            
        text = text.strip()
        
        # 活跃时间关键词映射（按优先级排序，最活跃的在前）
        activity_patterns = {
            '刚刚活跃': '刚刚活跃',  # 最高优先级
            '今日活跃': '今日活跃',
            '昨日活跃': '昨日活跃', 
            '1天内活跃': '今日活跃',
            '2天内活跃': '2天内活跃',
            '3天内活跃': '3天内活跃',
            '4天内活跃': '4天内活跃',
            '5天内活跃': '5天内活跃',
            '6天内活跃': '6天内活跃',
            '7天内活跃': '本周活跃',
            '本周活跃': '本周活跃'
        }
        
        # 检查是否包含活跃时间关键词
        for pattern, standard_time in activity_patterns.items():
            if pattern in text:
                return standard_time
        
        # 如果只包含"活跃"但没有具体时间，返回通用活跃状态
        if '活跃' in text:
            return '活跃'
            
        return None
