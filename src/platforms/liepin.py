"""
猎聘平台自动投递模块
"""
import asyncio
import random
import logging
from datetime import datetime
from typing import List, Dict, Optional, Any
from urllib.parse import quote
from playwright.async_api import async_playwright, Browser, Page, TimeoutError
from ..core.login_manager import LoginManager
from ..core.delay_manager import DelayManager
from ..core.job_filter import JobFilter


class LiepinSubmitter:
    """猎聘投递器"""
    
    def __init__(self, config: Dict[str, Any], account: Dict[str, str]):
        """
        初始化猎聘投递器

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
        # 将搜索关键词传递给筛选器
        filter_config = config.get("filter_config", {})
        filter_config["search_keywords"] = config.get("search_keywords", ["测试工程师"])
        self.job_filter = JobFilter(filter_config)

        # 🔧 新增：职位索引管理系统
        self.current_job_index = 0  # 当前投递的职位索引
        self.start_page = config.get("start_page", 1)  # 起始页码（支持用户自定义）
        self.current_page_number = self.start_page  # 当前页码（从起始页码开始）
        self.applied_job_ids = set()  # 已投递的职位ID集合
        self.applied_jobs_file = "data/applied_liepin_jobs.txt"  # 持久化文件
        self._load_applied_jobs()  # 加载已投递的职位记录
        
        # 验证必要配置
        self._validate_config()

    def _load_applied_jobs(self):
        """加载已投递的职位记录"""
        try:
            import os
            os.makedirs("data", exist_ok=True)

            if os.path.exists(self.applied_jobs_file):
                with open(self.applied_jobs_file, 'r', encoding='utf-8') as f:
                    for line in f:
                        job_id = line.strip()
                        if job_id:
                            self.applied_job_ids.add(job_id)
                self.logger.info(f"猎聘加载已投递职位记录: {len(self.applied_job_ids)} 个")
            else:
                self.logger.info("猎聘首次运行，创建新的投递记录文件")
        except Exception as e:
            self.logger.warning(f"猎聘加载投递记录失败: {e}")

    def _save_applied_job(self, job_id: str):
        """保存已投递的职位ID"""
        try:
            self.applied_job_ids.add(job_id)
            with open(self.applied_jobs_file, 'a', encoding='utf-8') as f:
                f.write(f"{job_id}\n")
            self.logger.debug(f"猎聘保存投递记录: {job_id}")
        except Exception as e:
            self.logger.warning(f"猎聘保存投递记录失败: {e}")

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
                    '--disable-features=VizDisplayCompositor',
                    '--disable-dev-shm-usage',
                    '--disable-extensions',
                    '--no-first-run',
                    '--disable-default-apps',
                    '--disable-background-timer-throttling',
                    '--disable-backgrounding-occluded-windows',
                    '--disable-renderer-backgrounding'
                ]
            )

            # 创建新页面并设置用户代理
            self.page = await self.browser.new_page(
                user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                          '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
            )

            # 设置视口
            await self.page.set_viewport_size({"width": 1920, "height": 1080})

            # 增强反检测措施
            await self.page.add_init_script("""
                // 移除webdriver标识
                Object.defineProperty(navigator, 'webdriver', {
                    get: () => undefined,
                });

                // 伪装chrome对象
                window.chrome = {
                    runtime: {},
                };

                // 伪装权限API
                const originalQuery = window.navigator.permissions.query;
                window.navigator.permissions.query = (parameters) => (
                    parameters.name === 'notifications' ?
                        Promise.resolve({ state: Notification.permission }) :
                        originalQuery(parameters)
                );

                // 伪装插件
                Object.defineProperty(navigator, 'plugins', {
                    get: () => [1, 2, 3, 4, 5],
                });

                // 伪装语言
                Object.defineProperty(navigator, 'languages', {
                    get: () => ['zh-CN', 'zh', 'en'],
                });
            """)
            
            self.logger.info("猎聘浏览器初始化成功")
            
        except Exception as e:
            self.logger.error(f"猎聘浏览器初始化失败: {e}")
            raise
    
    async def close_browser(self):
        """关闭浏览器"""
        try:
            if self.page:
                await self.page.close()
            if self.browser:
                await self.browser.close()
            self.logger.info("猎聘浏览器已关闭")
        except Exception as e:
            self.logger.error(f"关闭猎聘浏览器失败: {e}")
    
    async def login(self) -> bool:
        """
        登录猎聘（支持Cookie复用和手动登录）

        Returns:
            bool: 登录是否成功
        """
        if not self.page:
            raise Exception("浏览器未初始化")

        try:
            # 使用登录管理器确保登录状态
            login_success = await self.login_manager.ensure_login(
                page=self.page,
                platform="liepin",
                login_url=self.config["login_url"],
                base_url=self.config["base_url"]
            )

            if login_success:
                self.logger.info("猎聘登录成功")
                return True
            else:
                self.logger.error("猎聘登录失败")
                return False

        except Exception as e:
            self.logger.error(f"猎聘登录过程中出现错误: {e}")
            return False
    
    async def handle_verification_code(self) -> bool:
        """
        处理验证码
        
        Returns:
            bool: 验证码处理是否成功
        """
        try:
            # 检查是否有验证码
            captcha_selectors = [
                ".captcha-container",
                ".verification-code",
                ".slider-captcha",
                ".geetest_holder"
            ]
            
            for selector in captcha_selectors:
                captcha_element = await self.page.query_selector(selector)
                if captcha_element:
                    self.logger.info("检测到验证码，需要手动处理")
                    # 这里可以添加自动处理验证码的逻辑
                    # 目前暂停等待手动处理
                    await asyncio.sleep(10)
                    return True
            
            return True
            
        except Exception as e:
            self.logger.error(f"处理验证码失败: {e}")
            return False
    
    async def get_next_job_from_current_page(self) -> Dict[str, str]:
        """
        从当前页面获取下一个未投递的职位

        Returns:
            Dict: 职位信息，如果没有更多职位则返回None
        """
        if not self.page:
            raise Exception("浏览器未初始化")

        try:
            # 获取当前页面所有职位
            job_cards = await self.page.query_selector_all('.job-card-pc-container')

            if not job_cards:
                self.logger.warning("当前页面没有找到职位卡片")
                return None

            # 从当前索引开始查找未投递的职位
            while self.current_job_index < len(job_cards):
                card = job_cards[self.current_job_index]

                try:
                    # 提取职位信息
                    title_element = await card.query_selector('.job-title-box .ellipsis-1')
                    link_element = await card.query_selector('a[data-nick="job-detail-job-info"]')
                    company_element = await card.query_selector('.company-name')

                    if not title_element or not link_element:
                        self.current_job_index += 1
                        continue

                    title = await title_element.inner_text()
                    url = await link_element.get_attribute('href')
                    company = await company_element.inner_text() if company_element else "待获取"

                    # 从URL中提取职位ID
                    job_id = None
                    if url:
                        import re
                        match = re.search(r'job/(\d+)\.shtml', url)
                        if match:
                            job_id = match.group(1)

                    # 检查是否已投递过
                    if job_id and job_id in self.applied_job_ids:
                        self.logger.debug(f"职位 {title} (ID: {job_id}) 已投递过，跳过")
                        self.current_job_index += 1
                        continue

                    # 构建职位信息
                    job_info = {
                        "title": title.strip(),
                        "company": company.strip(),
                        "url": url,
                        "job_id": job_id,
                        "page_index": self.current_job_index,
                        "page_number": self.current_page_number
                    }

                    self.logger.info(f"猎聘获取职位: {title} (索引: {self.current_job_index}, 页码: {self.current_page_number})")
                    return job_info

                except Exception as e:
                    self.logger.warning(f"解析职位信息失败 (索引: {self.current_job_index}): {e}")
                    self.current_job_index += 1
                    continue

            # 当前页面所有职位都处理完了
            self.logger.info(f"当前页面 {self.current_page_number} 所有职位已处理完成")
            return None

        except Exception as e:
            self.logger.error(f"获取职位信息失败: {e}")
            return None

    async def go_to_next_page(self) -> bool:
        """
        翻到下一页

        Returns:
            bool: 是否成功翻页
        """
        try:
            # 查找下一页按钮
            next_button = await self.page.query_selector('.ant-pagination-next')

            if not next_button:
                self.logger.warning("未找到下一页按钮")
                return False

            # 检查按钮是否可用
            is_disabled = await next_button.get_attribute('class')
            if 'ant-pagination-disabled' in (is_disabled or ''):
                self.logger.info("已到达最后一页")
                return False

            # 点击下一页
            await next_button.click()
            await asyncio.sleep(random.uniform(3, 5))

            # 等待新页面加载
            await self.page.wait_for_selector('.job-card-pc-container', timeout=10000)

            # 更新页码和重置索引
            self.current_page_number += 1
            self.current_job_index = 0

            self.logger.info(f"成功翻到第 {self.current_page_number} 页")
            return True

        except Exception as e:
            self.logger.error(f"翻页失败: {e}")
            return False

    async def search_jobs(self, keyword: str, location: str) -> List[Dict[str, str]]:
        """
        🔧 重构：索引化职位搜索

        Args:
            keyword: 搜索关键词
            location: 工作地点

        Returns:
            List[Dict]: 单个职位列表（索引化返回）
        """
        if not self.page:
            raise Exception("浏览器未初始化")

        try:
            # 如果是第一次搜索或需要重新搜索，导航到搜索页面
            current_url = self.page.url
            if not current_url or 'zhaopin' not in current_url or self.current_job_index == 0:
                encoded_keyword = quote(keyword)
                # 🔧 修复：使用起始页码构建搜索URL（注意：currentPage从0开始，所以要减1）
                start_page_index = max(0, self.start_page - 1)
                search_url = f"{self.config['base_url']}/zhaopin/?city=410&dq=410&pubTime=&currentPage={start_page_index}&pageSize=40&key={encoded_keyword}&suggestTag=&workYearCode=1&compId=&compName=&compTag=&industry=H01$H01&salaryCode=&jobKind=&compScale=&compKind=&compStage=&eduLevel=040&otherCity=&ckId=w5zku9qzdemoxpcjiy7euqtg4hxg2wsb&scene=condition&skId=lrnkj6u44tsdqt0o7wbi391atywomrfa&fkId=w5zku9qzdemoxpcjiy7euqtg4hxg2wsb&sfrom=search_job_pc&suggestId="

                await self.page.goto(search_url, wait_until="load", timeout=60000)
                await asyncio.sleep(random.uniform(3, 5))

                # 等待职位列表加载
                await self.page.wait_for_selector('.job-card-pc-container', timeout=10000)

                # 重置索引，但保持起始页码
                self.current_job_index = 0
                self.current_page_number = self.start_page

                self.logger.info(f"猎聘搜索页面加载完成，关键词: {keyword}，起始页码: {self.start_page}")

            # 尝试获取下一个职位
            job = await self.get_next_job_from_current_page()

            if job:
                # 使用职位筛选器过滤
                filtered_jobs = self.job_filter.get_filtered_jobs([job])
                if filtered_jobs:
                    self.logger.info(f"猎聘找到符合条件的职位: {job['title']}")
                    return filtered_jobs
                else:
                    self.logger.debug(f"职位 {job['title']} 不符合筛选条件，跳过")
                    self.current_job_index += 1
                    return []
            else:
                # 当前页面没有更多职位，尝试翻页
                if await self.go_to_next_page():
                    self.logger.info(f"已翻到第 {self.current_page_number} 页，立即获取新页面职位")
                    # 🔧 修复：翻页后立即尝试获取新页面的第一个职位
                    new_job = await self.get_next_job_from_current_page()
                    if new_job:
                        # 使用职位筛选器过滤
                        filtered_jobs = self.job_filter.get_filtered_jobs([new_job])
                        if filtered_jobs:
                            self.logger.info(f"猎聘翻页后找到符合条件的职位: {new_job['title']}")
                            return filtered_jobs
                        else:
                            self.logger.debug(f"翻页后职位 {new_job['title']} 不符合筛选条件，跳过")
                            self.current_job_index += 1
                            return []
                    else:
                        self.logger.warning(f"翻页到第 {self.current_page_number} 页后未找到职位")
                        return []
                else:
                    self.logger.info("所有页面都已搜索完成")
                    return []

        except Exception as e:
            self.logger.error(f"猎聘搜索职位失败: {e}")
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

        try:
            # 检查每日限制
            if not self.check_daily_limit():
                self.logger.warning("猎聘已达到每日投递限制")
                return False

            # 🔧 修复：猎聘平台的投递按钮在职位详情页，需要先导航到详情页
            # 使用职位URL导航到详情页
            job_url = job_info.get('url')
            if not job_url:
                self.logger.error(f"猎聘职位 {job_info['title']} 缺少URL信息")
                return False

            self.logger.info(f"猎聘导航到职位详情页: {job_info['title']} - {job_url}")
            await self.page.goto(job_url, wait_until="load", timeout=30000)
            await asyncio.sleep(random.uniform(2, 4))  # 等待页面加载

            # 🔧 修复：在职位详情页查找"聊一聊"按钮
            # 使用更精确的按钮选择器（基于Playwright MCP测试结果）
            apply_button_selector = 'button[data-selector="chat-chat"]'

            try:
                # 1. 检查页面状态和登录状态
                await asyncio.sleep(random.uniform(2, 4))  # 模拟真实用户浏览

                # 检查是否有登录按钮（表示未登录）
                login_button = await self.page.query_selector("text=登录/注册")
                if login_button:
                    self.logger.warning("猎聘检测到未登录状态，尝试重新登录")
                    login_success = await self.login()
                    if not login_success:
                        self.logger.error("猎聘重新登录失败")
                        return False

                    # 重新导航到职位详情页
                    await asyncio.sleep(3)
                    await self.page.goto(job_url, wait_until="load", timeout=30000)
                    await asyncio.sleep(random.uniform(3, 5))

                # 2. 模拟真实用户行为：滚动页面，让按钮进入视口
                await self.page.evaluate("window.scrollTo(0, 500)")
                await asyncio.sleep(random.uniform(2, 4))  # 增加等待时间

                # 3. 查找投递按钮
                self.logger.debug(f"猎聘在详情页查找投递按钮: {apply_button_selector}")

                # 等待页面完全加载
                await asyncio.sleep(3)

                # 查找聊一聊按钮
                apply_button = await self.page.query_selector(apply_button_selector)

                if not apply_button:
                    self.logger.warning("猎聘详情页未找到'聊一聊'按钮")
                    return False

                # 检查按钮是否可见
                button_visible = await self.page.evaluate("""
                    (selector) => {
                        const button = document.querySelector(selector);
                        if (!button) return false;
                        const rect = button.getBoundingClientRect();
                        return rect.width > 0 && rect.height > 0;
                    }
                """, apply_button_selector)

                if not button_visible:
                    self.logger.warning("猎聘投递按钮存在但不可见，可能被反爬虫机制隐藏")
                    # 尝试强制显示按钮
                    await self.page.evaluate("""
                        (selector) => {
                            const button = document.querySelector(selector);
                            if (button) {
                                button.style.display = 'inline-block';
                                button.style.visibility = 'visible';
                                button.style.opacity = '1';
                            }
                        }
                    """, apply_button_selector)
                    await asyncio.sleep(1)

                self.logger.info(f"猎聘找到投递按钮: 聊一聊")

            except Exception as e:
                self.logger.error(f"猎聘查找投递按钮失败: {e}")
                return False

            try:
                if apply_button:
                    # 检查按钮文本
                    button_text = await apply_button.inner_text()

                    if "继续聊" in button_text:
                        self.logger.info(f"猎聘职位 {job_info['title']} 已有沟通记录，但根据用户要求强制投递")
                        # 不返回False，继续投递流程

                    # 点击"聊一聊"按钮
                    self.logger.info(f"猎聘点击投递按钮: {button_text}")

                    # 尝试多种点击方式
                    try:
                        # 方式1：普通点击
                        await apply_button.click()
                    except Exception as e:
                        self.logger.warning(f"普通点击失败，尝试JavaScript点击: {e}")
                        # 方式2：JavaScript强制点击
                        await self.page.evaluate("""
                            (selector) => {
                                const button = document.querySelector(selector);
                                if (button) {
                                    button.click();
                                }
                            }
                        """, apply_button_selector)

                    await asyncio.sleep(random.uniform(2, 4))

                    # 处理聊天弹窗
                    success = await self._handle_chat_dialog(job_info)

                    if success:
                        self.applied_today += 1
                        self.logger.info(f"猎聘成功投递职位: {job_info['title']} - {job_info['company']}")

                        # 🔧 新增：保存已投递的职位记录
                        if job_info.get('job_id'):
                            self._save_applied_job(job_info['job_id'])

                        # 🔧 新增：更新索引，准备投递下一个职位
                        self.current_job_index += 1

                        # 投递成功后返回职位列表页面，以便后续投递
                        try:
                            await asyncio.sleep(2)  # 等待投递完成
                            # 返回搜索结果页面而不是刷新当前详情页
                            await self.page.go_back()
                            await asyncio.sleep(3)  # 等待页面加载完成
                            self.logger.debug("猎聘投递成功后已返回列表页")
                        except Exception as e:
                            self.logger.warning(f"猎聘投递后返回列表页失败: {e}")

                        return True
                    else:
                        return False
                else:
                    self.logger.warning(f"猎聘未找到聊一聊按钮: {job_info['title']}")
                    return False

            except TimeoutError:
                self.logger.warning(f"猎聘聊一聊按钮加载超时: {job_info['title']}")
                return False
                
        except Exception as e:
            self.logger.error(f"猎聘投递职位失败 {job_info['title']}: {e}")
            return False
    
    async def _handle_chat_dialog(self, job_info: Dict[str, str]) -> bool:
        """
        处理聊天弹窗，发送打招呼语

        Args:
            job_info: 职位信息

        Returns:
            bool: 是否成功发送消息
        """
        try:
            # 等待弹窗加载
            await asyncio.sleep(random.uniform(2, 3))

            # 首先检查是否弹出了登录弹窗
            login_modal_selector = ".ant-modal.pc-login-pop-container"
            try:
                login_modal = await self.page.query_selector(login_modal_selector)
                if login_modal:
                    self.logger.warning(f"猎聘弹出登录窗口，需要重新登录: {job_info['title']}")

                    # 关闭登录弹窗
                    close_button = await self.page.query_selector(".top-close-icon")
                    if close_button:
                        await close_button.click()
                        await asyncio.sleep(1)

                    # 触发重新登录
                    self.logger.info("猎聘检测到登录状态失效，尝试重新登录")
                    login_success = await self.login()
                    if not login_success:
                        self.logger.error("猎聘重新登录失败")
                        return False

                    # 重新点击投递按钮
                    self.logger.info("猎聘重新登录成功，重新尝试投递")
                    return await self.apply_job(job_info)

            except Exception as e:
                self.logger.debug(f"检查登录弹窗时出错: {e}")

            # 检查是否弹出了聊天弹窗
            chat_input_selector = self.config["selectors"]["chat_input"]

            try:
                await self.page.wait_for_selector(chat_input_selector, timeout=10000)
            except TimeoutError:
                self.logger.warning(f"猎聘聊天弹窗加载超时: {job_info['title']}")
                return False

            # 获取打招呼语模板（从resume配置中获取）
            resume_config = self.config.get("resume", {})
            cover_letter = resume_config.get("cover_letter_template",
                "您好，我对这个职位很感兴趣，希望能有机会详细了解一下职位要求。")

            # 调试信息：显示实际要发送的内容
            self.logger.debug(f"猎聘准备发送的打招呼语内容: {cover_letter[:50]}...")
            self.logger.debug(f"猎聘打招呼语完整长度: {len(cover_letter)} 字符")

            # 填写聊天输入框
            chat_input = await self.page.query_selector(chat_input_selector)
            if chat_input:
                await chat_input.fill(cover_letter)
                await asyncio.sleep(random.uniform(1, 2))

                # 验证输入框内容
                try:
                    actual_content = await chat_input.input_value()
                    self.logger.debug(f"猎聘输入框实际内容: {actual_content[:50]}...")
                except Exception as e:
                    self.logger.debug(f"猎聘无法验证输入框内容: {e}")

                # 点击发送按钮
                send_button_selector = self.config["selectors"]["send_button"]
                send_button = await self.page.query_selector(send_button_selector)

                if send_button:
                    await send_button.click()
                    await asyncio.sleep(random.uniform(1, 2))
                    self.logger.info(f"猎聘成功发送打招呼语到职位: {job_info['title']} (模板内容已发送)")
                    return True
                else:
                    self.logger.warning(f"猎聘未找到发送按钮: {job_info['title']}")
                    return False
            else:
                self.logger.warning(f"猎聘未找到聊天输入框: {job_info['title']}")
                return False

        except Exception as e:
            self.logger.error(f"猎聘处理聊天弹窗失败 {job_info['title']}: {e}")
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
                await self.delay_manager.smart_delay("liepin", job)
                
            except Exception as e:
                result = {
                    "job": job,
                    "success": False,
                    "message": f"投递异常: {e}",
                    "timestamp": datetime.now().isoformat()
                }
                results.append(result)
                self.logger.error(f"猎聘批量投递异常: {e}")
        
        return results
    
    async def get_applied_jobs_count(self) -> int:
        """
        获取今日已投递职位数量
        
        Returns:
            int: 已投递数量
        """
        return self.applied_today
    
    def check_daily_limit(self) -> bool:
        """
        检查是否达到每日投递限制
        
        Returns:
            bool: 是否可以继续投递
        """
        max_applications = self.config.get("max_applications_per_day", 50)
        return self.applied_today < max_applications
