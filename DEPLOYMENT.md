# 简历自动投递系统部署指南

## 🚀 快速部署方案

### 方案一：GitHub Actions自动化运行（推荐）

1. **Fork项目到GitHub**
   ```bash
   # 将Gitee项目同步到GitHub
   git clone https://gitee.com/yong-huan1/resume-submission.git
   cd resume-submission
   git remote add github https://github.com/your-username/resume-submission.git
   git push github main
   ```

2. **配置GitHub Secrets**
   - 进入GitHub项目 → Settings → Secrets and variables → Actions
   - 添加Secret：`ACCOUNTS_CONFIG`
   - 内容为你的账户配置JSON：
   ```json
   {
     "boss": {
       "phone": "你的手机号",
       "password": "你的密码"
     },
     "liepin": {
       "phone": "你的手机号", 
       "password": "你的密码"
     },
     "resume": {
       "cover_letter_template": "你的求职信模板"
     }
   }
   ```

3. **手动触发运行**
   - 进入Actions页面
   - 选择"简历自动投递系统"工作流
   - 点击"Run workflow"
   - 设置参数：
     - 运行模式：continuous
     - 最大投递数量：100
     - 最大运行时间：12小时
     - 延迟时间：60-180秒

### 方案二：Docker容器化部署

1. **安装Docker**
   ```bash
   # Ubuntu/Debian
   curl -fsSL https://get.docker.com -o get-docker.sh
   sudo sh get-docker.sh
   
   # 添加用户到docker组
   sudo usermod -aG docker $USER
   ```

2. **克隆项目**
   ```bash
   git clone https://gitee.com/yong-huan1/resume-submission.git
   cd resume-submission
   ```

3. **配置账户信息**
   ```bash
   cp config/accounts.json.template config/accounts.json
   nano config/accounts.json  # 编辑账户信息
   ```

4. **构建并运行**
   ```bash
   # 构建镜像
   docker build -t resume-submission .
   
   # 运行容器
   docker run -d \
     --name resume-submission \
     -v $(pwd)/config:/app/config \
     -v $(pwd)/logs:/app/logs \
     --shm-size=2g \
     resume-submission \
     --mode continuous --max-applications 100 --max-hours 12
   ```

5. **使用docker-compose（推荐）**
   ```bash
   # 启动服务
   docker-compose up -d
   
   # 查看日志
   docker-compose logs -f resume-submission
   
   # 停止服务
   docker-compose down
   ```

### 方案三：云服务器一键部署

1. **准备云服务器**
   - 推荐配置：2核4G，Ubuntu 20.04+
   - 开放端口：22(SSH), 8080(监控面板)

2. **一键部署**
   ```bash
   # 克隆项目
   git clone https://gitee.com/yong-huan1/resume-submission.git
   cd resume-submission
   
   # 运行部署脚本
   chmod +x deploy.sh
   ./deploy.sh
   ```

3. **配置账户信息**
   ```bash
   nano config/accounts.json
   ```

4. **启动系统**
   ```bash
   # 手动运行
   ./start_resume_submission.sh --mode continuous --max-applications 100 --max-hours 12
   
   # 或者作为系统服务运行
   sudo systemctl start resume-submission
   sudo systemctl enable resume-submission  # 开机自启
   ```

### 方案四：Web控制台部署

1. **安装额外依赖**
   ```bash
   pip install flask psutil
   ```

2. **启动Web控制台**
   ```bash
   python web_console.py
   ```

3. **访问控制台**
   - 打开浏览器访问：http://localhost:5000
   - 在Web界面中配置和控制投递系统

## 🔧 高级配置

### 定时任务配置

```bash
# 编辑crontab
crontab -e

# 添加定时任务（每天上午9点运行4小时）
0 9 * * * cd /path/to/resume-submission && ./start_resume_submission.sh --mode continuous --max-applications 50 --max-hours 4

# 每天下午2点运行4小时
0 14 * * * cd /path/to/resume-submission && ./start_resume_submission.sh --mode continuous --max-applications 50 --max-hours 4
```

### 监控和告警

```bash
# 创建监控脚本
cat > monitor.sh << 'EOF'
#!/bin/bash
LOG_FILE="logs/resume_submit.log"
if [ -f "$LOG_FILE" ]; then
    SUCCESS_COUNT=$(grep "成功投递" "$LOG_FILE" | wc -l)
    FAIL_COUNT=$(grep "投递失败" "$LOG_FILE" | wc -l)
    echo "今日投递统计: 成功 $SUCCESS_COUNT, 失败 $FAIL_COUNT"
fi
EOF

chmod +x monitor.sh
```

### 多账户轮换

```json
{
  "accounts": [
    {
      "boss": {"phone": "账户1", "password": "密码1"},
      "liepin": {"phone": "账户1", "password": "密码1"}
    },
    {
      "boss": {"phone": "账户2", "password": "密码2"},
      "liepin": {"phone": "账户2", "password": "密码2"}
    }
  ],
  "rotation_interval": 3600
}
```

## 📊 运行参数说明

### 持续投递模式参数

```bash
python src/main.py --mode continuous \
  --max-applications 100 \    # 最大投递数量
  --max-hours 12 \            # 最大运行时间(小时)
  --min-delay 60 \            # 最小延迟时间(秒)
  --max-delay 180             # 最大延迟时间(秒)
```

### 推荐配置

- **日常使用**：`--max-applications 50 --max-hours 8 --min-delay 30 --max-delay 120`
- **高强度投递**：`--max-applications 100 --max-hours 12 --min-delay 60 --max-delay 180`
- **测试模式**：`--max-applications 10 --max-hours 1 --min-delay 10 --max-delay 30`

## 🛡️ 安全建议

1. **账户安全**
   - 使用专门的求职账户
   - 定期更换密码
   - 启用两步验证

2. **服务器安全**
   - 使用SSH密钥登录
   - 配置防火墙
   - 定期更新系统

3. **数据保护**
   - 定期备份配置文件
   - 清理敏感日志
   - 使用HTTPS访问

## 🔍 故障排除

### 常见问题

1. **浏览器启动失败**
   ```bash
   # 安装缺失的依赖
   sudo apt-get install -y xvfb
   playwright install-deps chromium
   ```

2. **权限问题**
   ```bash
   # 修复文件权限
   chmod +x start_resume_submission.sh
   chown -R $USER:$USER logs/ config/
   ```

3. **内存不足**
   ```bash
   # 增加swap空间
   sudo fallocate -l 2G /swapfile
   sudo chmod 600 /swapfile
   sudo mkswap /swapfile
   sudo swapon /swapfile
   ```

### 日志查看

```bash
# 实时查看日志
tail -f logs/resume_submit.log

# 查看系统服务日志
sudo journalctl -u resume-submission -f

# 查看Docker容器日志
docker logs -f resume-submission
```

## 📞 技术支持

如遇到部署问题，请：

1. 查看项目Issues：https://gitee.com/yong-huan1/resume-submission/issues
2. 提供详细的错误日志和系统信息
3. 说明使用的部署方案和配置

---

**注意**：请遵守各招聘平台的使用条款，合理控制投递频率，避免对平台造成过大压力。
