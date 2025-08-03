#!/bin/bash

# 简历自动投递系统一键部署脚本
# 适用于Ubuntu/Debian系统

set -e

echo "🚀 开始部署简历自动投递系统..."

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# 检查是否为root用户
if [[ $EUID -eq 0 ]]; then
   echo -e "${RED}请不要使用root用户运行此脚本${NC}"
   exit 1
fi

# 更新系统
echo -e "${YELLOW}📦 更新系统包...${NC}"
sudo apt-get update

# 安装Python 3.11
echo -e "${YELLOW}🐍 安装Python 3.11...${NC}"
sudo apt-get install -y software-properties-common
sudo add-apt-repository ppa:deadsnakes/ppa -y
sudo apt-get update
sudo apt-get install -y python3.11 python3.11-pip python3.11-venv

# 安装系统依赖
echo -e "${YELLOW}📚 安装系统依赖...${NC}"
sudo apt-get install -y \
    wget \
    curl \
    git \
    xvfb \
    fonts-liberation \
    libasound2 \
    libatk-bridge2.0-0 \
    libatk1.0-0 \
    libatspi2.0-0 \
    libcups2 \
    libdbus-1-3 \
    libdrm2 \
    libgtk-3-0 \
    libnspr4 \
    libnss3 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxrandr2 \
    libxss1 \
    libxtst6

# 创建虚拟环境
echo -e "${YELLOW}🏗️ 创建Python虚拟环境...${NC}"
python3.11 -m venv venv
source venv/bin/activate

# 安装Python依赖
echo -e "${YELLOW}📦 安装Python依赖...${NC}"
pip install --upgrade pip
pip install -r requirements.txt

# 安装Playwright浏览器
echo -e "${YELLOW}🌐 安装Playwright浏览器...${NC}"
playwright install chromium
playwright install-deps chromium

# 创建配置文件
echo -e "${YELLOW}⚙️ 创建配置文件...${NC}"
if [ ! -f "config/accounts.json" ]; then
    cp config/accounts.json.template config/accounts.json
    echo -e "${YELLOW}请编辑 config/accounts.json 文件，填入您的账户信息${NC}"
fi

# 创建启动脚本
echo -e "${YELLOW}📝 创建启动脚本...${NC}"
cat > start_resume_submission.sh << 'EOF'
#!/bin/bash

# 激活虚拟环境
source venv/bin/activate

# 启动虚拟显示器
export DISPLAY=:99
Xvfb :99 -screen 0 1920x1080x24 &
XVFB_PID=$!

# 等待显示器启动
sleep 2

# 运行简历投递系统
echo "🚀 启动简历自动投递系统..."
python src/main.py "$@"

# 清理
kill $XVFB_PID 2>/dev/null || true
EOF

chmod +x start_resume_submission.sh

# 创建systemd服务文件
echo -e "${YELLOW}🔧 创建系统服务...${NC}"
sudo tee /etc/systemd/system/resume-submission.service > /dev/null << EOF
[Unit]
Description=Resume Auto Submission Service
After=network.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$(pwd)
ExecStart=$(pwd)/start_resume_submission.sh --mode continuous --max-applications 100 --max-hours 12 --min-delay 60 --max-delay 180
Restart=always
RestartSec=10
Environment=DISPLAY=:99

[Install]
WantedBy=multi-user.target
EOF

# 重载systemd配置
sudo systemctl daemon-reload

echo -e "${GREEN}✅ 部署完成！${NC}"
echo ""
echo -e "${YELLOW}📋 使用说明：${NC}"
echo "1. 编辑配置文件: nano config/accounts.json"
echo "2. 手动运行: ./start_resume_submission.sh --mode continuous --max-applications 100 --max-hours 12"
echo "3. 启动服务: sudo systemctl start resume-submission"
echo "4. 开机自启: sudo systemctl enable resume-submission"
echo "5. 查看状态: sudo systemctl status resume-submission"
echo "6. 查看日志: sudo journalctl -u resume-submission -f"
echo ""
echo -e "${GREEN}🎉 现在可以开始使用简历自动投递系统了！${NC}"
