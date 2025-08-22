"""
职位筛选模块
专门用于筛选软件测试相关职位
"""
import re
import logging
from typing import Dict, List, Set, Optional, Any


class JobFilter:
    """职位筛选器"""
    
    def __init__(self, config: Optional[Dict] = None):
        """
        初始化职位筛选器
        
        Args:
            config: 筛选配置
        """
        self.config = config or {}
        self.logger = logging.getLogger(__name__)
        
        # 根据搜索关键词动态设置目标关键词
        search_keywords = self.config.get("search_keywords", ["测试工程师"])

        if any("生产计划" in kw or "计划管理" in kw or "生产管理" in kw for kw in search_keywords):
            # 生产计划管理相关关键词
            self.test_keywords = {
                # 核心计划管理关键词
                "生产计划", "计划管理", "生产管理", "物料管理", "PMC", "PC", "生产调度",
                "生产计划员", "生产计划专员", "生产计划工程师", "计划专员", "计划工程师",
                "物料计划", "物料专员", "物料工程师", "供应链", "MRP", "ERP",
                "生产排程", "排程", "调度", "产能规划", "需求计划", "主生产计划",
                "Production Planning", "Material Planning", "Production Control",
                "Supply Chain", "Manufacturing Planning", "Capacity Planning"
            }
        else:
            # 软件测试相关关键词（必须包含）
            self.test_keywords = {
                # 核心测试关键词
                "测试", "test", "testing", "tester", "qa", "qc",
                # 具体测试职位
                "测试工程师", "测试开发", "软件测试", "QA工程师", "质量保证",
                "自动化测试", "功能测试", "性能测试", "接口测试", "测试专员",
                "测试员", "测试岗", "Quality Assurance", "Test Engineer", "Software Test",
                "Automation Test", "Performance Test", "API Test", "Manual Test",
                "测试经理", "测试主管", "测试负责人", "测试架构师", "测试总监"
            }
        
        # 根据职位类型设置技能关键词（加分项）
        if any("生产计划" in kw or "计划管理" in kw or "生产管理" in kw for kw in search_keywords):
            # 生产计划管理技能关键词
            self.skill_keywords = {
                "SAP", "ERP", "MRP", "MES", "WMS", "APS", "Oracle", "用友", "金蝶",
                "Excel", "数据分析", "Python", "SQL", "Power BI", "Tableau",
                "精益生产", "JIT", "看板", "5S", "六西格玛", "PDCA", "TPM",
                "ISO9001", "TS16949", "供应链管理", "库存管理", "成本控制",
                "产能分析", "需求预测", "物料清单", "BOM", "工艺流程", "生产工艺"
            }
        else:
            # 测试技能关键词
            self.skill_keywords = {
                "selenium", "appium", "postman", "jmeter", "loadrunner", "pytest",
                "unittest", "testng", "cucumber", "robot framework", "cypress",
                "playwright", "webdriver", "api测试", "接口自动化", "ui自动化",
                "python", "java", "javascript", "sql", "linux", "docker",
                "jenkins", "git", "敏捷测试", "黑盒测试", "白盒测试", "灰盒测试"
            }
        
        # 排除关键词（包含这些词的职位将被过滤掉）
        self.exclude_keywords = {
            "销售", "市场", "运营", "客服", "行政", "人事", "财务", "会计",
            "前台", "实习", "兼职", "临时", "外包", "派遣",
            "网络推广", "电话销售", "业务员", "代理", "中介", "保险",
            "房产", "金融", "投资", "理财", "贷款", "信用卡",
            # 2026年相关关键词
            "2026届", "2026年", "2026", "26届"
        }
        
        # 公司类型排除（可选）
        self.exclude_company_types = self.config.get("exclude_company_types", {
            "外包", "派遣", "中介", "培训", "咨询"
        })
        
        # 薪资范围过滤（可选）
        self.min_salary = self.config.get("min_salary", 0)
        self.max_salary = self.config.get("max_salary", 999999)

        # 地点过滤（可选）
        self.allowed_locations = self.config.get("allowed_locations", [])  # 空列表表示不限制地点
        self.excluded_locations = self.config.get("excluded_locations", [])
        
        # HR活跃时间筛选配置
        self.hr_activity_filter_enabled = self.config.get("hr_activity_filter_enabled", True)
        self.max_hr_inactive_days = self.config.get("max_hr_inactive_days", 3)  # 默认3天内活跃
    
    def _extract_salary_range(self, salary_text: str) -> tuple:
        """
        从薪资文本中提取薪资范围
        
        Args:
            salary_text: 薪资文本
            
        Returns:
            tuple: (最低薪资, 最高薪资) 单位：千元
        """
        try:
            # 清理文本
            salary_text = salary_text.lower().replace("k", "").replace("元", "").replace("/月", "")
            
            # 匹配薪资范围模式
            patterns = [
                r'(\d+)-(\d+)',  # 8-15
                r'(\d+)~(\d+)',  # 8~15
                r'(\d+)到(\d+)', # 8到15
                r'(\d+)\s*-\s*(\d+)', # 8 - 15
            ]
            
            for pattern in patterns:
                match = re.search(pattern, salary_text)
                if match:
                    min_sal = int(match.group(1))
                    max_sal = int(match.group(2))
                    return min_sal, max_sal
            
            # 如果没有范围，尝试匹配单个数字
            single_match = re.search(r'(\d+)', salary_text)
            if single_match:
                salary = int(single_match.group(1))
                return salary, salary
            
            return 0, 0
            
        except Exception:
            return 0, 0
    
    def _is_test_related(self, job_title: str, job_description: str = "") -> bool:
        """
        判断职位是否与软件测试相关
        
        Args:
            job_title: 职位标题
            job_description: 职位描述（可选）
            
        Returns:
            bool: 是否为测试相关职位
        """
        # 合并标题和描述进行检查
        text_to_check = (job_title + " " + job_description).lower()
        
        # 检查是否包含测试关键词
        for keyword in self.test_keywords:
            if keyword.lower() in text_to_check:
                return True
        
        return False
    
    def _has_excluded_keywords(self, job_title: str, company_name: str = "") -> bool:
        """
        检查是否包含排除关键词

        Args:
            job_title: 职位标题
            company_name: 公司名称

        Returns:
            bool: 是否包含排除关键词
        """
        # 主要检查职位标题，对公司名称更宽松
        title_to_check = job_title.lower()
        company_to_check = company_name.lower()

        # 检查职位标题中的排除关键词
        for keyword in self.exclude_keywords:
            if keyword.lower() in title_to_check:
                return True

        # 对于公司名称，只检查明确的排除类型，避免误杀科技公司
        strict_company_excludes = {"外包", "派遣", "中介", "培训", "咨询", "保险", "房产"}
        for keyword in strict_company_excludes:
            if keyword.lower() in company_to_check:
                return True

        # 检查公司类型排除
        for company_type in self.exclude_company_types:
            if company_type.lower() in company_name.lower():
                return True

        return False

    def _check_location_filter(self, job_location: str) -> Dict[str, Any]:
        """
        检查地点是否符合筛选条件

        Args:
            job_location: 职位地点

        Returns:
            Dict[str, Any]: 包含筛选结果和原因的字典
        """
        if not job_location:
            return {"passed": True, "reason": "无地点信息，默认通过"}

        job_location_lower = job_location.lower()

        # 检查排除地点
        for excluded in self.excluded_locations:
            if excluded.lower() in job_location_lower:
                return {
                    "passed": False, 
                    "reason": f"地点'{job_location}'在排除列表中(匹配: {excluded})"
                }

        # 如果没有设置允许地点列表，则不限制
        if not self.allowed_locations:
            return {"passed": True, "reason": "未设置允许地点列表，默认通过"}

        # 检查是否在允许地点列表中
        for allowed in self.allowed_locations:
            if allowed.lower() in job_location_lower:
                return {
                    "passed": True, 
                    "reason": f"地点'{job_location}'在允许列表中(匹配: {allowed})"
                }

        return {
            "passed": False, 
            "reason": f"地点'{job_location}'不在允许列表中(允许: {', '.join(self.allowed_locations)})"
        }
    
    def _check_hr_activity_filter(self, hr_activity_time: str) -> bool:
        """
        检查HR活跃时间是否符合筛选条件
        
        Args:
            hr_activity_time: HR活跃时间信息，如"今日活跃"、"3天内活跃"等
            
        Returns:
            bool: 是否通过HR活跃时间筛选
        """
        if not self.hr_activity_filter_enabled:
            return True  # 如果未启用HR活跃时间筛选，默认通过
            
        if hr_activity_time is None:
            # 如果HR活跃时间为None（搜索阶段），跳过筛选，在投递阶段再筛选
            return True
            
        if not hr_activity_time:
            # 如果HR活跃时间为空字符串（投递阶段获取失败），不通过筛选
            return False
            
        hr_activity_time = hr_activity_time.lower()
        
        # 定义活跃时间与天数的映射关系
        activity_days_mapping = {
            '今日活跃': 0,
            '昨日活跃': 1,
            '2天内活跃': 2,
            '3天内活跃': 3,
            '4天内活跃': 4,
            '5天内活跃': 5,
            '6天内活跃': 6,
            '7天内活跃': 7,
            '本周活跃': 7,
            '活跃': 1  # 通用活跃状态，默认按1天处理
        }
        
        # 检查HR活跃时间是否在允许范围内
        for activity_text, days in activity_days_mapping.items():
            if activity_text in hr_activity_time:
                if days <= self.max_hr_inactive_days:
                    self.logger.debug(f"HR活跃时间 '{hr_activity_time}' 通过筛选 (活跃天数: {days}, 最大允许: {self.max_hr_inactive_days})")
                    return True
                else:
                    self.logger.debug(f"HR活跃时间 '{hr_activity_time}' 未通过筛选 (活跃天数: {days}, 最大允许: {self.max_hr_inactive_days})")
                    return False
        
        # 如果没有匹配到已知的活跃时间模式，默认不通过
        self.logger.debug(f"未识别的HR活跃时间格式: '{hr_activity_time}'，不通过筛选")
        return False
    
    def _calculate_relevance_score(self, job_info: Dict[str, str]) -> float:
        """
        计算职位相关性分数
        
        Args:
            job_info: 职位信息
            
        Returns:
            float: 相关性分数 (0-100)
        """
        score = 0.0
        title = job_info.get("title", "").lower()
        description = job_info.get("description", "").lower()
        text_to_check = title + " " + description
        
        # 基础测试关键词匹配 (50分) - 提高基础分数
        test_keyword_matches = 0
        for keyword in self.test_keywords:
            if keyword.lower() in text_to_check:
                test_keyword_matches += 1

        # 至少匹配一个测试关键词就给25分基础分，每多一个再加5分
        if test_keyword_matches > 0:
            score += 25 + min(25, (test_keyword_matches - 1) * 5)
        else:
            score += 0
        
        # 技能关键词匹配 (30分)
        skill_keyword_matches = 0
        for keyword in self.skill_keywords:
            if keyword.lower() in text_to_check:
                skill_keyword_matches += 1
        
        score += min(30, skill_keyword_matches * 3)
        
        # 职位标题权重 (15分) - 调整为更合理的分数
        title_score = 0
        for keyword in self.test_keywords:
            if keyword.lower() in title:
                title_score += 3  # 每个关键词3分

        score += min(15, title_score)
        
        # 薪资合理性 (5分) - 降低薪资权重，更关注职位相关性
        salary_text = job_info.get("salary", "")
        if salary_text:
            min_sal, max_sal = self._extract_salary_range(salary_text)
            if self.min_salary <= min_sal <= self.max_salary:
                score += 5
        
        return min(100, score)
    
    def filter_job(self, job_info: Dict[str, str]) -> Dict[str, Any]:
        """
        筛选单个职位
        
        Args:
            job_info: 职位信息
            
        Returns:
            Dict: 筛选结果，包含是否通过和相关信息
        """
        result = {
            "job": job_info,
            "passed": False,
            "score": 0.0,
            "reasons": []
        }
        
        title = job_info.get("title", "")
        company = job_info.get("company", "")
        salary = job_info.get("salary", "")
        description = job_info.get("description", "")
        location = job_info.get("location", "")
        
        # 1. 检查是否为测试相关职位
        if not self._is_test_related(title, description):
            result["reasons"].append("不是软件测试相关职位")
            return result
        
        # 2. 检查排除关键词
        if self._has_excluded_keywords(title, company):
            result["reasons"].append("包含排除关键词")
            return result
        
        # 3. 检查地点筛选
        location_check = self._check_location_filter(location)
        if not location_check["passed"]:
            result["reasons"].append(location_check["reason"])
            return result

        # 4. 检查薪资范围
        if salary:
            min_sal, max_sal = self._extract_salary_range(salary)
            if max_sal > 0 and (max_sal < self.min_salary or min_sal > self.max_salary):
                result["reasons"].append(f"薪资不在期望范围内: {min_sal}-{max_sal}k")
                return result
        
        # 5. 检查HR活跃时间筛选
        hr_activity_time = job_info.get("hr_activity_time", "")
        if not self._check_hr_activity_filter(hr_activity_time):
            if hr_activity_time:
                result["reasons"].append(f"HR活跃时间不符合要求: {hr_activity_time} (要求{self.max_hr_inactive_days}天内活跃)")
            else:
                result["reasons"].append(f"缺少HR活跃时间信息 (要求{self.max_hr_inactive_days}天内活跃)")
            return result
        
        # 6. 计算相关性分数
        score = self._calculate_relevance_score(job_info)
        result["score"] = score

        # 7. 设置通过阈值（降低默认阈值以包含更多测试职位）
        min_score = self.config.get("min_relevance_score", 20)
        if score >= min_score:
            result["passed"] = True
            result["reasons"].append(f"相关性分数: {score:.1f}")
        else:
            result["reasons"].append(f"相关性分数过低: {score:.1f} < {min_score}")
        
        return result
    
    def filter_jobs(self, jobs: List[Dict[str, str]]) -> List[Dict[str, Any]]:
        """
        批量筛选职位
        
        Args:
            jobs: 职位列表
            
        Returns:
            List[Dict]: 筛选结果列表
        """
        results = []
        passed_count = 0
        
        for job in jobs:
            result = self.filter_job(job)
            results.append(result)
            
            if result["passed"]:
                passed_count += 1
        
        # 筛选完成
        
        return results
    
    def get_filtered_jobs(self, jobs: List[Dict[str, str]]) -> List[Dict[str, str]]:
        """
        获取通过筛选的职位列表
        
        Args:
            jobs: 原始职位列表
            
        Returns:
            List[Dict]: 通过筛选的职位列表
        """
        filter_results = self.filter_jobs(jobs)
        filtered_jobs = [result["job"] for result in filter_results if result["passed"]]
        
        return filtered_jobs
    
    def get_filter_statistics(self, filter_results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        获取筛选统计信息
        
        Args:
            filter_results: 筛选结果列表
            
        Returns:
            Dict: 统计信息
        """
        total_jobs = len(filter_results)
        passed_jobs = len([r for r in filter_results if r["passed"]])
        
        # 统计拒绝原因
        rejection_reasons = {}
        for result in filter_results:
            if not result["passed"]:
                for reason in result["reasons"]:
                    rejection_reasons[reason] = rejection_reasons.get(reason, 0) + 1
        
        # 计算平均分数
        scores = [r["score"] for r in filter_results]
        avg_score = sum(scores) / len(scores) if scores else 0
        
        return {
            "total_jobs": total_jobs,
            "passed_jobs": passed_jobs,
            "pass_rate": passed_jobs / total_jobs if total_jobs > 0 else 0,
            "average_score": avg_score,
            "rejection_reasons": rejection_reasons
        }
