"""
日志系统模块
"""
import logging
import logging.handlers
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional


class Logger:
    """日志管理器"""
    
    def __init__(self, config: Dict[str, Any]):
        """
        初始化日志管理器
        
        Args:
            config: 日志配置
        """
        self.config = config
        self.logger = None
        self._setup_logger()
    
    def _setup_logger(self):
        """设置日志器"""
        # 获取配置
        log_level = self.config.get("level", "INFO")
        log_format = self.config.get("format", "%(asctime)s - %(name)s - %(levelname)s - %(message)s")
        log_file = self.config.get("file_path", "logs/resume_submit.log")
        max_file_size = self.config.get("max_file_size", "10MB")
        backup_count = self.config.get("backup_count", 5)
        
        # 创建日志目录
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        
        # 创建根日志器
        self.logger = logging.getLogger("resume_auto_submit")
        self.logger.setLevel(getattr(logging, log_level.upper()))
        
        # 清除现有处理器
        self.logger.handlers.clear()
        
        # 创建格式化器
        formatter = logging.Formatter(log_format)
        
        # 添加控制台处理器
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(getattr(logging, log_level.upper()))
        console_handler.setFormatter(formatter)
        self.logger.addHandler(console_handler)
        
        # 添加文件处理器（带轮转）
        try:
            # 解析文件大小
            max_bytes = self._parse_file_size(max_file_size)
            
            file_handler = logging.handlers.RotatingFileHandler(
                log_file,
                maxBytes=max_bytes,
                backupCount=backup_count,
                encoding='utf-8'
            )
            file_handler.setLevel(getattr(logging, log_level.upper()))
            file_handler.setFormatter(formatter)
            self.logger.addHandler(file_handler)
            
        except Exception as e:
            self.logger.error(f"创建文件日志处理器失败: {e}")
        
        # 设置第三方库日志级别
        self._configure_third_party_loggers()
        
        self.logger.info("日志系统初始化完成")
    
    def _parse_file_size(self, size_str: str) -> int:
        """
        解析文件大小字符串
        
        Args:
            size_str: 大小字符串，如 "10MB"
            
        Returns:
            int: 字节数
        """
        size_str = size_str.upper().strip()
        
        if size_str.endswith('KB'):
            return int(size_str[:-2]) * 1024
        elif size_str.endswith('MB'):
            return int(size_str[:-2]) * 1024 * 1024
        elif size_str.endswith('GB'):
            return int(size_str[:-2]) * 1024 * 1024 * 1024
        else:
            # 默认为字节
            return int(size_str)
    
    def _configure_third_party_loggers(self):
        """配置第三方库日志级别"""
        # 设置Playwright日志级别
        logging.getLogger("playwright").setLevel(logging.WARNING)

        # 设置urllib3日志级别
        logging.getLogger("urllib3").setLevel(logging.WARNING)

        # 设置其他常见库的日志级别
        third_party_loggers = [
            "requests",
            "asyncio",
            "concurrent.futures",
            "selenium"
        ]

        for logger_name in third_party_loggers:
            logging.getLogger(logger_name).setLevel(logging.WARNING)

        # 强制启用我们自己模块的DEBUG日志
        our_modules = [
            "resume_auto_submit.platforms.boss",
            "resume_auto_submit.platforms",
            "src.platforms.boss",
            "src.platforms",
            "resume_auto_submit.core",
            "src.core"
        ]

        current_level = self.logger.level
        for module_name in our_modules:
            module_logger = logging.getLogger(module_name)
            module_logger.setLevel(current_level)
            # 确保模块日志器使用相同的处理器
            if not module_logger.handlers:
                module_logger.handlers = self.logger.handlers.copy()
                module_logger.propagate = True
    
    def get_logger(self, name: Optional[str] = None) -> logging.Logger:
        """
        获取日志器
        
        Args:
            name: 日志器名称
            
        Returns:
            logging.Logger: 日志器实例
        """
        if name:
            return logging.getLogger(f"resume_auto_submit.{name}")
        return self.logger
    
    def log_platform_action(self, platform: str, action: str, message: str, level: str = "INFO"):
        """
        记录平台操作日志
        
        Args:
            platform: 平台名称
            action: 操作类型
            message: 日志消息
            level: 日志级别
        """
        logger = self.get_logger(f"platforms.{platform}")
        log_message = f"[{action}] {message}"
        
        getattr(logger, level.lower())(log_message)
    
    def log_job_application(self, platform: str, job_title: str, company: str, success: bool, message: str = ""):
        """
        记录职位投递日志
        
        Args:
            platform: 平台名称
            job_title: 职位标题
            company: 公司名称
            success: 是否成功
            message: 附加消息
        """
        logger = self.get_logger(f"applications.{platform}")
        
        status = "成功" if success else "失败"
        log_message = f"投递{status}: {job_title} - {company}"
        
        if message:
            log_message += f" | {message}"
        
        if success:
            logger.info(log_message)
        else:
            logger.warning(log_message)
    
    def log_statistics(self, stats: Dict[str, Any]):
        """
        记录统计信息
        
        Args:
            stats: 统计数据
        """
        logger = self.get_logger("statistics")
        
        logger.info("=== 投递统计 ===")
        logger.info(f"总职位数: {stats.get('total_jobs_found', 0)}")
        logger.info(f"总投递数: {stats.get('total_applications_sent', 0)}")
        logger.info(f"成功率: {stats.get('overall_success_rate', 0):.2%}")
        
        platform_results = stats.get('platform_results', [])
        for result in platform_results:
            platform = result.get('platform', 'Unknown')
            jobs_found = result.get('jobs_found', 0)
            applications_sent = result.get('applications_sent', 0)
            success_rate = result.get('success_rate', 0)
            
            logger.info(f"{platform}: 找到{jobs_found}个职位，投递{applications_sent}个，成功率{success_rate:.2%}")
    
    def log_error_with_context(self, error: Exception, context: Dict[str, Any]):
        """
        记录带上下文的错误日志
        
        Args:
            error: 异常对象
            context: 上下文信息
        """
        logger = self.get_logger("errors")
        
        logger.error(f"错误类型: {type(error).__name__}")
        logger.error(f"错误消息: {str(error)}")
        
        for key, value in context.items():
            logger.error(f"上下文 {key}: {value}")
        
        # 记录异常堆栈
        logger.exception("异常堆栈:")
    
    def create_session_log(self) -> str:
        """
        创建会话日志文件
        
        Returns:
            str: 会话日志文件路径
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        session_log_file = f"logs/session_{timestamp}.log"
        
        # 确保目录存在
        Path(session_log_file).parent.mkdir(parents=True, exist_ok=True)
        
        # 创建会话日志处理器
        session_handler = logging.FileHandler(session_log_file, encoding='utf-8')
        session_handler.setLevel(logging.DEBUG)
        
        formatter = logging.Formatter(
            "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
        )
        session_handler.setFormatter(formatter)
        
        # 添加到根日志器
        self.logger.addHandler(session_handler)
        
        self.logger.info(f"创建会话日志文件: {session_log_file}")
        return session_log_file
    
    def set_debug_mode(self, enabled: bool):
        """
        设置调试模式
        
        Args:
            enabled: 是否启用调试模式
        """
        level = logging.DEBUG if enabled else logging.INFO
        
        self.logger.setLevel(level)
        for handler in self.logger.handlers:
            handler.setLevel(level)
        
        self.logger.info(f"调试模式: {'启用' if enabled else '禁用'}")
    
    def cleanup_old_logs(self, days: int = 7):
        """
        清理旧日志文件
        
        Args:
            days: 保留天数
        """
        try:
            log_dir = Path("logs")
            if not log_dir.exists():
                return
            
            cutoff_time = datetime.now().timestamp() - (days * 24 * 60 * 60)
            
            deleted_count = 0
            for log_file in log_dir.glob("*.log*"):
                if log_file.stat().st_mtime < cutoff_time:
                    log_file.unlink()
                    deleted_count += 1
            
            if deleted_count > 0:
                self.logger.info(f"清理了 {deleted_count} 个旧日志文件")
                
        except Exception as e:
            self.logger.error(f"清理日志文件失败: {e}")


def setup_logging(config: Dict[str, Any]) -> Logger:
    """
    设置日志系统
    
    Args:
        config: 日志配置
        
    Returns:
        Logger: 日志管理器实例
    """
    return Logger(config)
