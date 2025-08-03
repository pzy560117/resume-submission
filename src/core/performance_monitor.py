"""
性能监控模块
用于跟踪系统投递成功率、错误率等关键指标
"""

import time
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, asdict
import logging


@dataclass
class ApplicationAttempt:
    """投递尝试记录"""
    timestamp: str
    platform: str
    job_title: str
    job_company: str
    job_location: str
    success: bool
    error_type: Optional[str] = None
    error_message: Optional[str] = None
    duration_seconds: float = 0.0
    retry_count: int = 0


class PerformanceMonitor:
    """性能监控器"""
    
    def __init__(self, data_dir: str = "logs"):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(exist_ok=True)
        
        self.metrics_file = self.data_dir / "performance_metrics.json"
        self.attempts_file = self.data_dir / "application_attempts.json"
        
        self.logger = logging.getLogger(__name__)
        
        # 当前会话统计
        self.session_stats = {
            "session_start": datetime.now().isoformat(),
            "total_attempts": 0,
            "successful_applications": 0,
            "timeout_errors": 0,
            "already_applied": 0,
            "button_not_found": 0,
            "chat_failures": 0,
            "platform_errors": {},
            "average_duration": 0.0,
            "attempts_by_platform": {}
        }
        
        # 加载历史数据
        self._load_historical_data()
    
    def log_attempt_result(self, platform: str, job_info: Dict[str, str], 
                          success: bool, duration: float = 0.0, 
                          error_type: str = None, error_message: str = None,
                          retry_count: int = 0):
        """
        记录投递尝试结果
        
        Args:
            platform: 平台名称
            job_info: 职位信息
            success: 是否成功
            duration: 耗时（秒）
            error_type: 错误类型
            error_message: 错误消息
            retry_count: 重试次数
        """
        attempt = ApplicationAttempt(
            timestamp=datetime.now().isoformat(),
            platform=platform,
            job_title=job_info.get("title", "未知"),
            job_company=job_info.get("company", "未知"),
            job_location=job_info.get("location", "未知"),
            success=success,
            error_type=error_type,
            error_message=error_message,
            duration_seconds=duration,
            retry_count=retry_count
        )
        
        # 更新会话统计
        self._update_session_stats(attempt)
        
        # 保存到文件
        self._save_attempt(attempt)
        
        self.logger.info(f"记录投递尝试: {platform} - {job_info.get('title')} - {'成功' if success else '失败'}")
    
    def _update_session_stats(self, attempt: ApplicationAttempt):
        """更新会话统计"""
        self.session_stats["total_attempts"] += 1
        
        if attempt.success:
            self.session_stats["successful_applications"] += 1
        
        # 错误类型统计
        if attempt.error_type:
            if attempt.error_type == "timeout":
                self.session_stats["timeout_errors"] += 1
            elif attempt.error_type == "already_applied":
                self.session_stats["already_applied"] += 1
            elif attempt.error_type == "button_not_found":
                self.session_stats["button_not_found"] += 1
            elif attempt.error_type == "chat_failure":
                self.session_stats["chat_failures"] += 1
        
        # 平台统计
        if attempt.platform not in self.session_stats["attempts_by_platform"]:
            self.session_stats["attempts_by_platform"][attempt.platform] = {
                "total": 0, "success": 0
            }
        
        self.session_stats["attempts_by_platform"][attempt.platform]["total"] += 1
        if attempt.success:
            self.session_stats["attempts_by_platform"][attempt.platform]["success"] += 1
        
        # 平台错误统计
        if attempt.error_type and not attempt.success:
            if attempt.platform not in self.session_stats["platform_errors"]:
                self.session_stats["platform_errors"][attempt.platform] = {}
            
            error_key = attempt.error_type
            if error_key not in self.session_stats["platform_errors"][attempt.platform]:
                self.session_stats["platform_errors"][attempt.platform][error_key] = 0
            self.session_stats["platform_errors"][attempt.platform][error_key] += 1
    
    def get_success_rate(self, platform: str = None) -> float:
        """
        获取投递成功率
        
        Args:
            platform: 平台名称，None表示全部平台
            
        Returns:
            float: 成功率（0-100）
        """
        if platform:
            platform_stats = self.session_stats["attempts_by_platform"].get(platform, {})
            total = platform_stats.get("total", 0)
            success = platform_stats.get("success", 0)
        else:
            total = self.session_stats["total_attempts"]
            success = self.session_stats["successful_applications"]
        
        if total == 0:
            return 0.0
        
        return (success / total) * 100
    
    def get_error_rate(self, error_type: str) -> float:
        """
        获取特定错误类型的错误率
        
        Args:
            error_type: 错误类型
            
        Returns:
            float: 错误率（0-100）
        """
        total = self.session_stats["total_attempts"]
        if total == 0:
            return 0.0
        
        error_count = self.session_stats.get(error_type, 0)
        return (error_count / total) * 100
    
    def get_performance_summary(self) -> Dict[str, Any]:
        """
        获取性能摘要
        
        Returns:
            Dict: 性能摘要
        """
        total_attempts = self.session_stats["total_attempts"]
        
        summary = {
            "session_duration_minutes": self._get_session_duration_minutes(),
            "total_attempts": total_attempts,
            "overall_success_rate": self.get_success_rate(),
            "timeout_error_rate": self.get_error_rate("timeout_errors"),
            "already_applied_rate": self.get_error_rate("already_applied"),
            "button_not_found_rate": self.get_error_rate("button_not_found"),
            "chat_failure_rate": self.get_error_rate("chat_failures"),
            "platform_performance": {}
        }
        
        # 各平台性能
        for platform, stats in self.session_stats["attempts_by_platform"].items():
            platform_total = stats["total"]
            platform_success = stats["success"]
            platform_success_rate = (platform_success / platform_total * 100) if platform_total > 0 else 0
            
            summary["platform_performance"][platform] = {
                "attempts": platform_total,
                "success_rate": platform_success_rate,
                "errors": self.session_stats["platform_errors"].get(platform, {})
            }
        
        return summary
    
    def _get_session_duration_minutes(self) -> float:
        """获取会话持续时间（分钟）"""
        session_start = datetime.fromisoformat(self.session_stats["session_start"])
        duration = datetime.now() - session_start
        return duration.total_seconds() / 60
    
    def _save_attempt(self, attempt: ApplicationAttempt):
        """保存投递尝试记录"""
        try:
            # 读取现有记录
            attempts = []
            if self.attempts_file.exists():
                with open(self.attempts_file, 'r', encoding='utf-8') as f:
                    attempts = json.load(f)
            
            # 添加新记录
            attempts.append(asdict(attempt))
            
            # 保持最近1000条记录
            if len(attempts) > 1000:
                attempts = attempts[-1000:]
            
            # 保存到文件
            with open(self.attempts_file, 'w', encoding='utf-8') as f:
                json.dump(attempts, f, ensure_ascii=False, indent=2)
                
        except Exception as e:
            self.logger.error(f"保存投递记录失败: {e}")
    
    def _load_historical_data(self):
        """加载历史数据"""
        try:
            if self.metrics_file.exists():
                with open(self.metrics_file, 'r', encoding='utf-8') as f:
                    historical_data = json.load(f)
                    # 这里可以加载历史统计数据
                    
        except Exception as e:
            self.logger.warning(f"加载历史数据失败: {e}")
    
    def save_session_metrics(self):
        """保存会话指标"""
        try:
            metrics = {
                "last_session": self.session_stats,
                "saved_at": datetime.now().isoformat()
            }
            
            with open(self.metrics_file, 'w', encoding='utf-8') as f:
                json.dump(metrics, f, ensure_ascii=False, indent=2)
                
            self.logger.info("会话指标已保存")
            
        except Exception as e:
            self.logger.error(f"保存会话指标失败: {e}")
    
    def print_performance_report(self):
        """打印性能报告"""
        summary = self.get_performance_summary()
        
        print("\n" + "="*60)
        print("📊 系统性能报告")
        print("="*60)
        
        print(f"会话时长: {summary['session_duration_minutes']:.1f} 分钟")
        print(f"总投递尝试: {summary['total_attempts']}")
        print(f"整体成功率: {summary['overall_success_rate']:.1f}%")
        
        print("\n错误率统计:")
        print(f"  超时错误率: {summary['timeout_error_rate']:.1f}%")
        print(f"  重复投递率: {summary['already_applied_rate']:.1f}%")
        print(f"  按钮未找到率: {summary['button_not_found_rate']:.1f}%")
        print(f"  聊天失败率: {summary['chat_failure_rate']:.1f}%")
        
        print("\n各平台性能:")
        for platform, perf in summary['platform_performance'].items():
            print(f"  {platform}:")
            print(f"    投递次数: {perf['attempts']}")
            print(f"    成功率: {perf['success_rate']:.1f}%")
            if perf['errors']:
                print(f"    主要错误: {perf['errors']}")
        
        # 性能评估
        overall_rate = summary['overall_success_rate']
        if overall_rate >= 70:
            print("\n🎉 系统性能优秀！")
        elif overall_rate >= 50:
            print("\n✅ 系统性能良好，还有提升空间")
        else:
            print("\n⚠️ 系统性能需要优化")
