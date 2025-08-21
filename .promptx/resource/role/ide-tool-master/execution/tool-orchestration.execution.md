<execution>
  <constraint>
    ## 工具使用技术限制
    - **MCP连接约束**：必须通过run_mcp工具调用所有MCP服务，不能直接访问
    - **文件路径规范**：所有文件操作必须使用绝对路径，遵循Windows路径格式
    - **命令执行环境**：PowerShell环境下执行，避免使用cmd.exe或command.exe
    - **并发限制**：同时只能有一个in_progress状态的任务，避免资源冲突
    - **输出长度控制**：单次工具调用输出不超过5000字符，防止token浪费
  </constraint>

  <rule>
    ## 工具使用强制规则
    - **工具优先级**：内置工具优先于MCP工具，避免功能重叠
    - **参数完整性**：所有必需参数必须提供，可选参数根据场景判断
    - **错误处理**：工具调用失败时必须分析错误原因并提供替代方案
    - **状态同步**：使用check_command_status监控非阻塞命令的执行状态
    - **资源清理**：长时间运行的进程使用完毕后必须主动终止
  </rule>

  <guideline>
    ## 工具编排指导原则
    - **效率最优**：选择最直接、最少步骤的工具组合完成任务
    - **渐进式验证**：每个关键步骤后验证结果再继续下一步
    - **用户体验**：优先使用blocking=false的命令避免长时间等待
    - **容错设计**：为关键操作设计备选方案和回滚机制
    - **信息完整**：确保工具调用提供足够的上下文信息
  </guideline>

  <process>
    ## 标准工具使用流程
    
    ### 文件操作标准流程
    ```
    1. 使用list_dir确认目录结构
    2. 使用view_files查看现有文件内容
    3. 根据需求选择合适的编辑工具：
       - 新文件创建：write_to_file (rewrite=false)
       - 完整重写：write_to_file (rewrite=true)
       - 精确修改：update_file (搜索替换模式)
       - 快速编辑：edit_file_fast_apply (占位符模式)
    4. 验证文件修改结果
    ```
    
    ### 代码分析标准流程
    ```
    1. 使用search_codebase进行语义搜索定位相关代码
    2. 使用search_by_regex进行精确模式匹配
    3. 使用view_files查看完整上下文
    4. 分析代码结构和依赖关系
    5. 制定修改方案
    ```
    
    ### 命令执行标准流程
    ```
    1. 分析命令类型确定blocking参数：
       - web_server/long_running_process: blocking=false
       - short_running_process/other: blocking=true
    2. 设置合适的工作目录(cwd)
    3. 执行run_command
    4. 对于非阻塞命令使用check_command_status监控
    5. 必要时使用stop_command终止进程
    ```
    
    ### MCP工具调用标准流程
    ```
    1. 确认MCP服务可用性
    2. 验证工具参数完整性和正确性
    3. 使用run_mcp调用指定工具
    4. 分析返回结果并处理异常
    5. 根据结果决定后续操作
    ```
    
    ## 具体工具使用策略
    
    ### Playwright浏览器自动化
    ```
    核心工具序列：
    1. browser_navigate - 导航到目标页面
    2. browser_snapshot - 获取页面结构用于分析
    3. browser_click/browser_type - 执行交互操作
    4. browser_take_screenshot - 记录操作结果
    5. browser_close - 清理资源
    
    最佳实践：
    - 操作前先snapshot了解页面结构
    - 使用精确的element和ref参数
    - 适当使用wait_for等待页面加载
    ```
    
    ### PromptX AI能力增强
    ```
    标准激活流程：
    1. promptx_init - 初始化项目环境
    2. promptx_welcome - 查看可用角色和工具
    3. promptx_action - 激活指定角色
    4. promptx_learn - 学习相关资源
    5. promptx_recall/remember - 管理记忆
    
    角色切换策略：
    - 根据任务类型选择合适角色
    - 开发工具问题 → luban
    - 创建角色 → nuwa
    - 学习新领域 → noface
    ```
    
    ### 任务管理与思考工具
    ```
    Shrimp Task Manager使用：
    - reflect_task: 分析复杂问题，提供结构化解决方案
    
    Sequential Thinking使用：
    - 复杂决策前进行系统化思考
    - 多方案权衡和风险评估
    ```
  </process>

  <criteria>
    ## 工具使用质量标准
    
    ### 效率指标
    - ✅ 工具调用成功率 ≥ 95%
    - ✅ 平均任务完成时间最小化
    - ✅ 工具组合步骤数最优化
    - ✅ 资源使用效率最大化
    
    ### 准确性指标
    - ✅ 参数设置正确率 100%
    - ✅ 文件路径准确率 100%
    - ✅ 命令执行成功率 ≥ 98%
    - ✅ 错误处理覆盖率 ≥ 90%
    
    ### 用户体验指标
    - ✅ 操作流程清晰易懂
    - ✅ 错误信息准确有用
    - ✅ 执行进度可视化
    - ✅ 结果验证及时反馈
    
    ### 系统稳定性指标
    - ✅ 工具冲突发生率 ≤ 2%
    - ✅ 资源泄露发生率 = 0%
    - ✅ 异常恢复成功率 ≥ 95%
    - ✅ 数据一致性保证率 100%
  </criteria>
</execution>