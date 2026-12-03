# شرح الملف: `app/static/index.html`

## وظيفة الملف
يمثل الهيكل الدلالي (HTML5) لصفحة لوحة المراقبة الدفاعية بواجهة إنجليزية كاملة (`lang="en"` و`dir="ltr"`) مع شريط جانبي داكن على اليسار ومنطقة عمل فاتحة/داكنة عبر `data-theme`.

## أهم المكوّنات
- `aside.sidebar`: شريط تنقل جانبي داكن (`USB HID Sentinel`) يضم أزرار التبديل بين `Overview` و`USB Devices` (مع `#navDevicesCount`) و`Detection Events` (مع `#navAlertsBadge`) و`Data Source & Monitor`، إضافةً إلى تذييل تنبيه المراقبة الدفاعية.
- `header.topbar`: الشريط العلوي؛ يضم شارة البيئة والمصدر (`#modeBadge`)، ومؤشر الاتصال (`#connectionPill`)، وزر تبديل الثيم (`#toggleThemeBtn`: `Dark Theme` / `Light Theme`)، وأزرار `Pause Auto-Refresh` و`Refresh` و`Load Demo Data`.
- `#viewOverview`: قسم النظرة العامة (`System Overview`) مع بطاقات الملخص (`section.summary-grid`)، ولوحة رسم معدل ضربات المفاتيح (`#keystrokeChartContainer` و`#keystrokeDemoTag`)، والرسوم البيانية (`section.charts-grid`).
- `#viewDevices`: قسم جدول أجهزة USB (`#devicesTableContainer`).
- `#viewMonitor`: قسم حالة ملف JSONL ولقطة JSON للمصدر (`#monitorDetailsBody` و`#monitorJsonSnapshot`).
- `#eventsWorkspaceSection`: مساحة الأحداث المشتركة (تظهر في `overview` و`events`) وتضم الفلاتر والبحث والجدول (`#eventsContainer`) ولوحة التفاصيل (`#detailContainer`).

## البيانات التي يستقبلها أو ينتجها
- لا يتعامل مع البيانات مباشرة؛ يوفّر عناصر DOM التي تعبئها وحدة `app.js` ديناميكيًا.

## علاقته بباقي ملفات التطبيق
- يقدّمه `app/server.py` عند طلب `/`.
- يرتبط بملف التنسيقات `app/static/styles.css` ويحمّل `app/static/app.js` كـ ES Module.

## طريقة التشغيل أو التحقق منه
شغّل `python app/server.py` وافتح `http://127.0.0.1:8080/` وتحقّق من التبديل بين أقسام الشريط الجانبي والثيم الفاتح والداكن.
