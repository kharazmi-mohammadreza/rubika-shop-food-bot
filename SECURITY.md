# SECURITY.md — چک‌لیست امنیت مشترک

این فایل چک‌لیست الزامی امنیت برای همه ربات‌های مبتنی بر این اسکلت است.
هر ریپوی تخصصی باید این چک‌لیست را رعایت کند.

---

## 🔴 الزامی (Must)

### ۱. هیچ توکنی در کد hardcode نباشد
- [ ] تمام توکن‌ها (RUBIKA_TOKEN, API Keys, Database URL) از `.env` خوانده شوند
- [ ] هیچ رشته‌ای شبیه توکن در فایل‌های Python نباشد
- [ ] `.env` در `.gitignore` باشد
- [ ] `.env.example` بدون مقادیر واقعی موجود باشد

### ۲. استفاده از .env و python-dotenv
- [ ] `python-dotenv` در `requirements.txt` باشد
- [ ] `config.py` از `pydantic-settings` و `.env` استفاده کند
- [ ] متغیرهای محیطی در کد hardcode نباشند

### ۳. ریت‌لیمیت روی همه هندلرها
- [ ] `RateLimiter` روی هر درخواست فعال باشد
- [ ] `FloodLimiter` بر روی پیام‌های پیاپی فعال باشد
- [ ] مقادیر پیش‌فرض: ۳۰ درخواست/دقیقه، ۵ پیام/ثانیه

### ۴. اعتبارسنجی سخت ورودی‌ها
- [ ] تمام ورودی‌های کاربر قبل از پردازش valid شوند
- [ ] از Pydantic یا `InputValidator` برای اعتبارسنجی استفاده شود
- [ ] حداکثر طول ورودی محدود باشد
- [ ] Patternهای نامعتبر (SQL injection, XSS) بررسی شوند

### ۵. جداسازی کامل دسترسی ادمین
- [ ] `ADMIN_IDS` فقط از `.env` خوانده شود
- [ ] `admin_auth` middleware روی تمام endpointهای ادمین فعال باشد
- [ ] هرگز user_id از input کاربر قابل اعتماد نباشد
- [ ] نقش‌ها و دسترسی‌ها در `RoleBasedAuth` تعریف شوند

### ۶. لاگ تمام اقدامات حساس
- [ ] `admin_logs` table در دیتابیس وجود داشته باشد
- [ ] تمام اقدامات ادمین (ban, unban, settings) log شوند
- [ ] لاگ‌ها timestamp و user_id داشته باشند
- [ ] لاگ‌ها در `SECURITY.md` مستند شوند

### ۷. عدم ذخیره اطلاعات کارت بانکی
- [ ] هرگز شماره کارت/شبا در دیتابیس ذخیره نشود
- [ ] پرداخت‌ها از طریق درگاه امن (زرین‌پال) انجام شود
- [ ] فقط `payment_reference` ذخیره شود، نه اطلاعات مالی

### ۸. استفاده از HTTPS برای وب‌هوک
- [ ] `WEBHOOK_URL` در `.env.example` با `https://` شروع شود
- [ ] `validate_url` روی webhook URL فعال باشد
- [ ] TLS certificate معتبر باشد

### ۹. محدودیت اندازه فایل آپلودی
- [ ] `MAX_UPLOAD_SIZE` در config تعریف شود (پیش‌فرض: ۱۰MB)
- [ ] حجم فایل قبل از پردازش بررسی شود
- [ ] نوع فایل (MIME) validate شود
- [ ] نام فایل با `sanitize_filename` پاک‌سازی شود

### ۱۰. پاک‌سازی ورودی‌های کاربر (XSS/Injection)
- [ ] `sanitize_input` روی تمام ورودی‌های متنی کاربر فعال باشد
- [ ] HTML escape روی خروجی‌ها
- [ ] پارامترهای SQL فقط از طریق prepared statements
- [ ] `redact_sensitive` روی لاگ‌های خروجی

---

## 🟡 توصیه‌شده (Recommended)

- [ ] استفاده از Docker برای ایزوله‌سازی
- [ ] بک‌آپ خودکار دیتابیس (کروناک‌اج شبانه)
- [ ] مانیتورینگ خطا (Sentry یا مشابه)
- [ ] تست واحد برای توابع حساس (security.py, base_service.py)
- [ ] CI/CD با lint و security scan
- [ ] Rate limit روی webhook endpoint
- [ ] CORS محدود به دامنه‌های مجاز
- [ ] استفاده از secrets manager برای محیط‌های production

---

## 🔍 نحوه بازبینی امنیتی

### قبل از انتشار هر ربات:
1. تمام آیتم‌های «الزامی» در بالا تیک خورده باشند
2. `grep -r "TOKEN\|KEY\|SECRET\|PASSWORD" .` هیچ hardcode نشانه ندهد
3. `python -m compileall` بدون خطا باشد
4. تست‌های واحد pass کنند
5. یک penetration test ساده (SQLi, XSS, auth bypass) انجام شود

### بعد از هر تغییر کد:
- Security review در PR
- `SECURITY.md` آپدیت شود اگر چک‌لیست جدیدی اضافه شد

---

## 🚨 موارد خطر بالا (Critical)

اگر هرکدام از موارد زیر مشاهده شد، **وقف انتشار**:
- [ ] Hardcoded token در کد
- [ ] SQL injection بدون prepared statements
- [ ] دسترسی ادمین بدون verify
- [ ] ذخیره اطلاعات بانکی در دیتابیس
- [ ] Webhook بدون HTTPS

---

*آخرین به‌روزرسانی: ۱۴۰۵/۱۰/۲۱*