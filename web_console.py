"""
简历自动投递系统Web控制台
提供Web界面来控制和监控投递系统
"""
import asyncio
import json
import os
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, Any

from flask import Flask, render_template, request, jsonify, send_from_directory
import psutil

app = Flask(__name__)

class ResumeSubmissionController:
    """简历投递系统控制器"""
    
    def __init__(self):
        self.process = None
        self.status = "stopped"
        self.start_time = None
        self.stats = {
            "total_applications": 0,
            "successful_applications": 0,
            "failed_applications": 0,
            "current_platform": "",
            "running_time": 0
        }
    
    def start_submission(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """启动投递系统"""
        if self.process and self.process.poll() is None:
            return {"success": False, "message": "系统已在运行中"}
        
        try:
            # 构建命令
            cmd = ["python", "src/main.py"]
            
            if params.get("mode") == "continuous":
                cmd.extend(["--mode", "continuous"])
                cmd.extend(["--max-applications", str(params.get("max_applications", 100))])
                cmd.extend(["--max-hours", str(params.get("max_hours", 12))])
                cmd.extend(["--min-delay", str(params.get("min_delay", 60))])
                cmd.extend(["--max-delay", str(params.get("max_delay", 180))])
            
            # 启动进程
            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                universal_newlines=True
            )
            
            self.status = "running"
            self.start_time = datetime.now()
            
            # 启动监控线程
            threading.Thread(target=self._monitor_process, daemon=True).start()
            
            return {"success": True, "message": "投递系统启动成功"}
            
        except Exception as e:
            return {"success": False, "message": f"启动失败: {str(e)}"}
    
    def stop_submission(self) -> Dict[str, Any]:
        """停止投递系统"""
        if not self.process or self.process.poll() is not None:
            return {"success": False, "message": "系统未在运行"}
        
        try:
            self.process.terminate()
            self.process.wait(timeout=10)
            self.status = "stopped"
            return {"success": True, "message": "投递系统已停止"}
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.status = "stopped"
            return {"success": True, "message": "投递系统已强制停止"}
        except Exception as e:
            return {"success": False, "message": f"停止失败: {str(e)}"}
    
    def get_status(self) -> Dict[str, Any]:
        """获取系统状态"""
        if self.process and self.process.poll() is None:
            self.status = "running"
            if self.start_time:
                self.stats["running_time"] = int((datetime.now() - self.start_time).total_seconds())
        else:
            self.status = "stopped"
        
        return {
            "status": self.status,
            "stats": self.stats,
            "system_info": {
                "cpu_percent": psutil.cpu_percent(),
                "memory_percent": psutil.virtual_memory().percent,
                "disk_percent": psutil.disk_usage('/').percent
            }
        }
    
    def get_logs(self, lines: int = 100) -> list:
        """获取日志"""
        log_file = Path("logs/resume_submit.log")
        if not log_file.exists():
            return []
        
        try:
            with open(log_file, 'r', encoding='utf-8') as f:
                all_lines = f.readlines()
                return all_lines[-lines:] if len(all_lines) > lines else all_lines
        except Exception:
            return []
    
    def _monitor_process(self):
        """监控进程输出"""
        if not self.process:
            return
        
        for line in iter(self.process.stdout.readline, ''):
            if line:
                # 解析日志更新统计信息
                self._parse_log_line(line.strip())
    
    def _parse_log_line(self, line: str):
        """解析日志行更新统计"""
        if "成功投递职位" in line:
            self.stats["successful_applications"] += 1
            self.stats["total_applications"] += 1
        elif "投递失败" in line:
            self.stats["failed_applications"] += 1
            self.stats["total_applications"] += 1
        elif "使用" in line and "平台" in line:
            # 提取当前平台信息
            parts = line.split()
            for i, part in enumerate(parts):
                if part == "使用" and i + 1 < len(parts):
                    self.stats["current_platform"] = parts[i + 1]
                    break

# 全局控制器实例
controller = ResumeSubmissionController()

@app.route('/')
def index():
    """主页"""
    return render_template('index.html')

@app.route('/api/start', methods=['POST'])
def start_submission():
    """启动投递"""
    params = request.json
    result = controller.start_submission(params)
    return jsonify(result)

@app.route('/api/stop', methods=['POST'])
def stop_submission():
    """停止投递"""
    result = controller.stop_submission()
    return jsonify(result)

@app.route('/api/status')
def get_status():
    """获取状态"""
    status = controller.get_status()
    return jsonify(status)

@app.route('/api/logs')
def get_logs():
    """获取日志"""
    lines = request.args.get('lines', 100, type=int)
    logs = controller.get_logs(lines)
    return jsonify({"logs": logs})

@app.route('/api/config')
def get_config():
    """获取配置"""
    try:
        with open('config/settings.json', 'r', encoding='utf-8') as f:
            settings = json.load(f)
        return jsonify({"success": True, "config": settings})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)})

if __name__ == '__main__':
    print("🌐 启动Web控制台...")
    print("📱 访问地址: http://localhost:5000")
    app.run(host='0.0.0.0', port=5000, debug=False)
