# Dockerfile — Rubika Shop Food Bot
# zweigab: python:3.12-slim | اجرا در کانتینر و تعاملی با docker-compose.yml

FROM python:3.12-slim

# متغیرهای محیطی پایتون
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app

# نصب ابزار سیستم مورد نیاز (netcat برای بررسیavailable بودن سرویس‌ها در startup)
RUN apt-get update && apt-get install -y --no-install-recommends \
        netcat-openbsd \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# دایرکتوری کار
WORKDIR /app

# فایل وابستگی‌ها را کپی و نصب (cache لایه Docker در صورت تغییر requirements.txt)
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# کپی کد منبع پروژه
COPY . /app

# دایرکتوری داده و لاگ (حجمی خارج از کانتینر در docker-compose)
RUN mkdir -p /app/data /app/logs

# کاربر غیرریشه‌ای برای امنیت
RUN useradd --create-home --shell /bin/bash botuser && \
    chown -R botuser:botuser /app /app/data /app/logs
USER botuser

# پورت وب‌هوک (در صورت فعال بودن USE_WEBHOOK=true)
EXPOSE 8000

# نقطه ورودی: اجرا ربات
ENTRYPOINT ["python", "-m", "app.main"]
