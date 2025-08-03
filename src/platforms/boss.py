"""
Boss直聘平台自动投递模块
"""
import asyncio
import random
import logging
import time
from datetime import datetime
from typing import List, Dict, Optional, Any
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
        self.logger = logging.getLogger(__name__)
        self.login_manager = LoginManager()
        self.delay_manager = DelayManager(config.get("delay_config", {}))
        self.job_filter = JobFilter(config.get("filter_config", {}))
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
                    '--disable-features=VizDisplayCompositor'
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
        检查登录状态

        Returns:
            bool: 是否已登录
        """
        if not self.page:
            return False

        try:
            # 访问主页检查登录状态
            await self.page.goto(self.config["base_url"], wait_until="load", timeout=30000)
            await asyncio.sleep(2)

            # 检查是否存在登录相关的元素
            current_url = self.page.url
            page_text = await self.page.evaluate("document.body.textContent")

            # 如果URL包含passport或者页面包含登录相关文字，说明未登录
            if "passport" in current_url or "登录" in page_text:
                return False

            # 检查是否有用户相关的元素（简单检查）
            user_elements = await self.page.query_selector_all(".user-info, .avatar, .user-name, .geek-name")
            if user_elements:
                return True

            return False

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

    async def search_jobs(self, keyword: str, location: str) -> List[Dict[str, str]]:
        """
        搜索职位

        Args:
            keyword: 搜索关键词
            location: 工作地点

        Returns:
            List[Dict]: 职位列表
        """
        if not self.page:
            raise Exception("浏览器未初始化")

        jobs = []

        try:
            # 直接访问搜索结果页面（登录后的特定URL）
            # 使用包含职位类型筛选的URL，这样职位列表右侧会有沟通按钮
            search_url = f"{self.config['base_url']}/web/geek/jobs?city=100010000&position=100301,100309,100302,100303,100305&experience=102,103,104&degree=203&query={keyword}"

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

            for i, card in enumerate(job_cards[:15]):  # 限制处理15个职位卡片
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

                    job_info = {
                        "title": job_info_raw['title'],
                        "company": job_info_raw['company'] or "未知公司",
                        "salary": job_info_raw['salary'] or "薪资面议",
                        "location": job_info_raw['location'] or location,
                        "url": detail_url,  # 使用职位详情页URL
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
            self.logger.info(f"Boss直聘筛选后剩余 {len(filtered_jobs)} 个软件测试相关职位")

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
        导航到职位详情页

        Args:
            job_info: 职位信息

        Returns:
            bool: 导航是否成功
        """
        try:
            await self.page.goto(job_info["url"], wait_until="load", timeout=60000)
            await asyncio.sleep(random.uniform(2, 4))
            return True
        except TimeoutError:
            self.logger.warning(f"职位详情页加载超时，尝试降级策略: {job_info['title']}")
            try:
                await self.page.goto(job_info["url"], wait_until="domcontentloaded", timeout=60000)
                await asyncio.sleep(random.uniform(4, 6))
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
                    return True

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
                        return True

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

            # 尝试多种可能的聊天输入框选择器
            chat_input_selectors = [
                "#chat-input",
                ".chat-input",
                "[contenteditable='true']",
                "textarea[placeholder*='请输入']",
                "div[contenteditable='true']",
                ".input-area textarea",
                ".message-input",
                "[data-selector='chat-input']"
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

                # 尝试多种可能的发送按钮选择器
                send_button_selectors = [
                    ".btn-send",
                    ".send-btn",
                    "button[type='submit']",
                    ".chat-send",
                    "[data-selector='send']",
                    "button:has-text('发送')",
                    "button:has-text('发 送')",
                    ".message-send-btn"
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
                    self.logger.info(f"成功发送打招呼语到职位: {job_info['title']} (模板内容已发送)")
                    return True
                else:
                    # 尝试按回车键发送
                    self.logger.info("未找到发送按钮，尝试按回车键发送")
                    await chat_input.press("Enter")
                    await asyncio.sleep(random.uniform(2, 3))
                    self.logger.info(f"通过回车键发送打招呼语到职位: {job_info['title']} (模板内容已发送)")
                    return True

            except Exception as e:
                self.logger.error(f"填写或发送消息失败: {e}")
                return False

        except Exception as e:
            self.logger.error(f"处理聊天页面失败 {job_info['title']}: {e}")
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
