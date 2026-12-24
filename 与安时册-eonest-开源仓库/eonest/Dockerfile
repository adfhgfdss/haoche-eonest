# 与安时册 EONEST · 后端镜像（两个服务共用同一份代码，靠启动命令区分）
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Shanghai

WORKDIR /app

RUN pip install --no-cache-dir \
    fastapi \
    "uvicorn[standard]" \
    jinja2 \
    python-multipart \
    segno

# 公共层 + 两个服务 + 后台模板与样式
COPY core.py ./
COPY api_server.py ./
COPY admin_server.py ./
COPY apkgen.py ./
COPY templates ./templates
COPY static ./static

# 前端静态文件只留给 App 用（/static），网页版已在 api_server 里返回 404
COPY ui ./ui

RUN mkdir -p /data/static /data/logs

# 8000 = App 数据服务（可对外），8001 = 管理后台（只给内网）
EXPOSE 8000
EXPOSE 8001

# 默认起 App 数据服务；后台服务在 compose 里用 command 覆盖
CMD ["uvicorn", "api_server:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
