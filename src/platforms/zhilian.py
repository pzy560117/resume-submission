"""
智联招聘平台自动投递模块
"""
import asyncio
import random
import logging
import time
from datetime import datetime
from typing import List, Dict, Optional, Any
from urllib.parse import quote
from playwright.async_api import async_playwright, Browser, Page, TimeoutError
from ..core.login_manager import LoginManager
from ..core.delay_manager import DelayManager
from ..core.job_filter import JobFilter
from ..core.performance_monitor import PerformanceMonitor


class ZhilianSubmitter:
    """智联招聘投递器"""
    
    def __init__(self, config: Dict[str, Any], account: Dict[str, str]):
        """
        初始化智联招聘投递器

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
    
    async def init_browser(self):
        """初始化浏览器"""
        try:
            playwright = await async_playwright().start()
            self.browser = await playwright.chromium.launch(
                headless=self.config.get("headless", False),
                args=['--no-sandbox', '--disable-setuid-sandbox']
            )
            
            # 创建浏览器上下文
            context = await self.browser.new_context(
                viewport={'width': 1920, 'height': 1080},
                user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
            )
            
            self.page = await context.new_page()
            self.logger.info("智联招聘浏览器初始化成功")
            
        except Exception as e:
            self.logger.error(f"浏览器初始化失败: {e}")
            raise
    
    async def login(self) -> bool:
        """
        登录智联招聘
        
        Returns:
            bool: 登录是否成功
        """
        if not self.page:
            raise Exception("浏览器未初始化")
        
        try:
            # 尝试加载已保存的登录状态
            if await self.login_manager.load_login_state(self.page, "zhilian"):
                self.logger.info("智联招聘已保存登录状态加载成功")
                return True
            
            # 手动登录引导
            await self.manual_login_guide()
            
            # 保存登录状态
            await self.login_manager.save_login_state(self.page, "zhilian")
            self.logger.info("智联招聘登录成功，状态已保存")
            return True
            
        except Exception as e:
            self.logger.error(f"智联招聘登录失败: {e}")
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
            print("1. 选择登录方式（手机号/邮箱登录）")
            print("2. 输入用户名和密码")
            print("3. 完成登录后，系统会自动保存登录状态")
            print("4. 登录完成后请在控制台输入 'done' 确认")

            # 等待用户确认登录完成
            while True:
                user_input = input("登录完成后请输入 'done': ").strip().lower()
                if user_input == 'done':
                    break
                print("请输入 'done' 确认登录完成")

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
            # 构建智联招聘搜索URL
            # 智联招聘搜索URL格式: https://sou.zhaopin.com/jobs/searchresult.ashx?jl=城市&kw=关键词&sm=0&p=页码
            encoded_keyword = quote(keyword)
            encoded_location = quote(location) if location != "全国" else ""
            
            # 智联招聘搜索URL - 使用简化参数
            if location == "全国":
                search_url = f"{self.config['base_url']}/jobs/searchresult.ashx?kw={encoded_keyword}&sm=0&p=1"
            else:
                search_url = f"{self.config['base_url']}/jobs/searchresult.ashx?jl={encoded_location}&kw={encoded_keyword}&sm=0&p=1"
            
            self.logger.info(f"智联招聘搜索URL: {search_url}")

            # 访问搜索结果页面
            try:
                await self.page.goto(search_url, wait_until="load", timeout=60000)
                await asyncio.sleep(random.uniform(3, 5))
            except TimeoutError:
                self.logger.warning("页面加载超时，尝试使用domcontentloaded策略")
                await self.page.goto(search_url, wait_until="domcontentloaded", timeout=60000)
                await asyncio.sleep(random.uniform(5, 8))

            # 等待职位列表加载
            try:
                await self.page.wait_for_selector(".joblist-box__item", timeout=10000)
            except TimeoutError:
                self.logger.warning("职位列表加载超时，尝试获取当前页面职位")

            # 提取职位信息
            job_elements = await self.page.query_selector_all(".joblist-box__item")
            
            for i, job_element in enumerate(job_elements):  # 处理所有职位
                try:
                    # 提取职位基本信息
                    job_info_raw = await job_element.evaluate("""
                        (element) => {
                            const titleEl = element.querySelector('.joblist-box__jobname a');
                            const salaryEl = element.querySelector('.joblist-box__salary');
                            const companyEl = element.querySelector('.joblist-box__companyname a');
                            const locationEl = element.querySelector('.joblist-box__location');
                            const linkEl = element.querySelector('.joblist-box__jobname a');
                            
                            return {
                                title: titleEl ? titleEl.textContent.trim() : '',
                                salary: salaryEl ? salaryEl.textContent.trim() : '',
                                company: companyEl ? companyEl.textContent.trim() : '',
                                location: locationEl ? locationEl.textContent.trim() : '',
                                detailUrl: linkEl ? linkEl.href : ''
                            };
                        }
                    """)

                    if not job_info_raw or not job_info_raw.get('title'):
                        continue

                    # 构建职位信息对象
                    job_info = {
                        "title": job_info_raw['title'],
                        "company": job_info_raw['company'] or "未知公司",
                        "salary": job_info_raw['salary'] or "薪资面议",
                        "location": job_info_raw['location'] or location,
                        "url": job_info_raw['detailUrl'] or self.page.url,
                        "element_index": i  # 记录元素索引，用于后续点击
                    }

                    jobs.append(job_info)
                    self.logger.info(f"找到职位: {job_info['title']} - {job_info['company']}")

                except Exception as e:
                    self.logger.warning(f"解析职位信息失败: {e}")
                    continue

            self.logger.info(f"智联招聘搜索到 {len(jobs)} 个职位")

            # 使用职位筛选器过滤职位
            filtered_jobs = self.job_filter.get_filtered_jobs(jobs)
            self.logger.info(f"智联招聘筛选后剩余 {len(filtered_jobs)} 个相关职位")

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

        try:
            self.logger.info(f"开始申请职位: {job_info['title']} - {job_info['company']}")

            # 访问职位详情页面
            if job_info.get('url') and job_info['url'] != self.page.url:
                await self.page.goto(job_info['url'], wait_until="load", timeout=30000)
                await asyncio.sleep(random.uniform(2, 4))

            # 查找并点击申请按钮
            apply_success = await self._find_and_click_apply_button(job_info)
            
            if apply_success:
                self.applied_today += 1
                self.logger.info(f"职位申请成功: {job_info['title']}")
                return True
            else:
                self.logger.warning(f"职位申请失败: {job_info['title']}")
                return False

        except Exception as e:
            self.logger.error(f"申请职位时发生错误: {e}")
            return False

    async def _find_and_click_apply_button(self, job_info: Dict[str, str]) -> bool:
        """
        查找并点击申请按钮

        Args:
            job_info: 职位信息

        Returns:
            bool: 是否成功点击
        """
        # 智联招聘常见的申请按钮选择器
        button_selectors = [
            ".apply-btn",
            ".btn-apply",
            ".job-apply-btn",
            "button:has-text('申请职位')",
            "button:has-text('立即申请')",
            "a:has-text('申请职位')",
            "a:has-text('立即申请')"
        ]

        for selector in button_selectors:
            try:
                button = await self.page.query_selector(selector)
                if button:
                    # 检查按钮是否可点击
                    is_visible = await button.is_visible()
                    is_enabled = await button.is_enabled()
                    
                    if is_visible and is_enabled:
                        await button.click()
                        await asyncio.sleep(random.uniform(1, 3))
                        
                        # 检查是否需要填写申请信息
                        await self._handle_application_form()
                        
                        self.logger.info(f"成功点击申请按钮: {selector}")
                        return True
                        
            except Exception as e:
                self.logger.debug(f"尝试选择器 {selector} 失败: {e}")
                continue

        self.logger.warning("未找到可用的申请按钮")
        return False

    async def _handle_application_form(self):
        """
        处理申请表单（如果有的话）
        """
        try:
            # 等待可能出现的申请表单
            await asyncio.sleep(2)
            
            # 查找提交按钮
            submit_selectors = [
                "button:has-text('提交申请')",
                "button:has-text('确认申请')",
                ".submit-btn",
                ".confirm-btn"
            ]
            
            for selector in submit_selectors:
                try:
                    submit_btn = await self.page.query_selector(selector)
                    if submit_btn and await submit_btn.is_visible():
                        await submit_btn.click()
                        await asyncio.sleep(1)
                        self.logger.info("已提交申请表单")
                        break
                except Exception:
                    continue
                    
        except Exception as e:
            self.logger.debug(f"处理申请表单时出错: {e}")

    async def close(self):
        """关闭浏览器"""
        try:
            if self.browser:
                await self.browser.close()
                self.logger.info("智联招聘浏览器已关闭")
        except Exception as e:
            self.logger.error(f"关闭浏览器失败: {e}")

    def check_daily_limit(self) -> bool:
        """
        检查是否达到每日投递限制
        
        Returns:
            bool: 是否可以继续投递
        """
        max_applications = self.config.get("max_applications_per_day", 50)
        return self.applied_today < max_applications

    async def get_applied_jobs_count(self) -> int:
        """
        获取今日已投递职位数量
        
        Returns:
            int: 已投递数量
        """
        return self.applied_today
