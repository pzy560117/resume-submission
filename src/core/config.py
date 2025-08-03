"""
配置管理模块
"""
import json
import os
import logging
from typing import Dict, Any, Optional, List
from pathlib import Path


class ConfigManager:
    """配置管理器"""
    
    def __init__(self, config_dir: str = "config"):
        """
        初始化配置管理器
        
        Args:
            config_dir: 配置文件目录
        """
        self.config_dir = Path(config_dir)
        self.settings: Dict[str, Any] = {}
        self.accounts: Dict[str, Any] = {}
        self.logger = logging.getLogger(__name__)
        
        # 确保配置目录存在
        self.config_dir.mkdir(exist_ok=True)
    
    def load_settings(self, settings_file: str = "settings.json") -> Dict[str, Any]:
        """
        加载设置配置
        
        Args:
            settings_file: 设置文件名
            
        Returns:
            Dict: 设置配置
        """
        settings_path = self.config_dir / settings_file
        
        try:
            if settings_path.exists():
                with open(settings_path, 'r', encoding='utf-8') as f:
                    self.settings = json.load(f)
                self.logger.info(f"成功加载设置配置: {settings_path}")
            else:
                self.logger.warning(f"设置文件不存在: {settings_path}")
                self.settings = self._get_default_settings()
                self.save_settings(settings_file)
                
        except json.JSONDecodeError as e:
            self.logger.error(f"设置文件JSON格式错误: {e}")
            self.settings = self._get_default_settings()
        except Exception as e:
            self.logger.error(f"加载设置文件失败: {e}")
            self.settings = self._get_default_settings()
        
        return self.settings
    
    def load_accounts(self, accounts_file: str = "accounts.json") -> Dict[str, Any]:
        """
        加载账户配置
        
        Args:
            accounts_file: 账户文件名
            
        Returns:
            Dict: 账户配置
        """
        accounts_path = self.config_dir / accounts_file
        
        try:
            if accounts_path.exists():
                with open(accounts_path, 'r', encoding='utf-8') as f:
                    self.accounts = json.load(f)
                self.logger.info(f"成功加载账户配置: {accounts_path}")
            else:
                self.logger.warning(f"账户文件不存在: {accounts_path}")
                self.accounts = self._get_default_accounts()
                
        except json.JSONDecodeError as e:
            self.logger.error(f"账户文件JSON格式错误: {e}")
            self.accounts = {}
        except Exception as e:
            self.logger.error(f"加载账户文件失败: {e}")
            self.accounts = {}
        
        return self.accounts
    
    def save_settings(self, settings_file: str = "settings.json") -> bool:
        """
        保存设置配置
        
        Args:
            settings_file: 设置文件名
            
        Returns:
            bool: 保存是否成功
        """
        settings_path = self.config_dir / settings_file
        
        try:
            with open(settings_path, 'w', encoding='utf-8') as f:
                json.dump(self.settings, f, ensure_ascii=False, indent=2)
            self.logger.info(f"成功保存设置配置: {settings_path}")
            return True
        except Exception as e:
            self.logger.error(f"保存设置文件失败: {e}")
            return False
    
    def save_accounts(self, accounts_file: str = "accounts.json") -> bool:
        """
        保存账户配置
        
        Args:
            accounts_file: 账户文件名
            
        Returns:
            bool: 保存是否成功
        """
        accounts_path = self.config_dir / accounts_file
        
        try:
            with open(accounts_path, 'w', encoding='utf-8') as f:
                json.dump(self.accounts, f, ensure_ascii=False, indent=2)
            self.logger.info(f"成功保存账户配置: {accounts_path}")
            return True
        except Exception as e:
            self.logger.error(f"保存账户文件失败: {e}")
            return False
    
    def get_platform_config(self, platform: str) -> Optional[Dict[str, Any]]:
        """
        获取平台配置
        
        Args:
            platform: 平台名称
            
        Returns:
            Optional[Dict]: 平台配置
        """
        platforms = self.settings.get("platforms", {})
        return platforms.get(platform)
    
    def get_platform_account(self, platform: str) -> Optional[Dict[str, str]]:
        """
        获取平台账户信息
        
        Args:
            platform: 平台名称
            
        Returns:
            Optional[Dict]: 账户信息
        """
        return self.accounts.get(platform)
    
    def is_platform_enabled(self, platform: str) -> bool:
        """
        检查平台是否启用
        
        Args:
            platform: 平台名称
            
        Returns:
            bool: 是否启用
        """
        platform_config = self.get_platform_config(platform)
        if platform_config:
            return platform_config.get("enabled", False)
        return False
    
    def get_general_config(self) -> Dict[str, Any]:
        """
        获取通用配置
        
        Returns:
            Dict: 通用配置
        """
        return self.settings.get("general", {})
    
    def get_logging_config(self) -> Dict[str, Any]:
        """
        获取日志配置
        
        Returns:
            Dict: 日志配置
        """
        return self.settings.get("logging", {})
    
    def update_setting(self, key_path: str, value: Any) -> bool:
        """
        更新设置值
        
        Args:
            key_path: 配置路径，如 "general.max_concurrent_threads"
            value: 新值
            
        Returns:
            bool: 更新是否成功
        """
        try:
            keys = key_path.split('.')
            current = self.settings
            
            # 导航到目标位置
            for key in keys[:-1]:
                if key not in current:
                    current[key] = {}
                current = current[key]
            
            # 设置值
            current[keys[-1]] = value
            self.logger.info(f"更新配置: {key_path} = {value}")
            return True
            
        except Exception as e:
            self.logger.error(f"更新配置失败: {e}")
            return False
    
    def validate_config(self) -> List[str]:
        """
        验证配置完整性
        
        Returns:
            List[str]: 错误信息列表
        """
        errors = []
        
        # 检查必要的配置项
        required_general = ["max_concurrent_threads", "timeout_seconds"]
        general_config = self.get_general_config()
        
        for key in required_general:
            if key not in general_config:
                errors.append(f"缺少通用配置项: {key}")
        
        # 检查平台配置
        platforms = self.settings.get("platforms", {})
        for platform_name, platform_config in platforms.items():
            if platform_config.get("enabled", False):
                required_platform = ["base_url", "login_url", "selectors"]
                for key in required_platform:
                    if key not in platform_config:
                        errors.append(f"平台 {platform_name} 缺少配置项: {key}")
                
                # 检查账户信息
                account = self.get_platform_account(platform_name)
                if not account:
                    errors.append(f"平台 {platform_name} 缺少账户信息")
        
        return errors
    
    def _get_default_settings(self) -> Dict[str, Any]:
        """获取默认设置"""
        return {
            "general": {
                "max_concurrent_threads": 3,
                "request_delay_min": 2,
                "request_delay_max": 5,
                "retry_attempts": 3,
                "timeout_seconds": 30,
                "headless": False,
                "debug_mode": True
            },
            "platforms": {
                "boss": {
                    "enabled": False,
                    "base_url": "https://www.zhipin.com",
                    "login_url": "https://login.zhipin.com",
                    "search_keywords": ["测试工程师"],
                    "location": "全国",
                    "max_applications_per_day": 50
                },
                "job51": {
                    "enabled": False,
                    "base_url": "https://www.51job.com",
                    "login_url": "https://login.51job.com",
                    "search_keywords": ["测试工程师"],
                    "location": "全国",
                    "max_applications_per_day": 50
                },
                "liepin": {
                    "enabled": False,
                    "base_url": "https://www.liepin.com",
                    "login_url": "https://passport.liepin.com",
                    "search_keywords": ["测试工程师"],
                    "location": "全国",
                    "max_applications_per_day": 50
                }
            },
            "logging": {
                "level": "INFO",
                "format": "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
                "file_path": "logs/resume_submit.log",
                "max_file_size": "10MB",
                "backup_count": 5
            }
        }
    
    def _get_default_accounts(self) -> Dict[str, Any]:
        """获取默认账户配置"""
        return {
            "boss": {
                "phone": "",
                "password": ""
            },
            "job51": {
                "username": "",
                "password": ""
            },
            "liepin": {
                "phone": "",
                "password": ""
            }
        }
