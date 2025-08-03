"""
智能延迟管理模块
提供更自然和随机的投递时间间隔
"""
import asyncio
import random
import time
import math
from typing import Dict, List, Optional, Tuple
from datetime import datetime, timedelta
import logging


class DelayManager:
    """智能延迟管理器"""
    
    def __init__(self, config: Optional[Dict] = None):
        """
        初始化延迟管理器
        
        Args:
            config: 延迟配置
        """
        self.config = config or {}
        self.logger = logging.getLogger(__name__)
        
        # 基础延迟配置
        self.base_min_delay = self.config.get("base_min_delay", 3)
        self.base_max_delay = self.config.get("base_max_delay", 8)
        
        # 高峰时段延迟配置
        self.peak_hours = self.config.get("peak_hours", [9, 10, 11, 14, 15, 16, 17])
        self.peak_multiplier = self.config.get("peak_multiplier", 1.5)
        
        # 连续投递延迟递增
        self.consecutive_multiplier = self.config.get("consecutive_multiplier", 1.2)
        self.max_consecutive_multiplier = self.config.get("max_consecutive_multiplier", 3.0)
        
        # 平台特定延迟
        self.platform_delays = self.config.get("platform_delays", {
            "boss": {"min": 3, "max": 8},
            "job51": {"min": 4, "max": 10},
            "liepin": {"min": 5, "max": 12}
        })
        
        # 记录投递历史
        self.submission_history: List[Dict] = []
        self.consecutive_count = 0
        self.last_submission_time = None
    
    def _is_peak_hour(self) -> bool:
        """
        判断当前是否为高峰时段
        
        Returns:
            bool: 是否为高峰时段
        """
        current_hour = datetime.now().hour
        return current_hour in self.peak_hours
    
    def _get_base_delay(self, platform: str) -> Tuple[float, float]:
        """
        获取平台基础延迟范围
        
        Args:
            platform: 平台名称
            
        Returns:
            Tuple[float, float]: (最小延迟, 最大延迟)
        """
        platform_config = self.platform_delays.get(platform, {})
        min_delay = platform_config.get("min", self.base_min_delay)
        max_delay = platform_config.get("max", self.base_max_delay)
        return min_delay, max_delay
    
    def _calculate_consecutive_multiplier(self) -> float:
        """
        计算连续投递的延迟倍数
        
        Returns:
            float: 延迟倍数
        """
        if self.consecutive_count <= 1:
            return 1.0
        
        # 使用指数函数计算倍数，但有上限
        multiplier = math.pow(self.consecutive_multiplier, self.consecutive_count - 1)
        return min(multiplier, self.max_consecutive_multiplier)
    
    def _add_random_variation(self, delay: float) -> float:
        """
        添加随机变化，使延迟更自然
        
        Args:
            delay: 基础延迟时间
            
        Returns:
            float: 添加随机变化后的延迟时间
        """
        # 添加±20%的随机变化
        variation = delay * 0.2
        random_factor = random.uniform(-variation, variation)
        return max(1.0, delay + random_factor)
    
    def _simulate_human_behavior(self, delay: float) -> float:
        """
        模拟人类行为模式
        
        Args:
            delay: 基础延迟时间
            
        Returns:
            float: 模拟人类行为后的延迟时间
        """
        # 10%的概率有较长的思考时间
        if random.random() < 0.1:
            thinking_time = random.uniform(10, 30)
            delay += thinking_time
            self.logger.debug(f"模拟思考时间: +{thinking_time:.1f}秒")
        
        # 5%的概率有短暂的中断
        elif random.random() < 0.05:
            interruption_time = random.uniform(5, 15)
            delay += interruption_time
            self.logger.debug(f"模拟中断时间: +{interruption_time:.1f}秒")
        
        return delay
    
    def calculate_delay(self, platform: str, job_info: Optional[Dict] = None) -> float:
        """
        计算智能延迟时间
        
        Args:
            platform: 平台名称
            job_info: 职位信息（可选）
            
        Returns:
            float: 延迟时间（秒）
        """
        # 1. 获取基础延迟
        min_delay, max_delay = self._get_base_delay(platform)
        base_delay = random.uniform(min_delay, max_delay)
        
        # 2. 高峰时段调整
        if self._is_peak_hour():
            base_delay *= self.peak_multiplier
            self.logger.debug(f"高峰时段延迟调整: x{self.peak_multiplier}")
        
        # 3. 连续投递调整
        consecutive_multiplier = self._calculate_consecutive_multiplier()
        base_delay *= consecutive_multiplier
        if consecutive_multiplier > 1.0:
            self.logger.debug(f"连续投递延迟调整: x{consecutive_multiplier:.2f}")
        
        # 4. 添加随机变化
        delay = self._add_random_variation(base_delay)
        
        # 5. 模拟人类行为
        delay = self._simulate_human_behavior(delay)
        
        # 6. 确保最小延迟
        final_delay = max(1.0, delay)
        
        self.logger.info(f"{platform} 计算延迟时间: {final_delay:.1f}秒")
        return final_delay
    
    async def smart_delay(self, platform: str, job_info: Optional[Dict] = None) -> None:
        """
        执行智能延迟
        
        Args:
            platform: 平台名称
            job_info: 职位信息（可选）
        """
        delay_time = self.calculate_delay(platform, job_info)
        
        # 记录投递历史
        submission_record = {
            "platform": platform,
            "timestamp": datetime.now(),
            "delay": delay_time,
            "job_info": job_info
        }
        self.submission_history.append(submission_record)
        
        # 更新连续投递计数
        current_time = time.time()
        if self.last_submission_time and (current_time - self.last_submission_time) < 60:
            self.consecutive_count += 1
        else:
            self.consecutive_count = 1
        
        self.last_submission_time = current_time
        
        # 执行延迟
        self.logger.info(f"开始延迟 {delay_time:.1f} 秒...")
        await asyncio.sleep(delay_time)
    
    def get_delay_statistics(self) -> Dict:
        """
        获取延迟统计信息
        
        Returns:
            Dict: 延迟统计信息
        """
        if not self.submission_history:
            return {"total_submissions": 0}
        
        delays = [record["delay"] for record in self.submission_history]
        platforms = [record["platform"] for record in self.submission_history]
        
        stats = {
            "total_submissions": len(self.submission_history),
            "average_delay": sum(delays) / len(delays),
            "min_delay": min(delays),
            "max_delay": max(delays),
            "consecutive_count": self.consecutive_count,
            "platform_distribution": {}
        }
        
        # 计算各平台分布
        for platform in set(platforms):
            platform_delays = [d for i, d in enumerate(delays) if platforms[i] == platform]
            stats["platform_distribution"][platform] = {
                "count": len(platform_delays),
                "average_delay": sum(platform_delays) / len(platform_delays) if platform_delays else 0
            }
        
        return stats
    
    def reset_consecutive_count(self) -> None:
        """重置连续投递计数"""
        self.consecutive_count = 0
        self.last_submission_time = None
        self.logger.info("重置连续投递计数")
    
    def clear_history(self) -> None:
        """清除投递历史"""
        self.submission_history.clear()
        self.reset_consecutive_count()
        self.logger.info("清除投递历史")
    
    def configure_peak_hours(self, peak_hours: List[int], multiplier: float = 1.5) -> None:
        """
        配置高峰时段
        
        Args:
            peak_hours: 高峰时段列表（24小时制）
            multiplier: 高峰时段延迟倍数
        """
        self.peak_hours = peak_hours
        self.peak_multiplier = multiplier
        self.logger.info(f"配置高峰时段: {peak_hours}, 倍数: {multiplier}")
    
    def configure_platform_delay(self, platform: str, min_delay: float, max_delay: float) -> None:
        """
        配置平台特定延迟
        
        Args:
            platform: 平台名称
            min_delay: 最小延迟
            max_delay: 最大延迟
        """
        self.platform_delays[platform] = {"min": min_delay, "max": max_delay}
        self.logger.info(f"配置 {platform} 延迟范围: {min_delay}-{max_delay}秒")
