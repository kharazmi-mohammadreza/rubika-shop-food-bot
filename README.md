# ربات فروش غذا روبیکا — rubika-shop-food-bot

بات فروشگاه/رستوران برای روبیکا، بر پایهٔ `base-bot-template`.
لایهٔ پلتفرم (rubpy) ایزوله است: تمام منطق فروشگاه روی اینترفیس `BotPlatform` نوشته شده،
پس تعویض ارائه‌دهندهٔ پیام‌رسان فقط یعنی نوشتن یک آداپتور جدید در `app/platform/`.

> **قانون پول:** همهٔ مبالغ **ریال (IRR)** هستند؛ درگاه زرین‌پال بدون فیلد `currency`
> صدا زده می‌شود (پیش‌فرض IRR) و verify هم با همان مبلغ ریالی انجام می‌شود.

---

## ویژگی‌ها

- کاتالوگ چنددسته‌بندی با محصولات، قیمت (ریال)، موجودی و تخفیف
- سبد خرید با رزرو اتمیک موجودی هنگام ثبت سفارش
- چرخهٔ سفارش: `PENDING → PAID → PREPARING → DELIVERED` (+ لغو/بازگشت وجه)
- پرداخت آنلاین با زرین‌پال v4 (sandbox + production)
- پنل مدیریت: آمار، محصولات، سفارش‌ها، موجودی انبار
- امنیت: rate limit، ضد فلود، ایزولاسیون ادمین، پاک‌سازی XSS/SQLi، ردکشن اطلاعات حساس در لاگ
- تست واحد برای منطق حساس (`tests/test_shop.py`)

---

## معماری

```
app/
├── config.py                 # تنظیمات Pydantic از .env
├── main.py                   # نقطهٔ ورود: wiring + dispatch
├── platform/                 # لایهٔ پلتفرم (جداسازی از rubpy)
│   ├── base.py               # اینترفیس انتزاعی BotPlatform + مدل‌های مشترک
│   └── rubika.py             # آداپتور Rubika (rubpy BotClient)
├── db/session.py             # DatabaseManager (aiosqlite + WAL)
│   └── migrations/001_shop.sql
├── models/product.py         # Category, Product, CartItem, Order, Payment
├── services/                 # منطق کسب‌وکار (بدون وابستگی به پلتفرم)
│   ├── catalog.py            # دسته‌بندی و محصول
│   ├── cart.py               # سبد خرید
│   ├── inventory.py          # رزرو/آزادسازی موجودی (اتمیک)
│   ├── orders.py             # چرخهٔ سفارش + رکورد پرداخت
│   └── payment.py            # زرین‌پال v4 (ریال، بدون currency)
├── handlers/
│   ├── user/catalog.py       # مشاهدهٔ دسته‌ها و محصولات
│   ├── user/cart.py          # سبد خرید + فلو پرداخت
│   ├── user/order.py         # تاریخچه و جزئیات سفارش
│   └── admin/shop_admin.py   # پنل مدیریت فروشگاه
├── keyboards/shop.py
└── utils/                    # helpers (فارسی‌سازی اعداد/واحد)، security
```

---

## شروع سریع

```bash
cp .env.example .env        # RUBIKA_TOKEN، ADMIN_IDS، ZARINPAL_MERCHANT_ID
pip install -r requirements.txt
python app/main.py
```

> اگر خطای `ModuleNotFoundError: app` گرفتید، `PYTHONPATH=.` را قبل از اجرا ست کنید.

---

## پرداخت زرین‌پال

| مرحله | توضیح |
|---|---|
| درخواست | `POST https://payment.zarinpal.com/pg/v4/payment/request.json` (یا sandbox) با `amount` به **ریال** |
| شروع پرداخت | کاربر به `https://payment.zarinpal.com/pg/StartPay/{authority}` هدایت می‌شود |
| تأیید | `POST .../pg/v4/payment/verify.json` با همان مبلغ ریالی؛ کد ۱۰۰ یعنی موفقیت |

- `currency` **هرگز** ارسال نمی‌شود (پیش‌فرض زرین‌پال IRR است).
- `ZARINPAL_SANDBOX=true` → هاست سن‌باکس. برای پروداکشن `false`.
- حداقل مبلغ: `ZARINPAL_MIN_AMOUNT` (پیش‌فرض ۱۰۰۰ ریال).

---

## تست

```bash
python -m pytest tests/ -v
```

---

## امنیت

چک‌لیست کامل در [SECURITY.md](SECURITY.md). نکات کلیدی این فورک:

- توکن و `ZARINPAL_MERCHANT_ID` فقط از `.env`؛ هیچ سکرت هاردکدی در کد نیست.
- رزرو موجودی با `UPDATE ... WHERE stock >= ?` اتمیک است (جلوگیری از oversell).
- انتقال وضعیت سفارش با جدول مجاز `VALID` اعتبارسنجی می‌شود.
- کارت بانکی هرگز ذخیره نمی‌شود؛ پرداخت روی درگاه زرین‌پال انجام می‌شود.

---

## منابع الهام (مرجع، نه کپی)

- `h-shayeg/telegram-shop-bot` — مدل فروشگاه و سبد خرید
- `charlie-hk/telegram-shop-bot` — cart/order logic
- `dvkonstantinov/aiogram-food-bot` — فلو سفارش غذا
- `Steffo99/greed` — معماری فروشگاه

این پروژه از روی قالب مشترک Kharazmi ساخته شده و الگوها با توجه به نیاز روبیکا بازنویسی شده‌اند.
