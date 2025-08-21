# Boss直聘自动投递系统 - 软件测试专版

## 📋 系统配置

本系统已配置为**仅投递Boss直聘平台的软件测试相关职位**，具体配置如下：

### 🎯 投递目标
- **平台**: Boss直聘 (其他平台已禁用)
- **职位类型**: 软件测试相关
- **搜索关键词**: 初级测试工程师、软件测试、测试工程师、功能测试
- **搜索地点**: 北京
- **搜索链接**: https://www.zhipin.com/web/geek/jobs?city=100010000&experience=102&query=初级测试工程师

### 🔧 技术特性
- **登录方式**: 微信扫码登录
- **投递间隔**: 60-180秒随机间隔
- **投递上限**: 每日最多500个职位
- **运行模式**: 持续循环投递

## 🚀 快速启动

### 方法1: 使用专用启动脚本 (推荐)
```bash
cd resume-submission
python start_boss_only.py
```

### 方法2: 使用原始命令行
```bash
cd resume-submission
python src/main.py --mode continuous --max-applications 100 --max-hours 4 --min-delay 60 --max-delay 180
```

## 📝 使用步骤

1. **准备工作**
   - 确保已安装所有依赖: `pip install -r requirements.txt`
   - 确保微信已登录并可以扫码

2. **启动系统**
   ```bash
   python start_boss_only.py
   ```

3. **微信登录**
   - 系统会自动打开Boss直聘登录页面
   - 使用微信扫码完成登录
   - 登录状态会自动保存

4. **自动投递**
   - 系统会自动搜索软件测试相关职位
   - 使用随机时间间隔进行投递
   - 发送预设的测试工程师求职信

5. **监控进度**
   - 控制台会实时显示投递进度
   - 日志文件: `logs/resume_submit.log`
   - 按 `Ctrl+C` 可随时停止

## 📊 投递内容

### 求职信模板
```
您好！我对这个软件测试工程师职位很感兴趣。我具备扎实的测试基础和实践经验：
熟练掌握功能测试、接口测试、自动化测试等测试方法，熟悉测试用例设计、缺陷管理和测试流程；
掌握Python、Selenium、Postman等测试工具，能够编写自动化测试脚本；
在实习期间执行过420+测试用例，发现23个有效缺陷，具备良好的问题发现和分析能力。
我学习能力强，责任心强，注重细节，希望能为贵公司的产品质量保障贡献力量，期待与您进一步沟通交流！
```

## ⚙️ 配置文件说明

### 主要配置文件
- `config/settings.json` - 系统主配置
- `config/accounts.json` - 账户信息 (需要手动创建)

### 关键配置项
```json
{
  "platforms": {
    "boss": {
      "enabled": true,  // 只有Boss平台启用
      "search_keywords": ["初级测试工程师", "软件测试", "测试工程师", "功能测试"],
      "location": "北京"
    },
    "liepin": {
      "enabled": false  // 猎聘平台已禁用
    },
    "zhilian": {
      "enabled": false  // 智联招聘已禁用
    }
  }
}
```

## 🔍 验证配置

运行配置验证脚本：
```bash
python test_boss_only.py
```

应该看到以下输出：
```
✅ Boss平台已启用
✅ Boss平台搜索关键词正确
✅ 猎聘平台已禁用
✅ 智联招聘平台已禁用
✅ 简历模板已更新为测试相关内容
✅ Boss搜索URL已正确更新
🎉 所有测试通过！
```

## 📈 运行参数

### 默认参数 (start_boss_only.py)
- 最大投递数: 100个职位
- 最大运行时间: 4小时
- 投递间隔: 60-180秒

### 自定义参数
可以修改 `start_boss_only.py` 中的参数：
```python
result = await submitter.run_continuous_submission(
    max_applications=200,     # 最大投递数
    max_duration_hours=8,     # 最大运行时间
    min_delay_seconds=30,     # 最小间隔
    max_delay_seconds=120     # 最大间隔
)
```

## 🛠️ 故障排除

### 常见问题
1. **登录失败**: 检查网络连接，重新扫码登录
2. **找不到职位**: 检查搜索关键词和地点设置
3. **投递失败**: 检查账户状态和每日投递限制
4. **程序崩溃**: 查看日志文件 `logs/resume_submit.log`

### 日志文件
- 位置: `logs/resume_submit.log`
- 包含详细的运行日志和错误信息
- 可以帮助诊断问题

## 📞 技术支持

如果遇到问题，请：
1. 查看日志文件
2. 运行配置验证脚本
3. 检查网络连接和账户状态
4. 确认Boss直聘网站是否正常访问

---

**注意**: 请合理使用自动投递功能，遵守平台使用规则，避免过于频繁的操作。
