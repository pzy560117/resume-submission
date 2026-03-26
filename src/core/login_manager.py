"""
登录管理模块
支持手动登录引导和Cookie状态保存
"""
import json
import asyncio
import os
from pathlib import Path
from typing import Dict, List, Optional, Any
from playwright.async_api import Page, Browser
import logging


class LoginManager:
    """登录管理器"""
    
    def __init__(self, config_dir: str = "config"):
        """
        初始化登录管理器
        
        Args:
            config_dir: 配置目录路径
        """
        self.config_dir = Path(config_dir)
        self.cookies_dir = self.config_dir / "cookies"
        self.cookies_dir.mkdir(parents=True, exist_ok=True)
        self.logger = logging.getLogger(__name__)
    
    def get_cookie_file_path(self, platform: str) -> Path:
        """
        获取平台Cookie文件路径
        
        Args:
            platform: 平台名称
            
        Returns:
            Path: Cookie文件路径
        """
        return self.cookies_dir / f"{platform}_cookies.json"
    
    async def save_cookies(self, page: Page, platform: str) -> bool:
        """
        保存页面Cookie到文件
        
        Args:
            page: Playwright页面对象
            platform: 平台名称
            
        Returns:
            bool: 保存是否成功
        """
        try:
            cookies = await page.context.cookies()
            cookie_file = self.get_cookie_file_path(platform)

            # 确保Cookie目录存在
            cookie_file.parent.mkdir(parents=True, exist_ok=True)

            with open(cookie_file, 'w', encoding='utf-8') as f:
                json.dump(cookies, f, ensure_ascii=False, indent=2)

            self.logger.info(f"成功保存 {platform} 的 {len(cookies)} 个Cookie到 {cookie_file}")
            self.logger.debug(f"Cookie文件大小: {cookie_file.stat().st_size} 字节")
            return True
            
        except Exception as e:
            self.logger.error(f"保存 {platform} Cookie失败: {e}")
            return False
    
    async def load_cookies(self, page: Page, platform: str) -> bool:
        """
        从文件加载Cookie到页面
        
        Args:
            page: Playwright页面对象
            platform: 平台名称
            
        Returns:
            bool: 加载是否成功
        """
        try:
            cookie_file = self.get_cookie_file_path(platform)
            
            if not cookie_file.exists():
                self.logger.info(f"{platform} 的Cookie文件不存在")
                return False
            
            with open(cookie_file, 'r', encoding='utf-8') as f:
                cookies = json.load(f)

            if not cookies:
                self.logger.warning(f"{platform} 的Cookie文件为空")
                return False

            await page.context.add_cookies(cookies)
            self.logger.info(f"成功加载 {platform} 的 {len(cookies)} 个Cookie")

            # 验证Cookie是否真的被加载
            loaded_cookies = await page.context.cookies()
            self.logger.debug(f"页面当前有 {len(loaded_cookies)} 个Cookie")
            return True
            
        except Exception as e:
            self.logger.error(f"加载 {platform} Cookie失败: {e}")
            return False
    
    async def check_login_status(self, page: Page, platform: str, base_url: str) -> bool:
        """
        检查登录状态
        
        Args:
            page: Playwright页面对象
            platform: 平台名称
            base_url: 平台基础URL
            
        Returns:
            bool: 是否已登录
        """
        try:
            # 访问主页检查登录状态
            await page.goto(base_url, wait_until="load", timeout=30000)
            await asyncio.sleep(2)
            
            current_url = page.url
            
            # 根据不同平台的特征判断登录状态（统一严格检查策略）
            if platform == "boss":
                # Boss直聘：严格检查策略
                # 1. URL检查：不在登录页面
                url_check = "login" not in current_url.lower() and "passport" not in current_url.lower()
                # 2. 页面内容检查：必须同时满足多个条件
                page_content = await page.content()
                # 检查登录状态的多个指标
                login_indicators = [
                    "我的简历" in page_content,
                    "投递" in page_content, 
                    "个人中心" in page_content,
                    "消息" in page_content,
                    "收藏" in page_content,
                    "立即沟通" in page_content,
                    "data-userid" in page_content,  # 用户ID存在表示已登录
                    "退出登录" in page_content
                ]
                # 修复：必须有登录指标且没有登录提示
                has_login_indicators = any(login_indicators)
                no_login_prompt = "请登录" not in page_content and "登录" not in page_content
                content_check = has_login_indicators and no_login_prompt
                is_logged_in = url_check and content_check
                
                # 调试信息
                self.logger.debug(f"boss URL检查: {url_check}, 内容检查: {content_check}")
                self.logger.debug(f"boss 登录指标: {[i for i, indicator in enumerate(login_indicators) if indicator]}")
                self.logger.debug(f"boss 有登录指标: {has_login_indicators}, 无登录提示: {no_login_prompt}")

            elif platform == "job51":
                # 51job：严格检查策略
                url_check = "login" not in current_url.lower() and "passport" not in current_url.lower()
                page_content = await page.content()
                has_login_indicators = "我的51job" in page_content or "简历" in page_content or "投递" in page_content
                no_login_prompt = "登录" not in page_content and "请登录" not in page_content
                content_check = has_login_indicators and no_login_prompt
                is_logged_in = url_check and content_check

            elif platform == "liepin":
                # 猎聘：严格检查策略
                url_check = "login" not in current_url.lower() and "passport" not in current_url.lower()
                page_content = await page.content()
                has_login_indicators = "我的猎聘" in page_content or "简历" in page_content or "投递" in page_content
                no_login_prompt = "登录" not in page_content and "请登录" not in page_content
                content_check = has_login_indicators and no_login_prompt
                is_logged_in = url_check and content_check

            else:
                # 默认检查：URL中不包含login
                is_logged_in = "login" not in current_url.lower() and "passport" not in current_url.lower()
            
            self.logger.info(f"{platform} 登录状态检查结果: {'已登录' if is_logged_in else '未登录'}")
            self.logger.debug(f"{platform} 当前URL: {current_url}")
            if not is_logged_in:
                self.logger.debug(f"{platform} 登录检查失败的原因可能是URL或页面内容检查")
            return is_logged_in
            
        except Exception as e:
            self.logger.error(f"检查 {platform} 登录状态失败: {e}")
            return False
    
    async def wechat_login_guide(self, page: Page, platform: str, login_url: str) -> bool:
        """
        引导用户微信登录

        Args:
            page: Playwright页面对象
            platform: 平台名称
            login_url: 登录页面URL

        Returns:
            bool: 登录是否成功
        """
        try:
            self.logger.info(f"开始引导 {platform} 微信登录")

            # 使用降级策略导航到登录页面，避免 networkidle 导致 about:blank
            max_retries = 3
            for attempt in range(max_retries):
                try:
                    await page.goto(login_url, wait_until="load", timeout=30000)
                    await asyncio.sleep(3)
                    
                    # 检查页面是否为 about:blank 或空白页
                    current_url = page.url
                    if current_url == "about:blank" or not current_url.startswith("http"):
                        self.logger.warning(f"第{attempt + 1}次导航后页面为 about:blank，重试中...")
                        await asyncio.sleep(2)
                        continue
                    
                    self.logger.info(f"成功导航到登录页面: {current_url}")
                    break
                except Exception as nav_error:
                    self.logger.warning(f"第{attempt + 1}次导航失败: {nav_error}")
                    if attempt < max_retries - 1:
                        await asyncio.sleep(3)
                    else:
                        # 最后一次尝试，使用 domcontentloaded 降级
                        try:
                            await page.goto(login_url, wait_until="domcontentloaded", timeout=30000)
                            await asyncio.sleep(3)
                        except Exception:
                            self.logger.error(f"所有导航尝试均失败")
                            return False

            # 再次确认页面不是 about:blank
            if page.url == "about:blank":
                self.logger.error("导航后页面仍为 about:blank，登录引导失败")
                return False

            # 尝试点击微信登录按钮
            if platform == "boss":
                wechat_button = await page.query_selector(".wx-login-btn")
                if wechat_button:
                    await wechat_button.click()
                    await asyncio.sleep(2)
            elif platform == "job51":
                # 前程无忧的微信登录在弹窗中
                pass
            elif platform == "liepin":
                # 猎聘需要切换到微信登录
                switch_button = await page.query_selector(".teno-switch-login-type-btn-box")
                if switch_button:
                    await switch_button.click()
                    await asyncio.sleep(2)

            print(f"\n{'='*50}")
            print(f"请使用微信扫码登录 {platform}")
            print(f"1. 打开微信扫一扫功能")
            print(f"2. 扫描页面上的二维码")
            print(f"3. 在微信中确认登录")
            print(f"4. 登录完成后，请在控制台输入 'done' 并按回车键")
            print(f"5. 如果登录失败，请输入 'failed' 并按回车键")
            print(f"{'='*50}\n")

            return await self._wait_for_login_completion(page)

        except Exception as e:
            self.logger.error(f"{platform} 微信登录引导失败: {e}")
            return False

    async def manual_login_guide(self, page: Page, platform: str, login_url: str) -> bool:
        """
        引导用户手动登录

        Args:
            page: Playwright页面对象
            platform: 平台名称
            login_url: 登录页面URL

        Returns:
            bool: 登录是否成功
        """
        try:
            self.logger.info(f"开始引导 {platform} 手动登录")

            # 优先尝试微信登录
            wechat_success = await self.wechat_login_guide(page, platform, login_url)
            if wechat_success:
                return True

            # 微信登录失败，回退到手动登录
            await page.goto(login_url, wait_until="load", timeout=30000)
            await asyncio.sleep(2)

            print(f"\n{'='*50}")
            print(f"微信登录失败，请在浏览器中手动登录 {platform}")
            print(f"登录页面: {login_url}")
            print(f"登录完成后，请在控制台输入 'done' 并按回车键")
            print(f"如果登录失败，请输入 'failed' 并按回车键")
            print(f"{'='*50}\n")

            return await self._wait_for_login_completion(page)

        except Exception as e:
            self.logger.error(f"{platform} 手动登录引导失败: {e}")
            return False

    async def _wait_for_login_completion(self, page: Page) -> bool:
        """等待登录完成"""
        try:
            # 等待用户输入
            while True:
                user_input = input("请输入登录状态 (done/failed): ").strip().lower()

                if user_input == "done":
                    # 验证登录状态
                    await asyncio.sleep(2)
                    current_url = page.url

                    # 检查是否已经跳转到主页或其他非登录页面
                    if "login" not in current_url.lower() and "passport" not in current_url.lower():
                        self.logger.info(f"登录成功，当前URL: {current_url}")

                        # 立即获取并显示Cookie信息
                        cookies = await page.context.cookies()
                        self.logger.info(f"获取到 {len(cookies)} 个Cookie")

                        return True
                    else:
                        print(f"检测到仍在登录页面: {current_url}")
                        print("请确认登录是否成功，或者等待页面跳转完成")
                        continue

                elif user_input == "failed":
                    self.logger.warning("登录失败")
                    return False

                else:
                    print("请输入 'done' 或 'failed'")
                    continue

        except Exception as e:
            self.logger.error(f"等待登录完成失败: {e}")
            return False
    
    async def ensure_login(self, page: Page, platform: str, login_url: str, base_url: str) -> bool:
        """
        确保登录状态（优先使用保存的Cookie，失败则引导手动登录）
        
        Args:
            page: Playwright页面对象
            platform: 平台名称
            login_url: 登录页面URL
            base_url: 平台基础URL
            
        Returns:
            bool: 登录是否成功
        """
        try:
            # 1. 尝试加载保存的Cookie
            cookie_loaded = await self.load_cookies(page, platform)
            
            if cookie_loaded:
                # 2. 检查登录状态
                is_logged_in = await self.check_login_status(page, platform, base_url)
                
                if is_logged_in:
                    self.logger.info(f"{platform} 使用保存的Cookie登录成功")
                    return True
                else:
                    self.logger.warning(f"{platform} Cookie已失效，需要重新登录")
            
            # 3. Cookie无效或不存在，引导手动登录
            login_success = await self.manual_login_guide(page, platform, login_url)
            
            if login_success:
                # 4. 保存新的Cookie
                await self.save_cookies(page, platform)
                return True
            else:
                return False
                
        except Exception as e:
            self.logger.error(f"{platform} 登录流程失败: {e}")
            return False
    
    def clear_cookies(self, platform: str) -> bool:
        """
        清除指定平台的Cookie
        
        Args:
            platform: 平台名称
            
        Returns:
            bool: 清除是否成功
        """
        try:
            cookie_file = self.get_cookie_file_path(platform)
            
            if cookie_file.exists():
                cookie_file.unlink()
                self.logger.info(f"成功清除 {platform} 的Cookie")
                return True
            else:
                self.logger.info(f"{platform} 的Cookie文件不存在")
                return True
                
        except Exception as e:
            self.logger.error(f"清除 {platform} Cookie失败: {e}")
            return False
    
    def clear_all_cookies(self) -> bool:
        """
        清除所有平台的Cookie
        
        Returns:
            bool: 清除是否成功
        """
        try:
            success = True
            for cookie_file in self.cookies_dir.glob("*_cookies.json"):
                try:
                    cookie_file.unlink()
                    self.logger.info(f"成功清除Cookie文件: {cookie_file}")
                except Exception as e:
                    self.logger.error(f"清除Cookie文件失败 {cookie_file}: {e}")
                    success = False
            
            return success
            
        except Exception as e:
            self.logger.error(f"清除所有Cookie失败: {e}")
            return False
