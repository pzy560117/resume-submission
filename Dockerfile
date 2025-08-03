# 简历自动投递系统 Docker镜像
FROM python:3.11-slim

# 设置工作目录
WORKDIR /app

# 安装系统依赖
RUN apt-get update && apt-get install -y \
    wget \
    gnupg \
    ca-certificates \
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
    libxtst6 \
    xvfb \
    && rm -rf /var/lib/apt/lists/*

# 复制项目文件
COPY requirements.txt .
COPY src/ ./src/
COPY config/ ./config/
COPY tests/ ./tests/
COPY pytest.ini .

# 安装Python依赖
RUN pip install --no-cache-dir -r requirements.txt

# 安装Playwright浏览器
RUN playwright install chromium
RUN playwright install-deps chromium

# 创建必要的目录
RUN mkdir -p logs config/cookies

# 设置环境变量
ENV PYTHONPATH=/app
ENV DISPLAY=:99

# 创建启动脚本
RUN echo '#!/bin/bash\n\
# 启动虚拟显示器\n\
Xvfb :99 -screen 0 1920x1080x24 &\n\
\n\
# 等待显示器启动\n\
sleep 2\n\
\n\
# 运行简历投递系统\n\
python src/main.py "$@"\n\
' > /app/start.sh && chmod +x /app/start.sh

# 暴露端口（如果需要）
EXPOSE 8080

# 设置启动命令
ENTRYPOINT ["/app/start.sh"]
CMD ["--mode", "continuous", "--max-applications", "100", "--max-hours", "12"]
