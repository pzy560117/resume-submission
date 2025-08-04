"""
简历自动投递系统主程序
"""
import asyncio
import sys
import os
import random
import time
import argparse
from pathlib import Path
from typing import Dict, Any, Optional
from datetime import datetime, timedelta

# 添加项目根目录到Python路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.core.config import ConfigManager
from src.core.logger import setup_logging
from src.core.multi_thread import MultiThreadSubmitter
from src.platforms.boss import BossSubmitter
from src.platforms.liepin import LiepinSubmitter


class ResumeAutoSubmitter:
    """简历自动投递系统主类"""
    
    def __init__(self, config: Optional[Dict[str, Any]] = None, accounts: Optional[Dict[str, Any]] = None):
        """
        初始化投递系统
        
        Args:
            config: 配置信息
            accounts: 账户信息
        """
        self.config_manager = ConfigManager("config")

        # 加载配置
        if config:
            self.config = config
            # 如果传入了配置，需要设置到config_manager中以便验证
            self.config_manager.settings = config
        else:
            self.config = self.config_manager.load_settings()

        if accounts:
            self.accounts = accounts
            # 如果传入了账户，需要设置到config_manager中以便验证
            self.config_manager.accounts = accounts
        else:
            self.accounts = self.config_manager.load_accounts()

        # 验证配置
        errors = self.config_manager.validate_config()
        if errors:
            raise ValueError(f"配置验证失败: {', '.join(errors)}")
        
        # 初始化日志系统
        logging_config = self.config.get("logging", {})
        self.logger_manager = setup_logging(logging_config)
        self.logger = self.logger_manager.get_logger("main")
        
        # 初始化多线程投递器
        general_config = self.config.get("general", {})
        self.multi_submitter = MultiThreadSubmitter(general_config)
        
        self.logger.info("简历自动投递系统初始化完成")
    
    @classmethod
    def from_config_files(cls, settings_file: str = "config/settings.json", 
                         accounts_file: str = "config/accounts.json"):
        """
        从配置文件创建实例
        
        Args:
            settings_file: 设置文件路径
            accounts_file: 账户文件路径
            
        Returns:
            ResumeAutoSubmitter: 实例
        """
        config_manager = ConfigManager()
        config = config_manager.load_settings(Path(settings_file).name)
        accounts = config_manager.load_accounts(Path(accounts_file).name)
        
        return cls(config, accounts)
    
    async def init_platforms(self, liepin_start_page: int = 1) -> bool:
        """
        初始化平台投递器
        
        Returns:
            bool: 初始化是否成功
        """
        try:
            platforms_config = self.config.get("platforms", {})
            
            for platform_name, platform_config in platforms_config.items():
                if not platform_config.get("enabled", False):
                    self.logger.info(f"平台 {platform_name} 未启用，跳过")
                    continue
                
                account = self.accounts.get(platform_name)
                if not account:
                    self.logger.warning(f"平台 {platform_name} 缺少账户信息，跳过")
                    continue
                
                # 创建平台投递器（添加resume配置和起始页码）
                enhanced_config = platform_config.copy()
                enhanced_config["resume"] = self.config.get("resume", {})

                # 为猎聘平台添加起始页码配置
                if platform_name == "liepin":
                    enhanced_config["start_page"] = liepin_start_page

                submitter = self._create_platform_submitter(platform_name, enhanced_config, account)
                if submitter:
                    self.multi_submitter.add_submitter(platform_name, submitter)
                    self.logger.info(f"成功初始化平台投递器: {platform_name}")
            
            platform_count = self.multi_submitter.get_platform_count()
            if platform_count == 0:
                self.logger.error("没有可用的平台投递器")
                return False
            
            self.logger.info(f"成功初始化 {platform_count} 个平台投递器")
            return True
            
        except Exception as e:
            self.logger.error(f"初始化平台投递器失败: {e}")
            return False
    
    def _create_platform_submitter(self, platform_name: str, platform_config: Dict[str, Any], 
                                 account: Dict[str, str]):
        """
        创建平台投递器
        
        Args:
            platform_name: 平台名称
            platform_config: 平台配置
            account: 账户信息
            
        Returns:
            投递器实例
        """
        try:
            if platform_name == "boss":
                return BossSubmitter(platform_config, account)
            elif platform_name == "liepin":
                return LiepinSubmitter(platform_config, account)
            else:
                self.logger.warning(f"未知平台: {platform_name}")
                return None
                
        except Exception as e:
            self.logger.error(f"创建 {platform_name} 投递器失败: {e}")
            return None
    
    async def run_submission(self) -> Dict[str, Any]:
        """
        运行投递任务

        Returns:
            Dict: 投递结果
        """
        try:
            # 获取搜索参数
            general_config = self.config.get("general", {})
            search_keywords = self._get_search_keywords()
            location = self._get_search_location()

            self.logger.info(f"开始投递任务 - 关键词: {search_keywords}, 地点: {location}")

            # 执行并行投递
            results = await self.multi_submitter.run_all_platforms(search_keywords[0], location)

            # 生成统计信息
            stats = self.multi_submitter.get_statistics()

            # 记录统计日志
            self.logger_manager.log_statistics(stats)

            return stats

        except Exception as e:
            self.logger.error(f"运行投递任务失败: {e}")
            return {
                "error": str(e),
                "total_jobs_found": 0,
                "total_applications_sent": 0,
                "overall_success_rate": 0.0
            }

    async def run_continuous_submission(self, max_applications: int = 50,
                                      max_duration_hours: int = 8,
                                      min_delay_seconds: int = 30,
                                      max_delay_seconds: int = 120) -> Dict[str, Any]:
        """
        运行持续循环投递任务

        Args:
            max_applications: 最大投递数量
            max_duration_hours: 最大运行时间（小时）
            min_delay_seconds: 最小延迟时间（秒）
            max_delay_seconds: 最大延迟时间（秒）

        Returns:
            Dict: 投递结果统计
        """
        start_time = datetime.now()
        end_time = start_time + timedelta(hours=max_duration_hours)
        total_applications = 0
        successful_applications = 0

        self.logger.info(f"开始持续投递任务 - 最大投递数: {max_applications}, 最大运行时间: {max_duration_hours}小时")

        try:
            # 获取搜索参数
            search_keywords = self._get_search_keywords()
            location = self._get_search_location()

            # 使用所有启用的平台进行循环投递
            available_platforms = list(self.multi_submitter.submitters.keys())
            if not available_platforms:
                raise Exception("未找到可用的投递器")

            self.logger.info(f"开始多平台循环投递，可用平台: {available_platforms}")

            # 初始化所有平台的浏览器并登录
            platform_login_status = {}
            for platform_name, submitter in self.multi_submitter.submitters.items():
                try:
                    self.logger.info(f"初始化 {platform_name} 平台...")
                    await submitter.init_browser(headless=self.config.get("general", {}).get("headless", True))
                    login_success = await submitter.login()
                    platform_login_status[platform_name] = login_success

                    if login_success:
                        self.logger.info(f"{platform_name} 平台登录成功")
                    else:
                        self.logger.warning(f"{platform_name} 平台登录失败")
                except Exception as e:
                    self.logger.error(f"{platform_name} 平台初始化失败: {e}")
                    platform_login_status[platform_name] = False

            # 检查是否有平台登录成功
            successful_platforms = [p for p, status in platform_login_status.items() if status]
            if not successful_platforms:
                raise Exception("所有平台登录失败")

            self.logger.info(f"成功登录的平台: {successful_platforms}")

            # 搜索关键词和平台轮换索引
            keyword_index = 0
            platform_index = 0
            search_cycle = 0

            # 为每个平台维护职位队列，避免重复搜索
            platform_job_queues = {platform: [] for platform in successful_platforms}
            platform_last_search = {platform: 0 for platform in successful_platforms}  # 记录上次搜索时间
            last_platform = None  # 记录上一次使用的平台，用于智能延迟

            while (datetime.now() < end_time and
                   successful_applications < max_applications):

                try:
                    # 轮换平台，实现真正的多平台投递（每次投递一个职位就切换）
                    current_platform = successful_platforms[platform_index % len(successful_platforms)]
                    current_submitter = self.multi_submitter.submitters[current_platform]
                    self.logger.info(f"🔄 平台轮换: 选择 {current_platform} 平台 (索引: {platform_index}, 轮次: {search_cycle + 1})")
                    platform_index += 1

                    # 轮换搜索关键词
                    current_keyword = search_keywords[keyword_index % len(search_keywords)]

                    self.logger.info(f"使用 {current_platform} 平台，关键词 '{current_keyword}' 搜索职位 (第{search_cycle + 1}轮)")

                    # 检查当前平台的职位队列是否为空，或者距离上次搜索超过5分钟
                    current_time = time.time()
                    need_search = (not platform_job_queues[current_platform] or
                                 current_time - platform_last_search[current_platform] > 300)  # 5分钟

                    if need_search:
                        # 搜索职位并更新队列
                        self.logger.info(f"为 {current_platform} 平台搜索新职位...")
                        jobs = await current_submitter.search_jobs(current_keyword, location)
                        platform_job_queues[current_platform] = jobs
                        platform_last_search[current_platform] = current_time
                        keyword_index += 1  # 只有在搜索时才切换关键词

                        if not jobs:
                            self.logger.warning(f"{current_platform} 平台未找到匹配的职位，切换到下一个平台")
                            continue

                    # 从当前平台的队列中取出一个职位进行投递
                    if not platform_job_queues[current_platform]:
                        self.logger.warning(f"{current_platform} 平台职位队列为空，切换到下一个平台")
                        continue

                    # 取出队列中的第一个职位
                    job = platform_job_queues[current_platform].pop(0)
                    self.logger.info(f"📋 从 {current_platform} 平台队列中取出职位: {job['title']} (队列剩余: {len(platform_job_queues[current_platform])})")

                    # 检查时间和成功投递数量限制
                    if (datetime.now() >= end_time or
                        successful_applications >= max_applications):
                        break

                    # 投递单个职位
                    self.logger.debug(f"尝试投递职位: {job['title']} - {job['company']} (平台: {current_platform})")
                    success = await current_submitter.apply_job(job)
                    total_applications += 1

                    if success:
                        successful_applications += 1
                        self.logger.info(f"成功投递第 {successful_applications} 个职位: {job['title']} - {job['company']} (平台: {current_platform}, 总尝试: {total_applications})")

                        # 智能延迟策略：只有在同一平台连续投递时才延迟
                        if last_platform == current_platform:
                            # 同一平台连续投递，需要延迟避免被检测
                            delay = random.uniform(min_delay_seconds, max_delay_seconds)
                            self.logger.info(f"⏰ 同一平台连续投递，等待 {delay:.1f} 秒避免被检测...")
                            await asyncio.sleep(delay)
                        else:
                            # 不同平台之间切换，立即投递
                            self.logger.info(f"🚀 切换到不同平台，立即投递...")

                        last_platform = current_platform  # 更新上一次使用的平台
                        search_cycle += 1  # 增加轮次计数
                        continue
                    else:
                        self.logger.warning(f"投递失败第 {total_applications} 次尝试: {job['title']} - {job['company']} (成功: {successful_applications})")

                        # 失败后的短暂延迟（避免过快重试）
                        short_delay = random.uniform(3, 8)
                        self.logger.debug(f"投递失败后等待 {short_delay:.1f} 秒，然后切换到下一个平台...")
                        await asyncio.sleep(short_delay)

                        # 失败后也切换到下一个平台
                        last_platform = current_platform  # 更新上一次使用的平台
                        self.logger.info(f"❌ 投递失败，准备切换到下一个平台...")
                        search_cycle += 1  # 增加轮次计数
                        continue

                except Exception as e:
                    self.logger.error(f"投递过程中出现错误: {e}")
                    # 出错后等待一段时间再继续
                    await asyncio.sleep(random.uniform(60, 180))
                    continue

            # 循环结束，记录最终结果
            self.logger.info(f"投递循环结束 - 成功投递: {successful_applications}/{max_applications}, 总尝试: {total_applications}")

            # 关闭所有平台的浏览器
            for platform_name, submitter in self.multi_submitter.submitters.items():
                try:
                    await submitter.close_browser()
                    self.logger.info(f"已关闭 {platform_name} 平台浏览器")
                except Exception as e:
                    self.logger.warning(f"关闭 {platform_name} 平台浏览器失败: {e}")

            # 计算统计信息
            duration = datetime.now() - start_time
            success_rate = (successful_applications / total_applications * 100) if total_applications > 0 else 0

            stats = {
                "total_applications": total_applications,
                "successful_applications": successful_applications,
                "success_rate": success_rate,
                "duration_minutes": duration.total_seconds() / 60,
                "start_time": start_time.strftime("%Y-%m-%d %H:%M:%S"),
                "end_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }

            self.logger.info(f"持续投递任务完成 - 总投递: {total_applications}, 成功: {successful_applications}, 成功率: {success_rate:.2f}%")

            return stats

        except Exception as e:
            self.logger.error(f"持续投递任务失败: {e}")
            return {
                "error": str(e),
                "total_applications": total_applications,
                "successful_applications": successful_applications,
                "success_rate": (successful_applications / total_applications * 100) if total_applications > 0 else 0
            }
    
    def _get_search_keywords(self) -> list:
        """获取搜索关键词"""
        # 从第一个启用的平台获取关键词
        platforms_config = self.config.get("platforms", {})
        for platform_config in platforms_config.values():
            if platform_config.get("enabled", False):
                return platform_config.get("search_keywords", ["测试工程师"])
        return ["测试工程师"]
    
    def _get_search_location(self) -> str:
        """获取搜索地点"""
        # 从第一个启用的平台获取地点
        platforms_config = self.config.get("platforms", {})
        for platform_config in platforms_config.values():
            if platform_config.get("enabled", False):
                return platform_config.get("location", "全国")
        return "全国"
    
    def check_daily_limits(self) -> bool:
        """
        检查每日投递限制
        
        Returns:
            bool: 是否可以继续投递
        """
        # 这里可以添加更复杂的限制检查逻辑
        return True
    
    def validate_resume_file(self, resume_path: str) -> bool:
        """
        验证简历文件
        
        Args:
            resume_path: 简历文件路径
            
        Returns:
            bool: 文件是否有效
        """
        return os.path.exists(resume_path)
    
    def get_statistics(self) -> Dict[str, Any]:
        """
        获取统计信息
        
        Returns:
            Dict: 统计信息
        """
        return self.multi_submitter.get_statistics()
    
    async def start(self) -> Dict[str, Any]:
        """
        启动投递系统
        
        Returns:
            Dict: 执行结果
        """
        try:
            self.logger.info("启动简历自动投递系统")
            
            # 检查每日限制
            if not self.check_daily_limits():
                message = "已达到每日投递限制"
                self.logger.warning(message)
                return {"error": message}
            
            # 初始化平台
            if not await self.init_platforms():
                message = "平台初始化失败"
                self.logger.error(message)
                return {"error": message}
            
            # 运行投递任务
            result = await self.run_submission()
            
            self.logger.info("投递任务完成")
            return result
            
        except Exception as e:
            error_msg = f"系统运行异常: {e}"
            self.logger.error(error_msg)
            return {"error": error_msg}


async def main():
    """主函数"""
    parser = argparse.ArgumentParser(description="简历自动投递系统")
    parser.add_argument("--mode", choices=["single", "continuous"], default="single",
                       help="运行模式: single=单次投递, continuous=持续循环投递")
    parser.add_argument("--max-applications", type=int, default=50,
                       help="持续模式下的最大投递数量")
    parser.add_argument("--max-hours", type=int, default=8,
                       help="持续模式下的最大运行时间（小时）")
    parser.add_argument("--min-delay", type=int, default=30,
                       help="投递间隔最小延迟时间（秒）")
    parser.add_argument("--max-delay", type=int, default=120,
                       help="投递间隔最大延迟时间（秒）")
    parser.add_argument("--liepin-start-page", type=int, default=1,
                       help="猎聘平台起始页码（默认从第1页开始）")

    args = parser.parse_args()

    try:
        # 创建投递系统实例
        submitter = ResumeAutoSubmitter.from_config_files()

        if args.mode == "continuous":
            print(f"\n=== 启动持续循环投递模式 ===")
            print(f"最大投递数量: {args.max_applications}")
            print(f"最大运行时间: {args.max_hours} 小时")
            print(f"投递间隔: {args.min_delay}-{args.max_delay} 秒")
            print(f"猎聘平台起始页码: {args.liepin_start_page}")
            print("按 Ctrl+C 可随时停止\n")

            # 初始化平台
            if not await submitter.init_platforms(liepin_start_page=args.liepin_start_page):
                print("平台初始化失败")
                return 1

            # 运行持续投递
            result = await submitter.run_continuous_submission(
                max_applications=args.max_applications,
                max_duration_hours=args.max_hours,
                min_delay_seconds=args.min_delay,
                max_delay_seconds=args.max_delay
            )

            # 输出结果
            print("\n=== 持续投递结果 ===")
            if "error" in result:
                print(f"错误: {result['error']}")
                return 1
            else:
                print(f"总投递数: {result.get('total_applications', 0)}")
                print(f"成功投递数: {result.get('successful_applications', 0)}")
                print(f"成功率: {result.get('success_rate', 0):.2f}%")
                print(f"运行时间: {result.get('duration_minutes', 0):.1f} 分钟")
                print(f"开始时间: {result.get('start_time', 'N/A')}")
                print(f"结束时间: {result.get('end_time', 'N/A')}")
        else:
            # 单次投递模式
            result = await submitter.start()

            # 输出结果
            print("\n=== 投递结果 ===")
            print(f"总职位数: {result.get('total_jobs_found', 0)}")
            print(f"总投递数: {result.get('total_applications_sent', 0)}")
            print(f"成功率: {result.get('overall_success_rate', 0):.2%}")

            if "error" in result:
                print(f"错误: {result['error']}")
                return 1

        return 0

    except KeyboardInterrupt:
        print("\n用户中断程序")
        return 0
    except Exception as e:
        print(f"程序运行失败: {e}")
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
