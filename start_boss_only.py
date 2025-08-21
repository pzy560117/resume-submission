#!/usr/bin/env python3
"""
Boss直聘自动投递启动脚本
只投递Boss直聘平台的软件测试相关职位
"""
import asyncio
import sys
import os
from pathlib import Path

# 添加项目根目录到Python路径
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from src.main import ResumeAutoSubmitter

async def main():
    """主函数"""
    print("=" * 60)
    print("🚀 Boss直聘自动投递系统")
    print("=" * 60)
    print("📋 配置信息:")
    print("   - 平台: Boss直聘 (仅此平台)")
    print("   - 搜索关键词: 初级测试工程师、软件测试、测试工程师、功能测试")
    print("   - 搜索地点: 北京")
    print("   - 搜索链接: https://www.zhipin.com/web/geek/jobs?city=100010000&experience=102&query=初级测试工程师")
    print("   - 投递方式: 微信登录 + 随机时间间隔投递")
    print("=" * 60)
    
    try:
        # 创建投递系统实例
        submitter = ResumeAutoSubmitter.from_config_files()
        
        print("\n🔧 初始化平台...")
        # 初始化平台
        if not await submitter.init_platforms():
            print("❌ 平台初始化失败")
            return 1
        
        print("✅ 平台初始化成功")
        print("\n🎯 开始持续投递模式...")
        print("💡 提示: 按 Ctrl+C 可随时停止")
        print("-" * 60)
        
        # 运行持续投递 - 使用合理的参数
        result = await submitter.run_continuous_submission(
            max_applications=100,      # 最大投递100个职位
            max_duration_hours=4,      # 最大运行4小时
            min_delay_seconds=60,      # 最小间隔60秒
            max_delay_seconds=180      # 最大间隔180秒
        )
        
        # 输出结果
        print("\n" + "=" * 60)
        print("📊 投递结果统计")
        print("=" * 60)
        
        if "error" in result:
            print(f"❌ 错误: {result['error']}")
            return 1
        else:
            print(f"📈 总投递数: {result.get('total_applications', 0)}")
            print(f"✅ 成功投递数: {result.get('successful_applications', 0)}")
            print(f"📊 成功率: {result.get('success_rate', 0):.2f}%")
            print(f"⏱️ 运行时间: {result.get('duration_minutes', 0):.1f} 分钟")
            print(f"🕐 开始时间: {result.get('start_time', 'N/A')}")
            print(f"🕐 结束时间: {result.get('end_time', 'N/A')}")
            
            if result.get('successful_applications', 0) > 0:
                print(f"\n🎉 成功投递了 {result.get('successful_applications', 0)} 个软件测试职位！")
            else:
                print("\n⚠️ 未成功投递任何职位，请检查:")
                print("   1. 网络连接是否正常")
                print("   2. 微信登录是否成功")
                print("   3. 是否有符合条件的职位")
        
        return 0
        
    except KeyboardInterrupt:
        print("\n\n⏹️ 用户手动停止程序")
        print("👋 感谢使用Boss直聘自动投递系统！")
        return 0
    except Exception as e:
        print(f"\n❌ 程序运行失败: {e}")
        print("\n🔧 故障排除建议:")
        print("   1. 检查网络连接")
        print("   2. 确认配置文件正确")
        print("   3. 检查账户信息")
        print("   4. 查看日志文件: logs/resume_submit.log")
        return 1

if __name__ == "__main__":
    print("正在启动Boss直聘自动投递系统...")
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
