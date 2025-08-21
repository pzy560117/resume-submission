"""
多线程并行处理模块
"""
import asyncio
import threading
import time
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Any, Optional, Callable
from datetime import datetime


class MultiThreadSubmitter:
    """多线程投递器"""
    
    def __init__(self, config: Dict[str, Any]):
        """
        初始化多线程投递器
        
        Args:
            config: 配置信息
        """
        self.config = config
        self.max_threads = config.get("max_concurrent_threads", 3)
        self.timeout_seconds = config.get("timeout_seconds", 30)
        self.retry_attempts = config.get("retry_attempts", 3)
        
        self.submitters: Dict[str, Any] = {}
        self.results: List[Dict[str, Any]] = []
        self.logger = logging.getLogger(__name__)
        
        # 线程安全锁
        self._lock = threading.Lock()
    
    def add_submitter(self, platform: str, submitter: Any):
        """
        添加平台投递器
        
        Args:
            platform: 平台名称
            submitter: 投递器实例
        """
        with self._lock:
            self.submitters[platform] = submitter
            self.logger.info(f"添加投递器: {platform}")
    
    def remove_submitter(self, platform: str):
        """
        移除平台投递器
        
        Args:
            platform: 平台名称
        """
        with self._lock:
            if platform in self.submitters:
                del self.submitters[platform]
                self.logger.info(f"移除投递器: {platform}")
    
    async def run_single_platform(self, platform: str, keyword: str, location: str) -> Dict[str, Any]:
        """
        运行单个平台的投递任务
        
        Args:
            platform: 平台名称
            keyword: 搜索关键词
            location: 工作地点
            
        Returns:
            Dict: 投递结果
        """
        start_time = time.time()
        result = {
            "platform": platform,
            "jobs_found": 0,
            "applications_sent": 0,
            "success_rate": 0.0,
            "duration": 0.0,
            "errors": []
        }
        
        try:
            submitter = self.submitters.get(platform)
            if not submitter:
                raise ValueError(f"未找到平台投递器: {platform}")
            
            self.logger.info(f"开始执行 {platform} 平台投递任务")
            
            # 初始化浏览器
            await submitter.init_browser(headless=self.config.get("headless", True))
            
            # 登录
            login_success = await submitter.login()
            if not login_success:
                result["errors"].append("登录失败")
                return result
            
            # 动态职位队列管理和投递
            self.logger.info(f"开始搜索 {platform} 平台职位: 关键词={keyword}, 地点={location}")
            
            total_jobs_found = 0
            total_applied = 0
            apply_results = []
            
            # 初始搜索 - 搜索后立即滚动加载更多职位
            jobs = await submitter.search_jobs(keyword, location, load_more=True)
            total_jobs_found += len(jobs)
            self.logger.info(f"{platform} 平台搜索+滚动结果: 找到 {len(jobs)} 个职位")
            
            if not jobs:
                error_msg = f"{platform} 平台未找到匹配的职位"
                result["errors"].append(error_msg)
                self.logger.warning(error_msg)
                return result
            
            # 动态投递和滚动加载
            job_queue = jobs.copy()
            max_scroll_attempts = 5  # 最大滚动次数
            scroll_count = 0
            
            # 如果初始职位为空，先尝试滚动加载
            if not job_queue and scroll_count < max_scroll_attempts:
                self.logger.info(f"{platform} 平台初始职位为空，尝试滚动加载更多职位")
                if hasattr(submitter, '_scroll_and_load_more'):
                    new_jobs = await submitter._scroll_and_load_more()
                    if new_jobs:
                        job_queue.extend(new_jobs)
                        total_jobs_found += len(new_jobs)
                        self.logger.info(f"{platform} 平台滚动加载到 {len(new_jobs)} 个新职位")
                    else:
                        self.logger.info(f"{platform} 平台滚动加载未找到新职位")
                scroll_count += 1
            
            while (job_queue or scroll_count < max_scroll_attempts):
                # 投递当前队列中的职位
                if job_queue:
                    current_batch = job_queue[:10]  # 每次处理10个职位
                    job_queue = job_queue[10:]
                    
                    batch_results = await submitter.batch_apply(current_batch)
                    apply_results.extend(batch_results)
                    total_applied += len([r for r in batch_results if r.get("success", False)])
                    
                    self.logger.info(f"{platform} 平台已投递 {total_applied} 个职位")
                
                # 如果队列职位不足且未达到滚动上限，尝试滚动加载更多职位
                if len(job_queue) < 5 and scroll_count < max_scroll_attempts:
                    self.logger.info(f"{platform} 平台职位队列不足，尝试滚动加载更多职位 (第{scroll_count + 1}次)")
                    
                    # 调用滚动加载方法
                    if hasattr(submitter, '_scroll_and_load_more'):
                        new_jobs = await submitter._scroll_and_load_more()
                        if new_jobs:
                            job_queue.extend(new_jobs)
                            total_jobs_found += len(new_jobs)
                            self.logger.info(f"{platform} 平台滚动加载到 {len(new_jobs)} 个新职位")
                        else:
                            self.logger.info(f"{platform} 平台滚动加载未找到新职位")
                            # 如果滚动加载失败，尝试重新搜索
                            if scroll_count == 1:  # 只在第一次滚动失败时尝试重新搜索
                                self.logger.info(f"{platform} 平台尝试重新搜索职位")
                                try:
                                    refresh_jobs = await submitter.search_jobs(keyword, location, load_more=False)
                                    if refresh_jobs:
                                        # 过滤掉已经投递过的职位
                                        applied_job_ids = {job.get('job_id', '') for job in jobs if job.get('job_id')}
                                        new_refresh_jobs = [job for job in refresh_jobs if job.get('job_id', '') not in applied_job_ids]
                                        
                                        if new_refresh_jobs:
                                            job_queue.extend(new_refresh_jobs)
                                            total_jobs_found += len(new_refresh_jobs)
                                            self.logger.info(f"{platform} 平台重新搜索到 {len(new_refresh_jobs)} 个新职位")
                                        else:
                                            self.logger.info(f"{platform} 平台重新搜索未找到新职位")
                                    else:
                                        self.logger.info(f"{platform} 平台重新搜索失败")
                                except Exception as e:
                                    self.logger.error(f"{platform} 平台重新搜索出错: {e}")
                            
                            # 如果队列仍为空，退出循环
                            if not job_queue:
                                break
                    
                    scroll_count += 1
                
                # 如果队列为空且已达到最大滚动次数，退出循环
                if not job_queue and scroll_count >= max_scroll_attempts:
                    break
            
            result["jobs_found"] = total_jobs_found
            
            # 统计结果
            successful_applications = sum(1 for r in apply_results if r.get("success", False))
            result["applications_sent"] = successful_applications
            
            if len(apply_results) > 0:
                result["success_rate"] = successful_applications / len(apply_results)
            
            self.logger.info(f"{platform} 平台投递完成: 找到 {len(jobs)} 个职位，成功投递 {successful_applications} 个")
            
        except asyncio.TimeoutError:
            error_msg = f"{platform} 平台执行超时"
            result["errors"].append(error_msg)
            self.logger.error(error_msg)
            
        except Exception as e:
            error_msg = f"{platform} 平台执行异常: {e}"
            result["errors"].append(error_msg)
            result["error"] = str(e)
            self.logger.error(error_msg)
            
        finally:
            # 关闭浏览器
            try:
                submitter = self.submitters.get(platform)
                if submitter:
                    await submitter.close_browser()
            except Exception as e:
                self.logger.warning(f"关闭 {platform} 浏览器失败: {e}")
            
            result["duration"] = time.time() - start_time
        
        return result
    
    async def run_all_platforms(self, keyword: str, location: str) -> List[Dict[str, Any]]:
        """
        并行运行所有平台的投递任务
        
        Args:
            keyword: 搜索关键词
            location: 工作地点
            
        Returns:
            List[Dict]: 所有平台的投递结果
        """
        if not self.submitters:
            self.logger.warning("没有可用的投递器")
            return []
        
        self.logger.info(f"开始并行执行 {len(self.submitters)} 个平台的投递任务")
        
        # 创建异步任务
        tasks = []
        for platform in self.submitters.keys():
            task = asyncio.create_task(
                self._run_platform_with_timeout(platform, keyword, location)
            )
            tasks.append(task)
        
        # 等待所有任务完成
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # 处理结果
        processed_results = []
        for i, result in enumerate(results):
            platform = list(self.submitters.keys())[i]
            
            if isinstance(result, Exception):
                error_result = {
                    "platform": platform,
                    "jobs_found": 0,
                    "applications_sent": 0,
                    "success_rate": 0.0,
                    "duration": 0.0,
                    "error": str(result),
                    "errors": [str(result)]
                }
                processed_results.append(error_result)
                self.logger.error(f"{platform} 平台执行异常: {result}")
            else:
                processed_results.append(result)
        
        # 保存结果
        with self._lock:
            self.results.extend(processed_results)
        
        self.logger.info("所有平台投递任务完成")
        return processed_results
    
    async def _run_platform_with_timeout(self, platform: str, keyword: str, location: str) -> Dict[str, Any]:
        """
        带超时的平台任务执行
        
        Args:
            platform: 平台名称
            keyword: 搜索关键词
            location: 工作地点
            
        Returns:
            Dict: 投递结果
        """
        try:
            return await asyncio.wait_for(
                self.run_single_platform(platform, keyword, location),
                timeout=self.timeout_seconds
            )
        except asyncio.TimeoutError:
            self.logger.error(f"{platform} 平台执行超时 ({self.timeout_seconds}秒)")
            return {
                "platform": platform,
                "jobs_found": 0,
                "applications_sent": 0,
                "success_rate": 0.0,
                "duration": self.timeout_seconds,
                "error": "执行超时",
                "errors": ["执行超时"]
            }
    
    def run_platforms_sync(self, keyword: str, location: str) -> List[Dict[str, Any]]:
        """
        同步方式运行所有平台（使用线程池）
        
        Args:
            keyword: 搜索关键词
            location: 工作地点
            
        Returns:
            List[Dict]: 所有平台的投递结果
        """
        if not self.submitters:
            self.logger.warning("没有可用的投递器")
            return []
        
        self.logger.info(f"使用线程池并行执行 {len(self.submitters)} 个平台的投递任务")
        
        results = []
        
        with ThreadPoolExecutor(max_workers=self.max_threads) as executor:
            # 提交任务
            future_to_platform = {}
            for platform in self.submitters.keys():
                future = executor.submit(
                    self._run_platform_sync_wrapper, platform, keyword, location
                )
                future_to_platform[future] = platform
            
            # 收集结果
            for future in as_completed(future_to_platform):
                platform = future_to_platform[future]
                try:
                    result = future.result(timeout=self.timeout_seconds)
                    results.append(result)
                except Exception as e:
                    error_result = {
                        "platform": platform,
                        "jobs_found": 0,
                        "applications_sent": 0,
                        "success_rate": 0.0,
                        "duration": 0.0,
                        "error": str(e),
                        "errors": [str(e)]
                    }
                    results.append(error_result)
                    self.logger.error(f"{platform} 平台执行异常: {e}")
        
        # 保存结果
        with self._lock:
            self.results.extend(results)
        
        return results
    
    def _run_platform_sync_wrapper(self, platform: str, keyword: str, location: str) -> Dict[str, Any]:
        """
        同步包装器，用于在线程池中运行异步任务
        
        Args:
            platform: 平台名称
            keyword: 搜索关键词
            location: 工作地点
            
        Returns:
            Dict: 投递结果
        """
        try:
            # 创建新的事件循环
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            
            try:
                return loop.run_until_complete(
                    self.run_single_platform(platform, keyword, location)
                )
            finally:
                loop.close()
                
        except Exception as e:
            self.logger.error(f"{platform} 平台同步执行异常: {e}")
            return {
                "platform": platform,
                "jobs_found": 0,
                "applications_sent": 0,
                "success_rate": 0.0,
                "duration": 0.0,
                "error": str(e),
                "errors": [str(e)]
            }
    
    def get_statistics(self) -> Dict[str, Any]:
        """
        获取统计信息
        
        Returns:
            Dict: 统计信息
        """
        with self._lock:
            if not self.results:
                return {
                    "total_jobs_found": 0,
                    "total_applications_sent": 0,
                    "overall_success_rate": 0.0,
                    "platform_results": []
                }
            
            total_jobs = sum(r.get("jobs_found", 0) for r in self.results)
            total_applications = sum(r.get("applications_sent", 0) for r in self.results)
            
            # 计算总体成功率
            total_attempts = sum(r.get("jobs_found", 0) for r in self.results if r.get("jobs_found", 0) > 0)
            overall_success_rate = total_applications / total_attempts if total_attempts > 0 else 0.0
            
            return {
                "total_jobs_found": total_jobs,
                "total_applications_sent": total_applications,
                "overall_success_rate": overall_success_rate,
                "platform_results": self.results.copy(),
                "execution_time": datetime.now().isoformat()
            }
    
    def clear_results(self):
        """清空结果"""
        with self._lock:
            self.results.clear()
            self.logger.info("已清空投递结果")
    
    def get_platform_count(self) -> int:
        """获取平台数量"""
        return len(self.submitters)
    
    def is_platform_available(self, platform: str) -> bool:
        """检查平台是否可用"""
        return platform in self.submitters
